import hashlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ui.updater import (
    ASSET_NAME,
    REPOSITORY_NAME,
    REPOSITORY_OWNER,
    ReleaseInfo,
    UpdateError,
    download_release_asset,
    is_newer_version,
    parse_latest_release,
    parse_version,
)


class UpdaterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.asset_data = b"verified executable bytes"
        self.release = ReleaseInfo(
            tag="v1.0.1",
            version=(1, 0, 1),
            asset_url=(
                f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/"
                f"download/v1.0.1/{ASSET_NAME}"
            ),
            sha256=hashlib.sha256(self.asset_data).hexdigest(),
            asset_size=len(self.asset_data),
            page_url=(
                f"https://github.com/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/tag/"
                "v1.0.1"
            ),
        )

    def test_version_parsing_and_order(self) -> None:
        self.assertEqual(parse_version("v1.2.3"), (1, 2, 3))
        self.assertTrue(is_newer_version((1, 0, 1), current="1.0.0"))
        self.assertFalse(is_newer_version((1, 0, 0), current="1.0.0"))
        with self.assertRaises(UpdateError):
            parse_version("latest")

    def test_release_parser_requires_repo_asset_digest(self) -> None:
        asset_href = (
            f"/{REPOSITORY_OWNER}/{REPOSITORY_NAME}/releases/download/"
            f"{self.release.tag}/{ASSET_NAME}"
        )
        asset_page = (
            f'<a href="{asset_href}">{ASSET_NAME}</a>'
            f'<clipboard-copy aria-label="Copy to clipboard digest for {ASSET_NAME}" '
            f'value="sha256:{self.release.sha256}"></clipboard-copy>'
        )
        parsed = parse_latest_release(self.release.tag, asset_page)
        self.assertEqual(parsed.tag, self.release.tag)
        self.assertEqual(parsed.asset_url, self.release.asset_url)
        self.assertEqual(parsed.sha256, self.release.sha256)

        missing_digest = asset_page.replace(
            f'value="sha256:{self.release.sha256}"',
            'value="not-a-digest"',
        )
        with self.assertRaisesRegex(UpdateError, "SHA-256"):
            parse_latest_release(self.release.tag, missing_digest)

    def test_download_verifies_digest_and_size(self) -> None:
        response = io.BytesIO(self.asset_data)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "CPUZX-PY.update.exe"
            with patch("ui.updater.urlopen", return_value=response):
                result = download_release_asset(self.release, target)
            self.assertEqual(result.read_bytes(), self.asset_data)
            self.assertFalse(target.with_name(target.name + ".part").exists())

    def test_download_rejects_checksum_mismatch(self) -> None:
        bad_release = ReleaseInfo(
            tag=self.release.tag,
            version=self.release.version,
            asset_url=self.release.asset_url,
            sha256="0" * 64,
            asset_size=self.release.asset_size,
            page_url=self.release.page_url,
        )
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "CPUZX-PY.update.exe"
            with patch("ui.updater.urlopen", return_value=io.BytesIO(self.asset_data)):
                with self.assertRaisesRegex(UpdateError, "SHA-256"):
                    download_release_asset(bad_release, target)
            self.assertFalse(target.exists())
            self.assertFalse(target.with_name(target.name + ".part").exists())


if __name__ == "__main__":
    unittest.main()
