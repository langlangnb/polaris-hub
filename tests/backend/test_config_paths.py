from pathlib import Path

from app.core.config import BACKEND_DIR, normalize_database_url, sqlite_database_path_from_url


def test_normalize_relative_sqlite_url_uses_backend_dir() -> None:
    expected = (BACKEND_DIR / "local-dev.db").resolve().as_posix()
    assert normalize_database_url("sqlite:///./local-dev.db") == f"sqlite:///{expected}"


def test_absolute_sqlite_url_is_left_unchanged() -> None:
    absolute_path = (Path.cwd() / "tmp" / "absolute.db").resolve().as_posix()
    url = f"sqlite:///{absolute_path}"
    assert normalize_database_url(url) == url


def test_sqlite_database_path_is_extracted_from_normalized_url() -> None:
    extracted = sqlite_database_path_from_url("sqlite:///./local-dev.db")
    assert extracted == (BACKEND_DIR / "local-dev.db").resolve()
