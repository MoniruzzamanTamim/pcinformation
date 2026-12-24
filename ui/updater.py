from __future__ import annotations

from dataclasses import dataclass
from html.parser import HTMLParser
import hashlib
import hmac
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.error import HTTPError, URLError
from urllib.parse import quote, unquote, urljoin, urlsplit
from urllib.request import Request, urlopen


APP_VERSION = "1.0.2"
REPOSITORY_OWNER = "MoniruzzamanTamim"
REPOSITORY_NAME = "pcinformation"
ASSET_NAME = "CPUZX-PY.exe"
LATEST_RELEASE_URL = (
    f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/latest"
)
MAX_PAGE_BYTES = 2 * 1024 * 1024
MAX_UPDATE_BYTES = 512 * 1024 * 1024


class UpdateError(Exception):
    pass


@dataclass(frozen=True)
class ReleaseInfo:
    tag: str
    version: tuple[int, int, int]
    asset_url: str
    sha256: str
    asset_size: int | None
    page_url: str


class _ReleaseAssetParser(HTMLParser):
    def __init__(self, expected_asset_href: str) -> None:
        super().__init__()
        self.expected_asset_href = expected_asset_href
        self.asset_found = False
        self.digest: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "a" and attributes.get("href") == self.expected_asset_href:
            self.asset_found = True
        if (
            tag == "clipboard-copy"
            and attributes.get("aria-label") == f"Copy to clipboard digest for {ASSET_NAME}"
        ):
            value = attributes.get("value")
            self.digest = value


def parse_version(value: str) -> tuple[int, int, int]:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", value.strip())
    if match is None:
        raise UpdateError(f"Unsupported release version: {value}")
    return tuple(int(part) for part in match.groups())


def is_newer_version(candidate: tuple[int, int, int], current: str = APP_VERSION) -> bool:
    return candidate > parse_version(current)


def parse_latest_release(tag: str, asset_page: str) -> ReleaseInfo:
    version = parse_version(tag)
    encoded_tag = quote(tag, safe="")
    expected_asset_path = (
        f"/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/download/"
        f"{encoded_tag}/{ASSET_NAME}"
    )
    parser = _ReleaseAssetParser(expected_asset_path)
    parser.feed(asset_page)
    if not parser.asset_found:
        raise UpdateError(f"The release is missing {ASSET_NAME}.")

    digest_match = re.fullmatch(r"sha256:([a-fA-F0-9]{64})", parser.digest or "")
    if digest_match is None:
        raise UpdateError("The release asset has no valid GitHub SHA-256 digest.")

    return ReleaseInfo(
        tag=tag,
        version=version,
        asset_url=urljoin("https://github.com", expected_asset_path),
        sha256=digest_match.group(1).lower(),
        asset_size=None,
        page_url=(
            f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/tag/"
            f"{encoded_tag}"
        ),
    )


def _read_github_page(url: str) -> tuple[str, str]:
    request = Request(
        url,
        headers={"Accept": "text/html", "User-Agent": "CPUZX-PY-Updater"},
    )
    try:
        with urlopen(request, timeout=15) as response:
            content = response.read(MAX_PAGE_BYTES + 1)
            final_url = response.geturl()
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        raise UpdateError(f"Could not check GitHub Releases: {exc}") from exc
    if len(content) > MAX_PAGE_BYTES:
        raise UpdateError("GitHub returned an unexpectedly large release page.")
    try:
        return content.decode("utf-8"), final_url
    except UnicodeDecodeError as exc:
        raise UpdateError("GitHub returned an invalid release page.") from exc


def _tag_from_latest_url(final_url: str) -> str:
    parsed_url = urlsplit(final_url)
    expected_prefix = f"/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/tag/"
    path = unquote(parsed_url.path)
    if parsed_url.scheme != "https" or parsed_url.netloc != "github.com":
        raise UpdateError("GitHub redirected the release check to an unexpected page.")
    if not path.startswith(expected_prefix):
        raise UpdateError("Could not identify the latest stable release tag.")
    tag = path[len(expected_prefix):]
    if not tag or "/" in tag:
        raise UpdateError("GitHub returned an invalid release tag.")
    parse_version(tag)
    return tag


def fetch_latest_release() -> ReleaseInfo:
    _, latest_url = _read_github_page(LATEST_RELEASE_URL)
    tag = _tag_from_latest_url(latest_url)
    fragment_url = (
        f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/"
        f"expanded_assets/{quote(tag, safe='')}"
    )
    asset_page, asset_page_url = _read_github_page(fragment_url)
    expected_fragment_path = (
        f"/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/expanded_assets/"
        f"{quote(tag, safe='')}"
    )
    parsed_fragment_url = urlsplit(asset_page_url)
    if (
        parsed_fragment_url.scheme != "https"
        or parsed_fragment_url.netloc != "github.com"
        or parsed_fragment_url.path != expected_fragment_path
    ):
        raise UpdateError("GitHub redirected the asset check to an unexpected page.")
    return parse_latest_release(tag, asset_page)


