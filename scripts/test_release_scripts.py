"""验证 npm 包清单、语音组件哈希和 Latest 选择规则。"""
import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), Path(__file__).with_name(f"{name}.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


pack_npm = load("pack-npm")
latest = load("mark-latest-release")


def release(version, published_at="2026-01-01T00:00:00Z", **overrides):
    return {
        "tag_name": f"codex-git-bash-{version}-0123456789ab",
        "draft": False,
        "prerelease": False,
        "published_at": published_at,
        "assets": ["codex.exe", latest.ASSET],
    } | overrides


class PackageTests(unittest.TestCase):
    OFFICIAL = {
        "name": "@openai/codex",
        "version": "1.2.3",
        "optionalDependencies": {
            "@openai/codex-linux-x64": "npm:@openai/codex@1.2.3-linux-x64",
            "@openai/codex-win32-x64": "npm:@openai/codex@1.2.3-win32-x64",
        },
    }

    def test_only_windows_platform_package_is_bundled(self):
        self.assertEqual(
            pack_npm.build_manifest(self.OFFICIAL, "1.2.3"),
            {
                "name": "@openai/codex",
                "version": "1.2.3",
                "os": ["win32"],
                "cpu": ["x64"],
                "dependencies": {"@openai/codex-win32-x64": "npm:@openai/codex@1.2.3-win32-x64"},
                "bundleDependencies": ["@openai/codex-win32-x64"],
            },
        )

    def test_version_mismatch_is_rejected(self):
        with self.assertRaises(SystemExit):
            pack_npm.build_manifest(self.OFFICIAL, "1.2.4")

    def test_voice_manifest_matches_replaced_executable(self):
        with tempfile.TemporaryDirectory() as temp:
            vendor = Path(temp)
            executable = vendor / pack_npm.ENTRYPOINT
            manifest = vendor / pack_npm.VOICE_MANIFEST
            for path in (executable, manifest):
                path.parent.mkdir(parents=True, exist_ok=True)
            executable.write_bytes(b"custom")
            manifest.write_text(json.dumps({"sha256": {pack_npm.ENTRYPOINT: "old", "other.dll": "same"}}))
            pack_npm.update_voice_manifest(vendor)
            self.assertEqual(
                json.loads(manifest.read_text())["sha256"],
                {pack_npm.ENTRYPOINT: hashlib.sha256(b"custom").hexdigest(), "other.dll": "same"},
            )


class LatestReleaseTests(unittest.TestCase):
    def test_highest_version_wins_over_publish_time(self):
        releases = [release("0.99.0", "2026-03-01T00:00:00Z"), release("0.100.0")]
        self.assertEqual(latest.select_latest(releases), releases[1]["tag_name"])

    def test_newest_build_wins_for_same_version(self):
        rebuilt = release("1.0.0", "2026-02-01T00:00:00Z", tag_name="codex-git-bash-1.0.0-000000000000")
        self.assertEqual(latest.select_latest([release("1.0.0"), rebuilt]), rebuilt["tag_name"])

    def test_releases_without_npm_package_are_ignored(self):
        releases = [release("2.0.0", assets=["codex.exe"]), release("1.0.0")]
        self.assertEqual(latest.select_latest(releases), releases[1]["tag_name"])
        self.assertIsNone(latest.select_latest(releases[:1]))


if __name__ == "__main__":
    unittest.main()
