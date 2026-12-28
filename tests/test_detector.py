import tempfile

import pandas as pd

import detector


class StubModel:
    def predict(self, path, **kwargs):
        for name in ("birdnet_session_test.log", "birdnet_session_1_test.log"):
            open(f"{tempfile.gettempdir()}/{name}", "w").close()
        return self

    def to_dataframe(self):
        return pd.DataFrame(columns=["start_time", "end_time", "species_name", "confidence"])


def test_birdnet_session_logs_are_removed(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(detector.birdnet, "load", lambda *args, **kwargs: StubModel())
    wav = tmp_path / "clip.wav"

    detector.CrowMonitor(lambda d: None).process_audio_file(wav)

    assert list(tmp_path.glob("birdnet_session_*.log")) == []
