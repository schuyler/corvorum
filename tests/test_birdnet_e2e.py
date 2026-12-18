import sys
import time
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from helpers import SAMPLE_RATE, start_server, stream

SAMPLES = Path(__file__).parent.parent / "samples"

pytestmark = [
    pytest.mark.skipif(sys.platform == "darwin", reason="BirdNET predict() needs Linux"),
    pytest.mark.skipif(
        not (SAMPLES / "crows").is_dir() or not (SAMPLES / "sparrows").is_dir(),
        reason="samples/ absent",
    ),
]


def first_sample_as_int16(directory):
    path = sorted((SAMPLES / directory).glob("*.mp3"))[0]
    data, rate = sf.read(path, dtype="float32", always_2d=True)
    assert rate == SAMPLE_RATE
    return (data.mean(axis=1) * 32767).astype(np.int16)


@pytest.mark.parametrize("directory,expect_detection", [("crows", True), ("sparrows", False)])
def test_streamed_sample(tmp_path, directory, expect_detection):
    import server

    real = server.birdnet_classifier(0.35)
    started = []

    def classify(audio, sample_rate):
        start = time.monotonic()
        result = real(audio, sample_rate)
        started.append(start)
        return result

    detections = []
    detector = server.StreamDetector(classify, detections.append, tmp_path, 15.0, 1e9)
    port = start_server(server.serve, detector)

    stream(port, first_sample_as_int16(directory))
    sent_at = time.monotonic()

    def flushed():
        return any(s >= sent_at + 1.9 for s in started)

    deadline = sent_at + 120
    while time.monotonic() < deadline and not flushed():
        time.sleep(0.5)
    time.sleep(1)

    assert flushed()
    assert bool(detections) == expect_detection
