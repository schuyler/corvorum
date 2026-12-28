import tempfile

import numpy as np
import pandas as pd
import pytest

import detector


class StubModel:
    def __init__(self, tmp_path, fail=False):
        self.tmp_path = tmp_path
        self.fail = fail
        self.array_calls = []
        self.files_during_call = []

    def _session(self):
        for name in ("birdnet_session_test.log", "birdnet_session_1_test.log"):
            open(f"{tempfile.gettempdir()}/{name}", "w").close()
        if self.fail:
            raise RuntimeError("worker died")
        return self

    def predict(self, path, **kwargs):
        return self._session()

    def predict_arrays(self, inp, **kwargs):
        self.array_calls.append(inp)
        self.files_during_call = [p for p in self.tmp_path.rglob("*") if p.is_file()]
        return self._session()

    def to_dataframe(self):
        return pd.DataFrame(columns=["start_time", "end_time", "species_name", "confidence"])


@pytest.fixture
def monitor(tmp_path, monkeypatch):
    def make(**stub_kwargs):
        model = StubModel(tmp_path, **stub_kwargs)
        monkeypatch.setattr(detector.birdnet, "load", lambda *args, **kwargs: model)
        return detector.CrowMonitor(lambda d: None), model

    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    return make


def session_logs(tmp_path):
    return list(tmp_path.rglob("birdnet_session_*.log"))


def test_birdnet_session_logs_are_removed(tmp_path, monitor):
    crow_monitor, _ = monitor()
    crow_monitor.process_audio_file(tmp_path / "clip.wav")
    assert session_logs(tmp_path) == []


def test_failed_call_removes_logs_and_raises(tmp_path, monitor):
    crow_monitor, _ = monitor(fail=True)
    with pytest.raises(RuntimeError, match="worker died"):
        crow_monitor.process_audio_file(tmp_path / "clip.wav")
    assert session_logs(tmp_path) == []


def test_other_process_logs_survive(tmp_path, monitor):
    other = tmp_path / "birdnet_session_other.log"
    other.touch()
    crow_monitor, _ = monitor()
    crow_monitor.process_audio_file(tmp_path / "clip.wav")
    assert other.exists()


def test_chunk_goes_to_birdnet_without_a_wav(tmp_path, monitor):
    crow_monitor, model = monitor()
    audio = np.zeros(48000, dtype=np.float32)
    crow_monitor.process_audio_chunk(audio, 48000)
    assert len(model.array_calls) == 1
    array, sample_rate = model.array_calls[0]
    assert array is audio and sample_rate == 48000
    assert [p for p in model.files_during_call if p.suffix == ".wav"] == []
