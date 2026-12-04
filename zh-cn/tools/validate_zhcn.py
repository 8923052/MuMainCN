"""Validate the zh-CN patch against an upstream data tree.

Runs the real injector on a throw-away copy of the upstream data, then reports what
the built client would actually contain:

    python zh-cn/tools/validate_zhcn.py                     # 用 zh-cn/upstream/Data 快照
    python zh-cn/tools/validate_zhcn.py --data ../MuMain/src/bin/Data
    python zh-cn/tools/validate_zhcn.py --corpus ../mu-zhcn-localization
    python zh-cn/tools/validate_zhcn.py --update-snapshot --data ../MuMain/src/bin/Data

Checks:
  1. reach   每个补丁节点都能落到目标文件里（锚点定位字段本身的提示不算失败）
  2. legality 注入后不存在只有 zh-CN、没有 en 的节点（客户端会拒绝加载）
  3. coverage 上游文本里还有多少没翻译
  4. s6term   物品名与 S6 语料 item.txt 逐条一致（需要 --corpus）
  5. spacing  模板变量与汉字之间是否留了空格

Exit code: 0 通过（允许 coverage 有未译项），1 有硬失败（legality / s6term / reach）。
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import inject_zhcn  # noqa: E402  (同目录的注入器，复用它的匹配与合并逻辑)

CJK = r"\u4e00-\u9fff"
VAR_THEN_CJK = re.compile(rf"(\{{[a-zA-Z][A-Za-z0-9]*\}})([{CJK}])")
CJK_THEN_VAR = re.compile(rf"([{CJK}])(\{{[a-zA-Z][A-Za-z0-9]*\}})")


@dataclass
class Report:
    reach_missing: list[str] = field(default_factory=list)
    reach_warnings: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    injected: int = 0
    illegal: list[str] = field(default_factory=list)
    untranslated: dict[str, int] = field(default_factory=dict)
    untranslated_samples: list[tuple[str, str, str]] = field(default_factory=list)
    s6_diff: list[tuple[str, str, str, str]] = field(default_factory=list)
    spacing: list[tuple[str, str]] = field(default_factory=list)
    files: int = 0


def walk_texts(node, path, out):
    """Collect (path, en) for every node that carries an English text."""
    if isinstance(node, dict):
        if isinstance(node.get("en"), str):
            out.append((path, node["en"], node.get("zh-CN")))
            return
        for key, value in node.items():
            walk_texts(value, f"{path}.{key}" if path else key, out)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            walk_texts(value, f"{path}[{i}]", out)


def needs_translation(en: str) -> bool:
    """False for templates that only reorder placeholders, e.g. "{name} +{level}"."""
    return re.search(r"[A-Za-z]{1,}", re.sub(r"\{[a-zA-Z][A-Za-z0-9]*\}", "", en)) is not None


def s6_item_names(corpus: Path) -> dict[str, str]:
    """(group,index) -> name from the S6 item.txt, which is split by bare group lines."""
    path = corpus / "data" / "txt" / "item.txt"
    if not path.is_file():
        return {}
    names, group = {}, None
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        text = line.strip()
        if not text or text.startswith("//"):
            continue
        if text.isdigit():
            group = int(text)
            continue
        match = re.match(r'^(\d+)\s+[-\d]+\s+[-\d]+.*?"([^"]*)"', text)
        if match and group is not None:
            names[f"{group},{int(match.group(1))}"] = match.group(2)
    return names


def check(data_root: Path, patch_root: Path, corpus: Path | None) -> Report:
    report = Report()
    work = Path(tempfile.mkdtemp(prefix="zhcn-validate-"))
    try:
        injected_root = work / "Data"
        shutil.copytree(data_root, injected_root)

        for patch_path in sorted(patch_root.rglob("*.json")):
            rel = patch_path.relative_to(patch_root)
            target_path = injected_root / rel
            if not target_path.is_file():
                report.skipped.append(f"{rel}: 上游没有同名文件")
                continue

            patch = json.loads(patch_path.read_text(encoding="utf-8"))
            target = json.loads(target_path.read_text(encoding="utf-8"))
            keymap = patch.get("_key", {}) if isinstance(patch, dict) else {}

            stats = inject_zhcn.Stats()
            inject_zhcn.merge(target, patch, keymap, "", stats, True)
            report.injected += stats.injected
            report.files += 1
            report.reach_warnings += [f"{rel}: {w}" for w in stats.warnings]

            # 锚点定位字段本身会落进 stats.missing（目标里是嵌套结构、补丁里是扁平键），
            # 这类提示对注入结果没有影响。
            anchors = tuple(f".{name}" for name in keymap.values())
            for item in stats.missing:
                if anchors and item.endswith(anchors):
                    continue
                report.reach_missing.append(f"{rel}: {item}")

            target_path.write_text(json.dumps(target, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

            # 空格规则只查我们自己写的值；上游自带的中文（如 BuffTexts.json）不归本补丁管。
            patch_texts = []
            walk_texts(patch, "", patch_texts)
            for path, _en, zh in patch_texts:
                if zh is None or not isinstance(zh, str):
                    continue
                if VAR_THEN_CJK.search(zh) or CJK_THEN_VAR.search(zh):
                    report.spacing.append((f"{rel} {path}", zh))

        # 注入后的全量体检
        for doc_path in sorted(injected_root.rglob("*.json")):
            rel = doc_path.relative_to(injected_root)
            doc = json.loads(doc_path.read_text(encoding="utf-8"))
            texts = []
            walk_texts(doc, "", texts)
            missing = 0
            for path, en, zh in texts:
                if zh is None:
                    if not needs_translation(en):
                        continue
                    missing += 1
                    if len(report.untranslated_samples) < 40:
                        report.untranslated_samples.append((str(rel), path, en))
            if missing:
                report.untranslated[str(rel)] = missing

        # 只有 zh-CN、没有 en 的节点 → 客户端启动会报 must have an English text
        for doc_path in sorted(injected_root.rglob("*.json")):
            rel = doc_path.relative_to(injected_root)
            stack = [(json.loads(doc_path.read_text(encoding="utf-8")), "")]
            while stack:
                node, path = stack.pop()
                if isinstance(node, dict):
                    if "zh-CN" in node and "en" not in node:
                        report.illegal.append(f"{rel}: {path or '.'}")
                        continue
                    for key, value in node.items():
                        stack.append((value, f"{path}.{key}" if path else key))
                elif isinstance(node, list):
                    for i, value in enumerate(node):
                        stack.append((value, f"{path}[{i}]"))

        # 物品名 vs S6 item.txt
        if corpus:
            s6 = s6_item_names(corpus)
            if s6:
                for patch_path in sorted((patch_root / "Items").glob("Group*.json")):
                    group = int(re.search(r"Group(\d+)", patch_path.name).group(1))
                    for item in json.loads(patch_path.read_text(encoding="utf-8")).get("items", []):
                        zh = (item.get("name") or {}).get("zh-CN")
                        want = s6.get(f"{group},{item.get('number')}")
                        if zh and want and zh != want:
                            report.s6_diff.append((patch_path.name, str(item.get("number")), want, zh))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return report


def to_markdown(report: Report, data_root: Path, patch_root: Path) -> str:
    total_untranslated = sum(report.untranslated.values())
    lines = [
        "# 上游数据校验报告",
        "",
        f"- 上游数据：`{data_root}`",
        f"- 补丁目录：`{patch_root}`",
        f"- 补丁文件：{report.files} 个，注入文本 {report.injected} 条",
        "",
        "## 结论",
        "",
        "| 检查 | 结果 |",
        "|---|---|",
        f"| 补丁节点落点 | {'通过' if not report.reach_missing else f'{len(report.reach_missing)} 处未命中'} |",
        f"| 缺 en 的节点 | {'通过' if not report.illegal else f'{len(report.illegal)} 处（客户端会拒绝加载）'} |",
        f"| 物品名 vs S6 | {'通过' if not report.s6_diff else f'{len(report.s6_diff)} 处不一致'} |",
        f"| 占位符空格 | {'通过' if not report.spacing else f'{len(report.spacing)} 处待确认'} |",
        f"| 未翻译文本 | {total_untranslated} 条（{len(report.untranslated)} 个文件） |",
        "",
    ]
    if report.reach_missing:
        lines += ["## 未命中的补丁节点", "", "补丁写的节点在上游里找不到，说明上游结构变了：", ""]
        lines += [f"- `{item}`" for item in report.reach_missing]
        lines.append("")
    if report.skipped:
        lines += ["## 跳过的补丁文件", ""] + [f"- {item}" for item in report.skipped] + [""]
    if report.illegal:
        lines += ["## 缺 en 的节点", ""] + [f"- `{item}`" for item in report.illegal] + [""]
    if report.s6_diff:
        lines += ["## 物品名与 S6 不一致", "", "| 文件 | 编号 | S6 | 补丁 |", "|---|---|---|---|"]
        lines += [f"| {f} | {n} | {w} | **{z}** |" for f, n, w, z in report.s6_diff]
        lines.append("")
    if report.spacing:
        lines += ["## 占位符空格待确认", ""]
        seen = set()
        for where, text in report.spacing:
            if text in seen:
                continue
            seen.add(text)
            lines.append(f"- `{where}` → `{text}`")
        lines.append("")
    if report.untranslated:
        lines += ["## 未翻译统计", "", "| 文件 | 未译条数 |", "|---|---|"]
        lines += [f"| {name} | {count} |" for name, count in sorted(report.untranslated.items(), key=lambda kv: -kv[1])]
        lines.append("")
        if report.untranslated_samples:
            lines += ["样例：", ""]
            lines += [f"- `{where}` ← `{en[:70]}`" for where, path, en in report.untranslated_samples[:20]]
            lines.append("")
    return "\n".join(lines)


def _git(data_root: Path, *args: str) -> str:
    import subprocess
    try:
        out = subprocess.run(["git", "-C", str(data_root), *args], capture_output=True, text=True, check=False)
        return out.stdout.strip()
    except OSError:
        return ""


def update_snapshot(data_root: Path, snapshot_root: Path) -> int:
    """Copy the localizable part of the upstream data tree into the repository.

    Only *.json is taken: that is what the injector edits. Textures, models, sounds and
    the legacy Data/Local/Eng/*.bmd stay out of the repo.
    """
    if snapshot_root.exists():
        shutil.rmtree(snapshot_root)
    count = 0
    for path in sorted(data_root.rglob("*.json")):
        out = snapshot_root / path.relative_to(data_root)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, out)
        count += 1

    version = {
        "source": str(data_root),
        "commit": _git(data_root, "rev-parse", "HEAD"),
        "describe": _git(data_root, "describe", "--tags"),
        "commitDate": _git(data_root, "log", "-1", "--format=%ci"),
        "note": "只抽取可汉化的 *.json（注入目标）；纹理/模型/音效与 Data/Local/Eng/*.bmd 不入库。",
        "files": count,
    }
    (snapshot_root.parent / "VERSION.json").write_text(
        json.dumps(version, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"快照已更新：{count} 个 JSON → {snapshot_root}")
    print(f"版本：{version['describe'] or version['commit'][:12]}  {version['commitDate']}")
    return 0


def use_utf8_console() -> None:
    """Make the summary lines survive a non-UTF-8 console.

    In CI (and inside pwsh) stdout is a pipe, so Python falls back to the ANSI code
    page (cp1252 on the Windows runners) and ``print()`` of any Chinese character
    raises UnicodeEncodeError. That crashed the validation step and failed the build.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # 3.6 或已被重定向成非 TextIOWrapper
            pass


def main() -> int:
    use_utf8_console()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", default="zh-cn/upstream/Data", help="上游 Data 目录（默认用仓库内快照）")
    parser.add_argument("--patch-dir", default="zh-cn/Data")
    parser.add_argument("--corpus", default=None, help="mu-zhcn-localization 目录，给了才做 S6 术语比对")
    parser.add_argument("--report", default="zh-cn/audit/上游校验报告.md")
    parser.add_argument("--update-snapshot", action="store_true", help="从 --data 刷新 zh-cn/upstream/Data 快照")
    args = parser.parse_args()

    data_root = Path(args.data)
    if not data_root.is_dir():
        print(f"no data folder: {data_root}")
        return 1
    if args.update_snapshot:
        return update_snapshot(data_root, Path("zh-cn/upstream/Data"))

    corpus = Path(args.corpus) if args.corpus else None
    report = check(data_root, Path(args.patch_dir), corpus)

    markdown = to_markdown(report, data_root, Path(args.patch_dir))
    out = Path(args.report)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(markdown, encoding="utf-8")

    print(f"补丁文件 {report.files} 个，注入 {report.injected} 条")
    print(f"未命中 {len(report.reach_missing)}｜缺 en {len(report.illegal)}｜S6 差异 {len(report.s6_diff)}｜空格 {len(report.spacing)}｜未译 {sum(report.untranslated.values())}")
    print(f"报告：{out}")

    hard_fail = bool(report.illegal or report.s6_diff or report.reach_missing)
    return 1 if hard_fail else 0


if __name__ == "__main__":
    raise SystemExit(main())
