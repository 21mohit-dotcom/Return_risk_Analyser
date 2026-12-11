"""Phase 5: settings and start-up behaviour that only matter on a cloud host."""

from __future__ import annotations

import io
import tarfile
from pathlib import Path

import pytest

from app.core.config import Settings
from app.ml.bundle import ensure_model_bundle


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        (
            "postgresql://u:p@ep-x.neon.tech/db?sslmode=require",
            "postgresql+psycopg://u:p@ep-x.neon.tech/db?sslmode=require",
        ),
        ("postgres://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
        ("postgresql+psycopg://u:p@host/db", "postgresql+psycopg://u:p@host/db"),
    ],
)
def test_database_url_as_neon_prints_it(given: str, expected: str) -> None:
    assert Settings(database_url=given).database_url == expected


def test_cors_origins_accept_plain_comma_text(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", "https://returnguard.vercel.app/ , http://localhost:5173")
    assert Settings().cors_origins == ["https://returnguard.vercel.app", "http://localhost:5173"]


def test_cors_origins_still_accept_json(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CORS_ORIGINS", '["https://a.example"]')
    assert Settings().cors_origins == ["https://a.example"]


def test_blank_optional_settings_mean_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("MODEL_BUNDLE_URL", "  ")
    monkeypatch.setenv("CORS_ORIGIN_REGEX", "")
    settings = Settings()
    assert settings.model_bundle_url is None
    assert settings.cors_origin_regex is None


def test_production_still_refuses_the_dev_jwt_secret() -> None:
    with pytest.raises(ValueError, match="JWT_SECRET"):
        Settings(environment="production")


def _bundle_bytes(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def _serve(monkeypatch: pytest.MonkeyPatch, payload: bytes) -> list[str]:
    calls: list[str] = []

    def fake_urlopen(url: str, timeout: float) -> io.BytesIO:
        calls.append(url)
        return io.BytesIO(payload)

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    return calls


def test_bundle_is_downloaded_and_unpacked(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    payload = _bundle_bytes(
        {
            "./returnguard_model.joblib": b"model",
            "./compare/xgboost.joblib": b"other",
            "./evaluation_report.json": b"{}",
        }
    )
    calls = _serve(monkeypatch, payload)
    model_path = tmp_path / "models" / "returnguard_model.joblib"

    assert ensure_model_bundle("https://example.com/models.tar.gz", model_path) is True
    assert model_path.read_bytes() == b"model"
    assert (model_path.parent / "compare" / "xgboost.joblib").exists()
    assert calls == ["https://example.com/models.tar.gz"]
    # Only the unpacked files are left behind, no temporary folders.
    assert sorted(p.name for p in model_path.parent.iterdir()) == [
        "compare",
        "evaluation_report.json",
        "returnguard_model.joblib",
    ]


def test_existing_model_is_never_downloaded_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = _serve(monkeypatch, b"")
    model_path = tmp_path / "returnguard_model.joblib"
    model_path.write_bytes(b"local")

    assert ensure_model_bundle("https://example.com/models.tar.gz", model_path) is True
    assert calls == []


def test_no_url_means_rules_fallback(tmp_path: Path) -> None:
    assert ensure_model_bundle(None, tmp_path / "returnguard_model.joblib") is False


def test_broken_download_does_not_crash_startup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_urlopen(url: str, timeout: float) -> io.BytesIO:
        raise OSError("network down")

    monkeypatch.setattr("urllib.request.urlopen", failing_urlopen)
    assert ensure_model_bundle("https://example.com/x.tar.gz", tmp_path / "m.joblib") is False


def test_unsafe_archive_paths_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _serve(monkeypatch, _bundle_bytes({"../evil.txt": b"x"}))
    model_path = tmp_path / "models" / "returnguard_model.joblib"

    assert ensure_model_bundle("https://example.com/x.tar.gz", model_path) is False
    assert not (tmp_path / "evil.txt").exists()


def test_bundle_without_the_model_file_reports_false(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _serve(monkeypatch, _bundle_bytes({"./notes.md": b"hi"}))
    model_path = tmp_path / "returnguard_model.joblib"
    assert ensure_model_bundle("https://e.com/x.tar.gz", model_path) is False


def test_service_api_keys_accept_text_or_empty(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SERVICE_API_KEYS", "")
    assert Settings().service_api_keys == []
    monkeypatch.setenv("SERVICE_API_KEYS", "key-one,key-two")
    assert Settings().service_api_keys == ["key-one", "key-two"]
    monkeypatch.setenv("SERVICE_API_KEYS", '["local-checkout-key"]')
    assert Settings().service_api_keys == ["local-checkout-key"]


def test_render_commit_is_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RENDER_GIT_COMMIT", "abc123")
    assert Settings().git_commit == "abc123"
