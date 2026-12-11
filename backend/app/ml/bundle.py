"""Download the trained models when the API starts on a fresh server.

The models/ folder is not in git (it is large and rebuilt by training). Locally,
docker compose mounts it from your laptop. On a hosting service such as Render the
disk starts empty on every boot, so the API fetches one .tar.gz of models/ from a
URL (a GitHub Release asset that the "Bootstrap live demo" workflow uploads).

If anything goes wrong the API still starts and scores with the rule baseline,
exactly like when the model file is missing locally.
"""

from __future__ import annotations

import logging
import shutil
import tarfile
import tempfile
import urllib.request
from pathlib import Path

log = logging.getLogger(__name__)

DOWNLOAD_TIMEOUT_SECONDS = 60


def ensure_model_bundle(url: str | None, model_path: Path) -> bool:
    """Make sure `model_path` exists, downloading the bundle from `url` if needed.

    The bundle is a .tar.gz whose top level is the contents of models/
    (returnguard_model.joblib, compare/, evaluation_report.json, ...). It is
    unpacked into `model_path.parent`. Returns True if the model file exists after.
    """
    if model_path.exists():
        return True
    if not url:
        return False
    target_dir = model_path.parent
    try:
        target_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target_dir) as tmp:
            archive = Path(tmp) / "bundle.tar.gz"
            log.info("downloading model bundle", extra={"url": url})
            with (
                urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response,  # noqa: S310
                archive.open("wb") as out,
            ):
                shutil.copyfileobj(response, out)
            unpacked = Path(tmp) / "unpacked"
            with tarfile.open(archive, "r:gz") as tar:
                # filter="data" refuses absolute paths, "../" tricks and device files.
                tar.extractall(unpacked, filter="data")
            for item in unpacked.iterdir():
                destination = target_dir / item.name
                if destination.is_dir():
                    shutil.rmtree(destination)
                elif destination.exists():
                    destination.unlink()
                shutil.move(str(item), destination)
    except (OSError, tarfile.TarError) as exc:
        log.warning("model bundle download failed, scoring with rules", extra={"error": str(exc)})
        return False
    found = model_path.exists()
    if not found:
        log.warning("model bundle has no %s, scoring with rules", model_path.name)
    return found