def download_release_asset(release: ReleaseInfo, destination: Path) -> Path:
    partial_path = destination.with_name(destination.name + ".part")
    request = Request(
        release.asset_url,
        headers={"User-Agent": "CPUZX-PY-Updater", "Accept": "application/octet-stream"},
    )
    digest = hashlib.sha256()
    downloaded = 0

    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if partial_path.exists():
            partial_path.unlink()
        with urlopen(request, timeout=60) as response, partial_path.open("wb") as output:
            while chunk := response.read(1024 * 1024):
                output.write(chunk)
                digest.update(chunk)
                downloaded += len(chunk)
                if downloaded > MAX_UPDATE_BYTES:
                    raise UpdateError("The update asset exceeds the maximum supported size.")

        if release.asset_size is not None and downloaded != release.asset_size:
            raise UpdateError(
                f"Downloaded size mismatch: expected {release.asset_size} bytes, got {downloaded}."
            )
        if not hmac.compare_digest(digest.hexdigest(), release.sha256):
            raise UpdateError("The downloaded update failed its SHA-256 check.")
        os.replace(partial_path, destination)
    except UpdateError:
        _remove_partial(partial_path)
        raise
    except (HTTPError, URLError, TimeoutError, OSError) as exc:
        _remove_partial(partial_path)
        raise UpdateError(f"Could not download the update: {exc}") from exc

    return destination


def _remove_partial(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass


def update_failure_marker(executable: Path) -> Path:
    return executable.with_name(f"{executable.stem}.update-failed.txt")


def read_update_failure(executable: Path) -> str | None:
    marker = update_failure_marker(executable)
    if not marker.is_file():
        return None
    try:
        message = marker.read_text(encoding="utf-8").strip()
    except OSError as exc:
        return f"The previous update could not be applied: {exc}"
    try:
        marker.unlink()
    except OSError:
        pass
    return message or "The previous update could not be applied. Please retry."


def launch_update(staged_executable: Path, executable: Path, process_id: int) -> None:
    if os.name != "nt":
        raise UpdateError("Applying updates is supported only in the Windows executable.")
    if not getattr(sys, "frozen", False):
        raise UpdateError("Run the packaged CPUZX-PY.exe to install updates.")
    if executable.name.casefold() != ASSET_NAME.casefold():
        raise UpdateError(f"The installed app must be named {ASSET_NAME}.")
    if staged_executable.parent.resolve() != executable.parent.resolve():
        raise UpdateError("The staged update must be beside the installed executable.")
    if not staged_executable.is_file():
        raise UpdateError("The verified update file is missing.")

    script = r"""
param(
    [Parameter(Mandatory = $true)][string]$ExecutablePath,
    [Parameter(Mandatory = $true)][string]$StagedPath,
    [Parameter(Mandatory = $true)][int]$ProcessId,
    [Parameter(Mandatory = $true)][string]$FailureMarker,
    [Parameter(Mandatory = $true)][string]$ScriptPath
)
$ErrorActionPreference = 'Stop'
try {
    while (Get-Process -Id $ProcessId -ErrorAction SilentlyContinue) {
        Start-Sleep -Milliseconds 500
    }
    Move-Item -LiteralPath $StagedPath -Destination $ExecutablePath -Force
    Start-Process -FilePath $ExecutablePath
}
catch {
    try {
        Set-Content -LiteralPath $FailureMarker -Value $_.Exception.Message -Encoding UTF8
    }
    catch {
    }
}
finally {
    Remove-Item -LiteralPath $ScriptPath -Force -ErrorAction SilentlyContinue
}
"""
    descriptor, script_name = tempfile.mkstemp(prefix="cpuzx-update-", suffix=".ps1")
    script_path = Path(script_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as script_file:
            script_file.write(script)
        subprocess.Popen(
            [
                "powershell.exe",
                "-NoProfile",
                "-NonInteractive",
                "-WindowStyle",
                "Hidden",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(script_path),
                str(executable),
                str(staged_executable),
                str(process_id),
                str(update_failure_marker(executable)),
                str(script_path),
            ],
            cwd=str(executable.parent),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        if script_path.exists():
            script_path.unlink()
        raise UpdateError(f"Could not start the updater: {exc}") from exc

