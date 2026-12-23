"""把版本最高且带 npm 安装包的 Release 标为 Latest，客户端更新以它为准。"""
import json
import os
import re
import subprocess

ASSET = "codex-npm-win32-x64.tgz"
TAG = re.compile(r"codex-git-bash-(\d+)\.(\d+)\.(\d+)-[0-9a-f]{12}")


def select_latest(releases):
    """同一版本有多次构建时取发布时间最晚的一个。"""
    candidates = []
    for release in releases:
        match = TAG.fullmatch(release["tag_name"])
        if match and not release["draft"] and not release["prerelease"] and ASSET in release["assets"]:
            version = tuple(map(int, match.groups()))
            candidates.append((version, release["published_at"], release["tag_name"]))
    return max(candidates)[2] if candidates else None


def main():
    repository = os.environ["GITHUB_REPOSITORY"]
    output = subprocess.check_output(
        [
            "gh", "api", "--paginate", f"repos/{repository}/releases?per_page=100",
            "--jq", ".[] | {tag_name, draft, prerelease, published_at, assets: [.assets[].name]}",
        ],
        encoding="utf-8",
    )
    tag = select_latest(json.loads(line) for line in output.splitlines() if line.strip())
    if tag is None:
        raise SystemExit(f"No release contains {ASSET}")
    subprocess.run(["gh", "release", "edit", tag, "--repo", repository, "--latest"], check=True)
    print(f"Latest release: {tag}")


if __name__ == "__main__":
    main()
