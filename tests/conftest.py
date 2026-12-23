import pytest


@pytest.fixture(autouse=True)
def no_real_folders(tmp_path, monkeypatch):
    """No test may touch the user's own data."""
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    monkeypatch.setenv("OUTREACH_MAILS", str(tmp_path / "mails"))
