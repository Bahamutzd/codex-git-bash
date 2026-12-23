"""把自编译的 codex.exe 和官方配套文件打成可直接安装的 npm 包。

fetch  下载官方主包与平台包，组装成与官方安装结果一致的目录。
pack   替换 codex.exe、更新哈希清单并打包。
verify 离线安装到临时目录，核对全部文件与版本号。
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

REGISTRY = "https://registry.npmjs.org"
PLATFORM = "win32-x64"
PLATFORM_PACKAGE = f"@openai/codex-{PLATFORM}"
PACKAGE_DIR = Path("npm-package")
PLATFORM_DIR = PACKAGE_DIR / "node_modules" / PLATFORM_PACKAGE
VENDOR_DIR = PLATFORM_DIR / "vendor" / "x86_64-pc-windows-msvc"
ENTRYPOINT = "bin/codex.exe"
VOICE_MANIFEST = "codex-resources/voice/manifest.json"
OUTPUT = Path(f"codex-npm-{PLATFORM}.tgz")


def npm(*args):
    executable = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if executable is None:
        raise SystemExit("npm not found on PATH")
    return subprocess.run(
        [executable, *map(str, args)], check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout.strip()


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def build_manifest(official, version):
    """平台包改为随主包内置，安装时不再从 npm 仓库下载。"""
    if official["version"] != version:
        raise SystemExit(f"Expected npm package {version}, got {official['version']}")
    manifest = {key: value for key, value in official.items() if key != "optionalDependencies"}
    manifest["os"] = ["win32"]
    manifest["cpu"] = ["x64"]
    manifest["dependencies"] = {PLATFORM_PACKAGE: official["optionalDependencies"][PLATFORM_PACKAGE]}
    manifest["bundleDependencies"] = [PLATFORM_PACKAGE]
    return manifest


def update_voice_manifest(vendor_dir):
    """语音组件清单记录了 codex.exe 的哈希，必须与替换后的文件一致。"""
    path = vendor_dir / VOICE_MANIFEST
    if not path.is_file():
        return
    manifest = json.loads(path.read_text(encoding="utf-8"))
    if ENTRYPOINT in manifest.get("sha256", {}):
        manifest["sha256"][ENTRYPOINT] = sha256(vendor_dir / ENTRYPOINT)
        write_json(path, manifest)


def extract(archive, destination):
    with tempfile.TemporaryDirectory(dir=".") as temp:
        with tarfile.open(archive) as tar:
            tar.extractall(temp, filter="data")
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(Path(temp) / "package", destination)


def fetch(version):
    if PACKAGE_DIR.exists():
        raise SystemExit(f"{PACKAGE_DIR} already exists")
    with tempfile.TemporaryDirectory(dir=".") as temp:
        for spec, destination in (
            (version, PACKAGE_DIR),
            (f"{version}-{PLATFORM}", PLATFORM_DIR),
        ):
            npm("pack", f"@openai/codex@{spec}", "--pack-destination", temp, "--registry", REGISTRY)
            extract(Path(temp) / f"openai-codex-{spec}.tgz", destination)
    if not (VENDOR_DIR / ENTRYPOINT).is_file():
        raise SystemExit(f"Official package layout changed: {VENDOR_DIR / ENTRYPOINT} is missing")
    path = PACKAGE_DIR / "package.json"
    write_json(path, build_manifest(json.loads(path.read_text(encoding="utf-8")), version))


def pack(executable):
    shutil.copyfile(executable, VENDOR_DIR / ENTRYPOINT)
    update_voice_manifest(VENDOR_DIR)
    with tempfile.TemporaryDirectory(dir=".") as temp:
        npm("pack", f"./{PACKAGE_DIR.as_posix()}", "--pack-destination", temp)
        (archive,) = Path(temp).glob("*.tgz")
        shutil.move(archive, OUTPUT)
    print(f"{sha256(OUTPUT)}  {OUTPUT}")


def tree_hashes(root):
    return {
        path.relative_to(root).as_posix(): sha256(path) for path in root.rglob("*") if path.is_file()
    }


def verify(version):
    with tempfile.TemporaryDirectory() as prefix:
        # 离线安装可以保证所有文件都来自安装包本身。
        npm("install", "-g", "--offline", "--prefix", prefix, OUTPUT.resolve())
        root = Path(npm("root", "-g", "--prefix", prefix))
        expected = tree_hashes(PACKAGE_DIR)
        actual = tree_hashes(root / "@openai" / "codex")
        different = sorted(
            path for path in expected.keys() | actual.keys() if expected.get(path) != actual.get(path)
        )
        if different:
            raise SystemExit("Installed files differ from the package:\n" + "\n".join(different))
        output = subprocess.check_output(
            [Path(prefix) / "codex.cmd", "--version"], encoding="utf-8"
        ).strip()
        if output != f"codex-cli {version}":
            raise SystemExit(f"Expected codex-cli {version}, got {output}")
    print(f"Verified {len(expected)} installed files, {output}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("fetch").add_argument("version")
    commands.add_parser("pack").add_argument("executable", type=Path)
    commands.add_parser("verify").add_argument("version")
    args = parser.parse_args()
    if args.command == "fetch":
        fetch(args.version)
    elif args.command == "pack":
        pack(args.executable)
    else:
        verify(args.version)


if __name__ == "__main__":
    main()
