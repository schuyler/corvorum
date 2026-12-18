import http.server
import threading
import time
from datetime import datetime

import numpy as np
import pytest
import soundfile as sf

import server
from helpers import SAMPLE_RATE, locate, start_server, stream, window_classifier

T0 = 1_800_000_000.0


class FakeClock:
    def __init__(self, now=T0):
        self.now = now

    def __call__(self):
        return self.now


def random_int16(seconds, seed=0):
    return np.random.default_rng(seed).integers(-20000, 20000, int(seconds * SAMPLE_RATE)).astype(np.int16)


def make_detector(classify, tmp_path, on_detection=lambda d: None, batch_seconds=3.0,
                  clip_interval_s=1e9, clock=time.time):
    return server.StreamDetector(classify, on_detection, tmp_path, batch_seconds, clip_interval_s, clock)


def test_every_received_sample_is_in_a_counted_window(tmp_path):
    calls = []
    counted = []
    detector = make_detector(window_classifier(calls, delay=0.3), tmp_path, counted.append)
    sent = random_int16(10.0)[: 618 * 700]
    port = start_server(server.serve, detector)

    stream(port, sent, seconds_per_second=2.0)

    covered = np.zeros(len(sent), dtype=bool)
    deadline = time.monotonic() + 15
    while not covered.all() and time.monotonic() < deadline:
        time.sleep(0.2)
        covered[:] = False
        for d in list(counted):
            audio = (calls[d["call"]] * 32768).round().astype(np.int16)
            offset = locate(sent, audio)
            lo = offset + int(round(d["start_time"] * SAMPLE_RATE))
            hi = offset + int(round(d["end_time"] * SAMPLE_RATE))
            covered[lo:hi] = True

    assert covered.all()


def test_detection_window_is_archived_as_wav(tmp_path):
    audio = random_int16(4.5)
    classify = lambda a, sr: [{"start_time": 1.5, "end_time": 4.5, "confidence": 0.8765}]
    received = []
    detector = make_detector(classify, tmp_path, received.append, batch_seconds=4.5, clock=FakeClock())

    detector.feed(audio)

    expected = datetime.fromtimestamp(T0 - 4.5 + 1.5).strftime("%Y%m%d-%H%M%S") + "_0.88.wav"
    path = tmp_path / "detections" / expected
    assert path.exists()
    info = sf.info(path)
    assert (info.samplerate, info.channels, info.subtype) == (48000, 1, "PCM_16")
    data, _ = sf.read(path, dtype="int16")
    assert np.array_equal(data, audio[int(1.5 * 48000):int(4.5 * 48000)])
    assert received[0]["timestamp"] == datetime.fromtimestamp(T0 - 4.5 + 1.5)


def test_periodic_clip_follows_clip_interval(tmp_path):
    clock = FakeClock()
    detector = make_detector(lambda a, sr: [], tmp_path, clip_interval_s=600, clock=clock)
    clips = tmp_path / "clips"

    detector.feed(random_int16(3.0, 1))
    assert len(list(clips.glob("*.wav"))) == 1
    assert sf.info(next(clips.glob("*.wav"))).frames == 3 * SAMPLE_RATE

    clock.now = T0 + 100
    detector.feed(random_int16(3.0, 2))
    assert len(list(clips.glob("*.wav"))) == 1

    clock.now = T0 + 600
    detector.feed(random_int16(3.0, 3))
    assert len(list(clips.glob("*.wav"))) == 2


def test_cooldown_delivers_once_within_window_and_again_after_expiry():
    clock = FakeClock()
    delivered = []
    cooldown = server.Cooldown(delivered.append, 600, clock)

    cooldown({"n": 1})
    clock.now += 599
    cooldown({"n": 2})
    assert delivered == [{"n": 1}]

    clock.now += 1
    cooldown({"n": 3})
    assert delivered == [{"n": 1}, {"n": 3}]


def test_failed_delivery_does_not_start_cooldown_or_propagate():
    clock = FakeClock()
    delivered = []
    attempts = []

    def sink(detection):
        attempts.append(detection)
        if len(attempts) == 1:
            raise RuntimeError("ntfy down")
        delivered.append(detection)

    cooldown = server.Cooldown(sink, 600, clock)
    cooldown({"n": 1})
    cooldown({"n": 2})

    assert delivered == [{"n": 2}]


@pytest.fixture
def http_server():
    received = []
    state = {"status": 200}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            received.append((self.path, self.headers["Authorization"], body.decode()))
            self.send_response(state["status"])
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args):
            pass

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_port}/crows", received, state
    httpd.shutdown()


def test_ntfy_sink_posts_with_bearer_token(http_server):
    url, received, _ = http_server

    server.ntfy_sink(url, "tk_secret")({"confidence": 0.82})

    path, auth, body = received[0]
    assert path == "/crows"
    assert auth == "Bearer tk_secret"
    assert "0.82" in body


def test_ntfy_sink_raises_when_post_fails(http_server):
    url, _, state = http_server
    state["status"] = 500

    with pytest.raises(Exception):
        server.ntfy_sink(url, "tk_secret")({"confidence": 0.82})
