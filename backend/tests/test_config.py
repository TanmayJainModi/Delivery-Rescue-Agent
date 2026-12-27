import pytest

from app.config import Settings
from app.db import make_session_factory


def test_our_own_api_keys_beat_the_computers(tmp_path, monkeypatch):
    file = tmp_path / ".env"
    file.write_text("SARVAM_API_KEY=ours\nGROQ_API_KEY=\nOPS_CONTACT=file\n")
    for name in ("SARVAM_API_KEY", "GROQ_API_KEY", "OPS_CONTACT"):
        monkeypatch.setenv(name, "computer")
    found = Settings(_env_file=file)
    assert (found.sarvam_api_key, found.groq_api_key, found.ops_contact) == ("ours", "computer", "computer")
    assert Settings(_env_file=None).sarvam_api_key == "computer"  # a hosting service has no file


@pytest.mark.parametrize("start", ["postgres://", "postgresql://"])
def test_database_links_from_hosting_services_use_our_driver(monkeypatch, start):
    seen = []

    def stop_here(url, **_):
        seen.append(url)
        raise RuntimeError("only the link matters here")

    monkeypatch.setattr("app.db.create_engine", stop_here)
    with pytest.raises(RuntimeError):
        make_session_factory(start + "u:p@host:5432/rescue")
    assert seen == ["postgresql+psycopg://u:p@host:5432/rescue"]
