import socket
import threading
import time

import numpy as np

SAMPLE_RATE = 48000
DATAGRAM_SAMPLES = 700


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_server(serve, detector):
    port = free_udp_port()
    threading.Thread(target=serve, args=(port, detector), daemon=True).start()
    time.sleep(0.5)
    return port


def stream(port, samples, seconds_per_second=1.0):
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    period = DATAGRAM_SAMPLES / SAMPLE_RATE / seconds_per_second
    start = time.monotonic()
    for n, i in enumerate(range(0, len(samples), DATAGRAM_SAMPLES)):
        delay = start + n * period - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        sock.sendto(samples[i:i + DATAGRAM_SAMPLES].astype("<i2").tobytes(), ("127.0.0.1", port))
    sock.close()


def window_classifier(calls, delay=0.0):
    def classify(audio, sample_rate):
        calls.append(audio.copy())
        time.sleep(delay)
        length = len(audio) / sample_rate
        windows = []
        start = 0.0
        while start < length:
            windows.append({
                "start_time": start,
                "end_time": min(start + 3.0, length),
                "confidence": 0.9,
                "call": len(calls) - 1,
            })
            start += 1.5
        return windows
    return classify


def locate(sent, classified):
    probe = classified[:16]
    for i in range(len(sent) - 15):
        if np.array_equal(sent[i:i + 16], probe):
            return i
    raise AssertionError("classified audio not found in sent audio")
