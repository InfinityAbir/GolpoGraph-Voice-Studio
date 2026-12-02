"""Self-update from the project's GitHub repository (standard library only, free).

Two install types are supported:

* **git clone**: ``git fetch`` to see whether new commits exist, ``git pull --ff-only`` to take them
  (never overwrites local edits: a conflicting pull is refused and reported).
* **zip / copied folder**: the version in the repo's ``__init__.py`` is compared with this one and, if
  newer, the repository zip is downloaded and the program files are replaced in place.

Safety rules: HTTPS to GitHub hosts only, no user data is sent, the zip is size-limited and each entry is
checked against a whitelist of program paths (no ``..``, no absolute paths, no symlinks). Your
``outputs/`` folder, scripts and settings are never touched.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import __version__

REPO = os.environ.get("GOLPOGRAPH_REPO", "InfinityAbir/GolpoGraph-Voice-Studio")
BRANCH = "main"
ROOT = Path(__file__).resolve().parent.parent

RAW_VERSION_URL = "https://raw.githubusercontent.com/{repo}/{branch}/golpograph/__init__.py"
ZIP_URL = "https://codeload.github.com/{repo}/zip/refs/heads/{branch}"
ALLOWED_HOSTS = ("raw.githubusercontent.com", "codeload.github.com", "github.com", "api.github.com")

#: Only these top-level paths of the repository are ever written.
ALLOWED_TOP = {
    "golpograph", "notebooks", "scripts", "docs", "examples", "tests", ".github",
    "README.md", "LICENSE", "pyproject.toml", "start_studio.bat", ".gitignore", ".gitattributes",
}
MAX_ZIP_BYTES = 30 * 1024 * 1024
MAX_FILE_BYTES = 8 * 1024 * 1024
HTTP_TIMEOUT = 6
CHECK_INTERVAL_S = 6 * 3600
_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")

Fetcher = Callable[[str, int], bytes]


class UpdateError(RuntimeError):
    """A failed check or update, with a message safe to show to the user."""


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:4]) or (0,)


def version_from_source(source: str) -> str | None:
    match = re.search(r"__version__\s*=\s*['\"]([^'\"]+)['\"]", source)
    return match.group(1) if match else None


def _http_get(url: str, limit: int) -> bytes:
    host = urllib.parse.urlsplit(url)
    if host.scheme != "https" or host.hostname not in ALLOWED_HOSTS:
        raise UpdateError("Refusing to download from an unexpected address.")
    req = urllib.request.Request(url, headers={"User-Agent": "GolpoGraph-Updater"})
    try:
        with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT) as resp:  # noqa: S310 - scheme and host checked above
            data = resp.read(limit + 1)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"Could not reach GitHub ({getattr(exc, 'reason', exc)}). Check your internet connection.") from exc
    if len(data) > limit:
        raise UpdateError("The download was larger than expected, so it was discarded.")
    return data



def _repo() -> str:
    if not _REPO_RE.match(REPO):
        raise UpdateError("GOLPOGRAPH_REPO must look like owner/name.")
    return REPO


# ---------------------------------------------------------------------------
# git installs
# ---------------------------------------------------------------------------

def is_git_checkout(root: Path = ROOT) -> bool:
    return (Path(root) / ".git").exists() and shutil.which("git") is not None


def _git(root: Path, *args: str, timeout: int = 25) -> subprocess.CompletedProcess:
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")  # never hang on a password prompt
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=timeout, env=env)


def _check_git(root: Path) -> dict:
    fetched = _git(root, "fetch", "--quiet", "origin", BRANCH, timeout=15)
    if fetched.returncode != 0:
        raise UpdateError(f"git could not reach the remote: {(fetched.stderr or '').strip()[-160:]}")
    count = _git(root, "rev-list", "--count", f"HEAD..origin/{BRANCH}")
    behind = int(count.stdout.strip() or 0) if count.returncode == 0 else 0
    remote_init = _git(root, "show", f"origin/{BRANCH}:golpograph/__init__.py")
    latest = version_from_source(remote_init.stdout) if remote_init.returncode == 0 else None
    return {"method": "git", "available": behind > 0, "behind": behind, "latest": latest or __version__}


def _apply_git(root: Path) -> None:
    pulled = _git(root, "pull", "--ff-only", "origin", BRANCH, timeout=90)
    if pulled.returncode != 0:
        raise UpdateError(
            "Could not update automatically because you have local changes that conflict. "
            "Commit or stash them, then run: git pull   (" + (pulled.stderr or pulled.stdout).strip()[-140:] + ")")


# ---------------------------------------------------------------------------
# zip installs
# ---------------------------------------------------------------------------

def _check_zip(fetch: Fetcher) -> dict:
    source = fetch(RAW_VERSION_URL.format(repo=_repo(), branch=BRANCH), 64 * 1024).decode("utf-8", "replace")
    latest = version_from_source(source)
    if not latest:
        raise UpdateError("Could not read the latest version from GitHub.")
    return {"method": "zip", "available": parse_version(latest) > parse_version(__version__), "behind": None, "latest": latest}


def _safe_target(root: Path, relative: str) -> Path | None:
    parts = [p for p in relative.replace("\\", "/").split("/") if p]
    if not parts or parts[0] not in ALLOWED_TOP or any(p in ("..", ".") or ":" in p for p in parts):
        return None
    target = (root.joinpath(*parts)).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target


def apply_zip(root: Path, data: bytes) -> int:
    """Extract the whitelisted program files from a repository zip into ``root``; returns files written."""
    written = 0
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile as exc:
        raise UpdateError("The downloaded update was not a valid zip file.") from exc
    with archive:
        infos = archive.infolist()
        if not infos:
            raise UpdateError("The downloaded update was empty.")
        prefix = infos[0].filename.split("/", 1)[0] + "/"
        planned: list[tuple[zipfile.ZipInfo, Path]] = []
        for info in infos:
            if info.is_dir() or not info.filename.startswith(prefix):
                continue
            if (info.external_attr >> 16) & 0o170000 == 0o120000:  # symlink
                continue
            if info.file_size > MAX_FILE_BYTES:
                raise UpdateError("The update contains an unexpectedly large file, so nothing was changed.")
            target = _safe_target(Path(root), info.filename[len(prefix):])
            if target is not None:
                planned.append((info, target))
        if not any(t.parts[-2:] == ("golpograph", "__init__.py") for _, t in planned):
            raise UpdateError("The update did not look like GolpoGraph Voice Studio, so nothing was changed.")
        for info, target in planned:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(target.name + ".update-tmp")
            tmp.write_bytes(archive.read(info))
            os.replace(tmp, target)
            written += 1
    return written


# ---------------------------------------------------------------------------
# public API
# ---------------------------------------------------------------------------

def check(root: Path = ROOT, fetch: Fetcher = _http_get) -> dict:
    """Look for a newer version. Never raises: problems come back as ``error``."""
    info = {"current": __version__, "checked_at": int(time.time()), "available": False, "error": None,
            "method": "git" if is_git_checkout(root) else "zip", "latest": __version__, "behind": 0}
    try:
        info.update(_check_git(root) if info["method"] == "git" else _check_zip(fetch))
    except UpdateError as exc:
        info["error"] = str(exc)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        info["error"] = f"Update check failed: {exc}"
    return info


def apply(root: Path = ROOT, fetch: Fetcher = _http_get) -> dict:
    """Install the newest version. Raises ``UpdateError`` with a readable message on failure."""
    if is_git_checkout(root):
        _apply_git(root)
        return {"method": "git", "files": None}
    data = fetch(ZIP_URL.format(repo=_repo(), branch=BRANCH), MAX_ZIP_BYTES)
    return {"method": "zip", "files": apply_zip(Path(root), data)}


def disabled() -> bool:
    return os.environ.get("GOLPOGRAPH_NO_UPDATE", "").strip().lower() in ("1", "true", "yes")


def start_background_checker(state, interval: int = CHECK_INTERVAL_S) -> threading.Thread:
    """Re-check GitHub every few hours and keep the result in ``state.update_info`` for the UI banner."""
    def loop() -> None:
        while True:
            result = check()
            with state.lock:
                state.update_info = result
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="golpograph-update-check", daemon=True)
    thread.start()
    return thread


def relaunch_args(argv: list[str]) -> list[str]:
    return [sys.executable, "-m", "golpograph", *argv]
