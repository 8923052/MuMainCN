"""Turn an English-to-Chinese dictionary into data patches addressed by relative path.

The dictionary keys are the exact "en" values of the data files, so one translation
covers every entry that repeats the text, and a path-addressed patch never has to pad
description arrays to length.

    zh-cn/source/data-zh.json   {"Potion of bless": "祝福药水", ...}
    python zh-cn/tools/gen_data_patch.py
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

# array name -> the field that identifies one element stably
ANCHORS = {
    "items": "number",
    "monsters": "numbers[0].number",
    "definitions": "name",
    "tables": "name",
    "warps": "index",
    "masterSkills": "skill",
}


def resolve_key(item: dict, field: str):
    """Read an anchor that may be a nested path like 'numbers[0].number'."""
    if field in item:
        return item[field]
    cursor = item
    for name, index in __import__("re").findall(r"([^.\[\]]+)|\[(\d+)\]", field):
        try:
            cursor = cursor[int(index)] if index else cursor[name]
        except (KeyError, IndexError, TypeError):
            return None
    return cursor


def collect(node, path, found):
    """Collect (relative path, en) for every text node that has an en.

    Nodes that already carry a zh-CN are collected too: the upstream data ships its own
    (sometimes wrong) Chinese, and the audited dictionary has to win over it — the CI
    injection runs with --overwrite for the same reason.
    """
    if isinstance(node, dict):
        if isinstance(node.get("en"), str):
            found.append((path, node["en"]))
            return
        for key, value in node.items():
            collect(value, f"{path}.{key}" if path else key, found)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            collect(value, f"{path}[{i}]", found)


def build(doc, rel, dictionary, out_root, used):
    """Write one patch per file, addressing array elements by their anchor field."""
    written = 0
    for array_name, key_field in ANCHORS.items():
        elements = doc.get(array_name)
        if not isinstance(elements, list):
            continue
        entries = []
        for element in elements:
            if not isinstance(element, dict):
                continue
            anchor_value = resolve_key(element, key_field)
            if anchor_value is None:
                continue
            found: list[tuple[str, str]] = []
            for key, value in element.items():
                if key == key_field:
                    continue
                collect(value, key, found)
            paths = {path: dictionary[en] for path, en in found if en in dictionary}
            used.update(en for _, en in found if en in dictionary)
            if paths:
                entries.append({key_field: anchor_value, "_paths": paths})
                written += len(paths)
        if entries:
            out = out_root / rel
            out.parent.mkdir(parents=True, exist_ok=True)
            existing = {}
            if out.is_file():
                existing = json.loads(out.read_text(encoding="utf-8"))
            existing.setdefault("_key", {})[array_name] = key_field
            # Merge into the entries gen_patch.py already wrote: both generators
            # contribute different fields to the same array element.
            merged = {resolve_key(e, key_field): e for e in existing.get(array_name, []) if isinstance(e, dict)}
            for entry in entries:
                marker = entry.get(key_field)
                if marker in merged:
                    prior = merged[marker]
                    # gen_patch.py already wrote the display name from the official
                    # corpus; a dictionary name here would be injected later and win,
                    # silently replacing the corpus term. Keep the corpus name.
                    if prior.get("name") and prior["name"].get("zh-CN"):
                        entry.get("_paths", {}).pop("name", None)
                        if not entry.get("_paths"):
                            entry.pop("_paths", None)
                    if entry.get("_paths"):
                        prior.setdefault("_paths", {}).update(entry["_paths"])
                else:
                    merged[marker] = entry
            existing[array_name] = list(merged.values())
            out.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    # Texts outside those arrays (dictionaries such as Tooltip.texts) mirror their shape.
    # Arrays that no anchor declares are skipped on purpose: their texts can only be
    # addressed by index, and an index patch silently shifts when upstream inserts an
    # entry — Buffs.json and Skills.json have their own generators.
    found: list[tuple[str, str]] = []
    for key, value in doc.items():
        if key in ANCHORS or key == "formatVersion" or isinstance(value, list):
            continue
        collect(value, key, found)
    paths = {path: dictionary[en] for path, en in found if en in dictionary}
    used.update(en for _, en in found if en in dictionary)
    if paths:
        out = out_root / rel
        out.parent.mkdir(parents=True, exist_ok=True)
        existing = json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}
        for path, zh in paths.items():
            cursor = existing
            parts = path.split(".")
            for part in parts[:-1]:
                cursor = cursor.setdefault(part, {})
            cursor.setdefault(parts[-1], {"zh-CN": zh})
            if isinstance(cursor[parts[-1]], dict):
                cursor[parts[-1]]["zh-CN"] = zh
        out.write_text(json.dumps(existing, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        written += len(paths)
    return written


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dict", default="zh-cn/source/data-zh.json")
    parser.add_argument("--data", default="src/bin/Data")
    parser.add_argument("--out", default="zh-cn/Data")
    args = parser.parse_args()

    dictionary = json.loads(Path(args.dict).read_text(encoding="utf-8"))
    base = Path(args.data)
    out_root = Path(args.out)

    total = 0
    used: set[str] = set()
    for path in sorted(base.rglob("*.json")):
        rel = path.relative_to(base)
        doc = json.loads(path.read_text(encoding="utf-8"))
        total += build(doc, rel, dictionary, out_root, used)

    unused = set(dictionary) - used

    print(f"patched {total} texts")
    if unused:
        print(f"dictionary entries not found in data: {len(unused)}")
        for key in list(sorted(unused))[:5]:
            print(f"  {key[:60]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
