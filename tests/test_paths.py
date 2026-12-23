import pytest

from outreach.paths import UnsafePrivateDir, mails_dir, private_dir


@pytest.mark.parametrize(
    ("variable", "folder"), [("OUTREACH_HOME", private_dir), ("OUTREACH_MAILS", mails_dir)]
)
def test_a_folder_inside_a_repository_is_refused(tmp_path, monkeypatch, variable, folder):
    (tmp_path / ".git").mkdir()
    monkeypatch.setenv(variable, str(tmp_path / "data" / "private"))
    with pytest.raises(UnsafePrivateDir):
        folder()
    assert not (tmp_path / "data").exists()


def test_private_folder_is_readable_only_by_its_owner(tmp_path, monkeypatch):
    monkeypatch.setenv("OUTREACH_HOME", str(tmp_path / "private"))
    assert private_dir().stat().st_mode & 0o077 == 0
