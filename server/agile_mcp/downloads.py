import hashlib
import os
import re
import tempfile
from pathlib import Path
from typing import Any

import httpx

from .runtime import AgileAPIError

_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def default_download_folder() -> Path:
    configured = os.getenv("AGILE_DOWNLOAD_DIR", "").strip()
    path = Path(os.path.expandvars(configured)) if configured else Path.home() / "Downloads" / "Agile"
    if not path.is_absolute():
        raise AgileAPIError("AGILE_DOWNLOAD_DIR must be an absolute path.", "INVALID_ARGUMENT")
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AgileAPIError(f"Could not create the download folder {path}: {exc.strerror}", "INVALID_ARGUMENT") from None
    return path.resolve()


def download_folder(folder: str | None = None) -> Path:
    if not folder or not folder.strip():
        return default_download_folder()
    path = Path(folder.strip())
    if not path.is_absolute():
        raise AgileAPIError("Choose an absolute path to an existing download folder.", "INVALID_ARGUMENT")
    if not path.is_dir():
        raise AgileAPIError(f"The download folder does not exist: {path}", "INVALID_ARGUMENT")
    return path.resolve()


def safe_filename(name: str, fallback: str) -> str:
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip().rstrip(". ")
    if not name or set(name) <= {"."}:
        name = fallback
    if name.split(".", 1)[0].upper() in _RESERVED:
        name = f"_{name}"
    if len(name) > 180:
        stem, ext = os.path.splitext(name)
        ext = ext[:20]
        name = stem[:180 - len(ext)] + ext
    return name


def target_path(folder: Path, name: str) -> Path:
    target = folder / name
    if target.resolve().parent != folder:
        raise AgileAPIError("The attachment name resolves outside the download folder.", "INVALID_ARGUMENT")
    return target


def save(
    http: httpx.Client, url: httpx.URL, target: Path, expected_size: int | None,
    max_bytes: int, overwrite: bool,
) -> dict[str, Any]:
    fd, temp = tempfile.mkstemp(prefix=".agile-download-", suffix=".part", dir=target.parent)
    digest = hashlib.sha256()
    total = 0
    try:
        with os.fdopen(fd, "wb") as handle:
            try:
                with http.stream("GET", url, follow_redirects=False) as response:
                    if response.status_code != 200:
                        raise AgileAPIError(
                            f"The Agile file server returned HTTP {response.status_code}.",
                            "PERMISSION_DENIED" if response.status_code in (401, 403) else "AGILE_ERROR",
                        )
                    if response.headers.get("content-type", "").startswith("text/html"):
                        raise AgileAPIError("The Agile file server returned a web page instead of the file.")
                    for chunk in response.iter_bytes():
                        total += len(chunk)
                        if total > max_bytes:
                            raise AgileAPIError("The file is larger than AGILE_DOWNLOAD_MAX_MB.", "INVALID_ARGUMENT")
                        digest.update(chunk)
                        handle.write(chunk)
            except httpx.TimeoutException:
                raise AgileAPIError("The Agile file download timed out.", "TIMEOUT") from None
            except httpx.RequestError:
                raise AgileAPIError("Could not reach the Agile file server.", "UNREACHABLE") from None
        if expected_size is not None and total != expected_size:
            raise AgileAPIError(f"Downloaded {total} bytes but Agile lists {expected_size} bytes.")
        if overwrite:
            os.replace(temp, target)
        elif os.name == "nt":
            os.rename(temp, target)  # Fails instead of replacing an existing file on Windows.
        else:
            os.link(temp, target)
            os.unlink(temp)
    except BaseException:
        Path(temp).unlink(missing_ok=True)
        raise
    return {"path": str(target), "bytes": total, "sha256": digest.hexdigest()}
