"""Inject the Chinese patch files into src/bin/Data before a build.

Each file under the patch folder mirrors a file of the same relative path below the
data folder and holds only the nodes that need a "zh-CN" field, in the same shape:

    zh-cn/Data/Items/Group00_Sword.json   ->  src/bin/Data/Items/Group00_Sword.json

A list in the patch is matched to the target list by a stable field, declared once at
the top of the patch file, so an insertion upstream does not shift the translations:

    {"_key": {"items": "number"}, "items": [{"number": 0, "name": {"zh-CN": "短剑"}}]}

Without a declared field a list is matched by index and a warning is printed, because
an inserted entry would move every translation after it.

Existing "zh-CN" values are kept unless --overwrite is given, so an upstream translation
is never replaced by accident. The script writes only the files it changes, and only
inside the data folder: keep that tree out of the commit (see zh-cn/README.md).
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass, field
from pathlib import Path

LOCALE = "zh-CN"


@dataclass
class Stats:
    injected: int = 0
    kept: int = 0
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def apply_path(node, path: str, zh: str, stats: Stats, overwrite: bool) -> None:
    """Write zh into the node a relative path like "description[0].text" points at."""
    cursor = node
    for name, index in re.findall(r"([^.\[\]]+)|\[(\d+)\]", path):
        try:
            cursor = cursor[int(index)] if index else cursor[name]
        except (KeyError, IndexError, TypeError):
            stats.missing.append(f"{path} (path does not resolve)")
            return
    if not isinstance(cursor, dict):
        stats.missing.append(f"{path} (not a text node)")
        return
    if cursor.get(LOCALE) and not overwrite:
        stats.kept += 1
    else:
        cursor[LOCALE] = zh
        stats.injected += 1


def resolve_key(item: dict, field: str):
    """Read an anchor that may be a nested path like 'numbers[0].number'.

    Patch entries carry the anchor as a literal key; target entries are read by path.
    """
    if field in item:
        cursor = item[field]
    else:
        cursor = item
        for name, index in re.findall(r"([^.\[\]]+)|\[(\d+)\]", field):
            try:
                cursor = cursor[int(index)] if index else cursor[name]
            except (KeyError, IndexError, TypeError):
                return None
    try:
        hash(cursor)
        return cursor
    except TypeError:
        return json.dumps(cursor, sort_keys=True, ensure_ascii=False)


def is_text_container(value) -> bool:
    """True if a patch node only carries zh-CN strings (possibly nested).

    Some upstream records omit an optional text node entirely (e.g. Buffs
    without a description). Such nodes must be created instead of being
    reported as missing, otherwise a patch cannot supply the translation.
    """
    if not isinstance(value, dict):
        return False
    for key, item in value.items():
        if key == LOCALE and isinstance(item, str):
            continue
        if isinstance(item, dict) and is_text_container(item):
            continue
        return False
    return True


def merge(target, patch, keymap: dict[str, str], path: str, stats: Stats, overwrite: bool) -> None:
    if isinstance(patch, dict) and isinstance(target, dict):
        for key, value in patch.items():
            if key == "_key":
                continue
            # An entry may address its texts by relative path instead of mirroring the
            # shape, which keeps description arrays from having to be padded to length.
            if key == "_paths" and isinstance(value, dict):
                for rel, zh in value.items():
                    if isinstance(zh, str):
                        apply_path(target, rel, zh, stats, overwrite)
                continue
            here = f"{path}.{key}" if path else key
            if key == LOCALE and isinstance(value, str):
                if target.get(LOCALE) and not overwrite:
                    stats.kept += 1
                else:
                    target[LOCALE] = value
                    stats.injected += 1
            elif key not in target and is_text_container(value):
                target[key] = {}
                merge(target[key], value, keymap, here, stats, overwrite)
            elif key not in target:
                stats.missing.append(here)
            else:
                merge(target[key], value, keymap, here, stats, overwrite)
        return

    if isinstance(patch, list) and isinstance(target, list):
        field_name = keymap.get(path)
        if field_name:
            by_key = {resolve_key(item, field_name): item for item in target if isinstance(item, dict)}
            for index, item in enumerate(patch):
                if not isinstance(item, dict):
                    continue
                marker = resolve_key(item, field_name)
                if marker in by_key:
                    merge(by_key[marker], item, keymap, path, stats, overwrite)
                else:
                    stats.missing.append(f"{path}[{field_name}={marker}]")
        else:
            if len(patch) != len(target):
                stats.warnings.append(
                    f"{path}: matched by index, {len(patch)} patch entries vs {len(target)} target entries"
                )
            for index, item in enumerate(patch):
                if index < len(target):
                    merge(target[index], item, keymap, f"{path}[{index}]", stats, overwrite)
                else:
                    stats.missing.append(f"{path}[{index}]")
        return

    if isinstance(patch, (str, int, float, bool)) or patch is None:
        # A scalar other than zh-CN is only a locator (a key field), not a text to write.
        return

    stats.warnings.append(f"{path}: patch is {type(patch).__name__}, target is {type(target).__name__}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--patch-dir", default="zh-cn/Data")
    parser.add_argument("--data-dir", default="src/bin/Data")
    parser.add_argument("--overwrite", action="store_true", help="replace existing zh-CN values too")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    patch_root = Path(args.patch_dir)
    data_root = Path(args.data_dir)
    if not patch_root.is_dir():
        print(f"no patch folder: {patch_root}")
        return 0

    total_files = total_injected = 0
    for patch_path in sorted(patch_root.rglob("*.json")):
        rel = patch_path.relative_to(patch_root)
        target_path = data_root / rel
        if not target_path.is_file():
            print(f"  skip {rel}: no such target file")
            continue

        patch = json.loads(patch_path.read_text(encoding="utf-8"))
        target = json.loads(target_path.read_text(encoding="utf-8"))
        keymap = patch.get("_key", {}) if isinstance(patch, dict) else {}

        stats = Stats()
        merge(target, patch, keymap, "", stats, args.overwrite)

        if stats.injected:
            total_files += 1
            total_injected += stats.injected
            if not args.dry_run:
                target_path.write_text(
                    json.dumps(target, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
                )
        print(f"  {rel}: +{stats.injected} injected, {stats.kept} kept")
        for item in stats.missing[:5]:
            print(f"      missing node: {item}")
        if len(stats.missing) > 5:
            print(f"      ... and {len(stats.missing) - 5} more missing nodes")
        for warning in stats.warnings[:3]:
            print(f"      warn: {warning}")

    verb = "would inject" if args.dry_run else "injected"
    print(f"\n{verb} {total_injected} texts into {total_files} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
