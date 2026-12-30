"""UDP audio stream -> BirdNET -> archive + notification."""

import argparse
import logging
import os
import queue
import socket
import threading
import time
import urllib.request
from datetime import datetime, time as dtime
from pathlib import Path
from typing import Callable

import numpy as np
import soundfile as sf

from detector import CrowMonitor

logger = logging.getLogger(__name__)

SAMPLE_RATE = 48000
WINDOW_S = 3.0
HOP_S = 1.5
RECV_TIMEOUT_S = 2.0

Classify = Callable[[np.ndarray, int], list[dict]]


def birdnet_classifier(threshold: float) -> Classify:
    monitor = CrowMonitor(lambda detection: None, threshold)

    def classify(audio, sample_rate):
        return monitor.process_audio_chunk(audio, sample_rate, overlap_duration_s=HOP_S)

    return classify


class StreamDetector:
    def __init__(self, classify: Classify, on_detection: Callable[[dict], None],
                 archive_dir: Path, batch_seconds: float, clip_interval_s: float,
                 clock: Callable[[], float] = time.time):
        self.classify = classify
        self.on_detection = on_detection
        self.detections_dir = Path(archive_dir) / "detections"
        self.clips_dir = Path(archive_dir) / "clips"
        self.detections_dir.mkdir(parents=True, exist_ok=True)
        self.clips_dir.mkdir(parents=True, exist_ok=True)
        self.batch_samples = round(batch_seconds * SAMPLE_RATE)
        self.clip_interval_s = clip_interval_s
        self.clock = clock
        self.pending = np.empty(0, dtype=np.int16)
        self.carry = np.empty(0, dtype=np.int16)
        self.last_clip = None

    def feed(self, samples: np.ndarray) -> None:
        self.pending = np.concatenate([self.pending, samples])
        while len(self.pending) >= self.batch_samples:
            new, self.pending = self.pending[:self.batch_samples], self.pending[self.batch_samples:]
            self._classify(new, flush=False)

    def flush(self) -> None:
        if len(self.pending):
            self._classify(self.pending, flush=True)
        self.pending = np.empty(0, dtype=np.int16)
        self.carry = np.empty(0, dtype=np.int16)

    def _classify(self, new, flush):
        audio = np.concatenate([self.carry, new])
        self.carry = audio[-round(HOP_S * SAMPLE_RATE):]
        now = self.clock()
        start_of_audio = now - len(audio) / SAMPLE_RATE
        detections = self.classify(audio.astype(np.float32) / 32768.0, SAMPLE_RATE)

        if len(audio) >= WINDOW_S * SAMPLE_RATE and (
                self.last_clip is None or now - self.last_clip >= self.clip_interval_s):
            self.last_clip = now
            name = datetime.fromtimestamp(start_of_audio).strftime("%Y%m%d-%H%M%S") + ".wav"
            sf.write(self.clips_dir / name, audio[:round(WINDOW_S * SAMPLE_RATE)], SAMPLE_RATE, subtype="PCM_16")

        for d in detections:
            if not flush and d["end_time"] - d["start_time"] < WINDOW_S - 1e-3:
                continue
            timestamp = datetime.fromtimestamp(start_of_audio + d["start_time"])
            lo, hi = round(d["start_time"] * SAMPLE_RATE), round(d["end_time"] * SAMPLE_RATE)
            name = f"{timestamp:%Y%m%d-%H%M%S}_{d['confidence']:.2f}.wav"
            sf.write(self.detections_dir / name, audio[lo:hi], SAMPLE_RATE, subtype="PCM_16")
            self.on_detection({**d, "timestamp": timestamp})


class Cooldown:
    def __init__(self, sink: Callable[[dict], None], seconds: float,
                 clock: Callable[[], float] = time.time):
        self.sink = sink
        self.seconds = seconds
        self.clock = clock
        self.last_delivery = None

    def __call__(self, detection: dict) -> None:
        now = self.clock()
        if self.last_delivery is not None and now - self.last_delivery < self.seconds:
            return
        try:
            self.sink(detection)
        except Exception:
            logger.exception("sink failed")
            return
        self.last_delivery = now


class NotifyFilter:
    def __init__(self, sink: Callable[[dict], None], min_confidence: float,
                 start: dtime, end: dtime):
        self.sink = sink
        self.min_confidence = min_confidence
        self.start = start
        self.end = end

    def __call__(self, detection: dict) -> None:
        if (detection["confidence"] >= self.min_confidence
                and self.start <= detection["timestamp"].time() < self.end):
            self.sink(detection)


def _hhmm(s: str) -> dtime:
    return datetime.strptime(s, "%H:%M").time()


def ntfy_sink(url: str, token: str) -> Callable[[dict], None]:
    def sink(detection):
        request = urllib.request.Request(
            url,
            data=f"Crow detected (confidence {detection['confidence']:.2f})".encode(),
            headers={"Authorization": f"Bearer {token}"},
            method="POST",
        )
        urllib.request.urlopen(request, timeout=10).close()

    return sink


FLUSH = None


def _read(sock, q):
    audio_pending = False
    while True:
        try:
            data, _ = sock.recvfrom(65536)
        except socket.timeout:
            if audio_pending:
                q.put(FLUSH)
                audio_pending = False
            continue
        q.put(np.frombuffer(data[: len(data) // 2 * 2], dtype="<i2"))
        audio_pending = True


def serve(port: int, detector: StreamDetector) -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", port))
    sock.settimeout(RECV_TIMEOUT_S)
    q = queue.Queue()
    threading.Thread(target=_read, args=(sock, q), daemon=True).start()
    while True:
        item = q.get()
        if item is FLUSH:
            detector.flush()
        else:
            detector.feed(item)


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--ntfy-url", required=True)
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--threshold", type=float, default=0.35)
    p.add_argument("--batch-seconds", type=float, default=15)
    p.add_argument("--cooldown-minutes", type=float, default=10)
    p.add_argument("--clip-minutes", type=float, default=15)
    p.add_argument("--archive-dir", type=Path, default=Path("archive"))
    p.add_argument("--notify-threshold", type=float, default=0.6)
    p.add_argument("--notify-start", type=_hhmm, default="08:30")
    p.add_argument("--notify-end", type=_hhmm, default="15:30")
    args = p.parse_args()
    if args.notify_start > args.notify_end:
        p.error("--notify-start must not be after --notify-end")
    if args.batch_seconds <= 0 or abs(args.batch_seconds / HOP_S - round(args.batch_seconds / HOP_S)) > 1e-9:
        p.error("--batch-seconds must be a positive multiple of 1.5")

    logging.basicConfig(level=logging.INFO)
    sink = NotifyFilter(
        Cooldown(ntfy_sink(args.ntfy_url, os.environ["NTFY_TOKEN"]), args.cooldown_minutes * 60),
        args.notify_threshold, args.notify_start, args.notify_end)
    detector = StreamDetector(birdnet_classifier(args.threshold), sink, args.archive_dir,
                              args.batch_seconds, args.clip_minutes * 60)
    logger.info("listening on UDP %d, batch %.1fs, archive %s", args.port, args.batch_seconds, args.archive_dir)
    serve(args.port, detector)


if __name__ == "__main__":
    main()
