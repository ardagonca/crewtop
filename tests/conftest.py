import pytest


@pytest.fixture(autouse=True)
def isolated_uploads(tmp_path, monkeypatch):
    from crewtop import uploads
    monkeypatch.setattr(uploads, "UPLOADS", tmp_path / "uploads")
