"""Extract the localizable part of the upstream client from its latest release tag.

The upstream working copy lives on a branch and moves every day, so extracting from it
gives a snapshot that matches no release. The build we ship is made from a tag, so this
script checks that tag out first, copies `src/bin/Data/**/*.json`, and always returns the
repository to the branch it was on — even when the copy fails.

    python zh-cn/tools/extract_upstream.py                      # 最新 v* tag
    python zh-cn/tools/extract_upstream.py --tag v1.50.0
    python zh-cn/tools/extract_upstream.py --repo ../MuMain --out zh-cn/upstream
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path


def git(repo: Path, *args: str, check: bool = True) -> str:
    result = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    if check and result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{result.stderr.strip()}")
    return result.stdout.strip()


def latest_release_tag(repo: Path) -> str:
    """Highest v* tag by version order; the data-* tags are data snapshots, not releases."""
    tags = [t for t in git(repo, "tag", "--sort=-v:refname", "--list", "v*").splitlines() if t.strip()]
    if not tags:
        raise SystemExit("no v* release tag found")
    return tags[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--repo", default="../MuMain", help="上游仓库路径")
    parser.add_argument("--out", default="zh-cn/upstream", help="快照输出目录（含 Data/ 与 VERSION.json）")
    parser.add_argument("--tag", default=None, help="指定 tag，默认取最新 v*")
    args = parser.parse_args()

    repo = Path(args.repo).resolve()
    if not (repo / ".git").exists():
        raise SystemExit(f"not a git repository: {repo}")

    tag = args.tag or latest_release_tag(repo)
    dirty = git(repo, "status", "--porcelain", "--untracked-files=no")
    if dirty:
        raise SystemExit(f"upstream has uncommitted changes, commit or stash them first:\n{dirty}")

    original = git(repo, "rev-parse", "--abbrev-ref", "HEAD")
    if original == "HEAD":  # already detached
        original = git(repo, "rev-parse", "HEAD")
    print(f"上游当前：{original} → 检出发行版 {tag}")

    out_root = Path(args.out)
    data_dir = out_root / "Data"
    try:
        git(repo, "checkout", "--detach", tag)
        source = repo / "src" / "bin" / "Data"
        if not source.is_dir():
            raise SystemExit(f"no data folder in {tag}: {source}")

        if data_dir.exists():
            shutil.rmtree(data_dir)
        count = 0
        for path in sorted(source.rglob("*.json")):
            target = data_dir / path.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, target)
            count += 1

        version = {
            "source": "src/bin/Data",
            "tag": tag,
            "commit": git(repo, "rev-parse", tag),
            "commitDate": git(repo, "log", "-1", "--format=%ci", tag),
            "note": "只抽取可汉化的 *.json（注入目标）；纹理/模型/音效与 Data/Local/Eng/*.bmd 不入库。",
            "files": count,
        }
        (out_root / "VERSION.json").write_text(
            json.dumps(version, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        print(f"已抽取 {count} 个 JSON → {data_dir}")
        print(f"版本：{tag}  {version['commitDate']}")
    finally:
        git(repo, "checkout", original, check=False)
        restored = git(repo, "rev-parse", "--abbrev-ref", "HEAD", check=False)
        print(f"上游已恢复：{restored or original}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
