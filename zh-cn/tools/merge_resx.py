"""Merge upstream resx with the local Chinese drafts into an overlay file.

The overlay keeps only keys that exist in the upstream default-locale file, because
ResxGen warns about and skips keys the default locale does not have.

Priority: the existing zh-CN file wins over the legacy zh-CN1 draft, since its
wording is newer while zh-CN1 carries the bulk of the older official translation.
"""

from __future__ import annotations

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path

XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"


def load(path: Path) -> dict[str, str]:
    root = ET.parse(path).getroot()
    entries: dict[str, str] = {}
    for data in root.findall("data"):
        name = data.get("name")
        value = data.find("value")
        if name is not None:
            entries[name] = (value.text or "") if value is not None else ""
    return entries


def write_overlay(source: Path, entries: dict[str, str], order: list[str], out: Path) -> None:
    root = ET.Element("root")
    for header in ET.parse(source).getroot().findall("resheader"):
        root.append(header)

    seen: set[str] = set()
    for key in order:
        # The upstream default file carries a duplicated key; writing it twice would make
        # ResxGen fail on two entries that slug to the same identifier.
        if key not in entries or key in seen:
            continue
        seen.add(key)
        data = ET.SubElement(root, "data", {"name": key, XML_SPACE: "preserve"})
        ET.SubElement(data, "value").text = entries[key]

    ET.indent(root, space="  ")
    out.parent.mkdir(parents=True, exist_ok=True)
    body = ET.tostring(root, encoding="unicode")
    out.write_text('<?xml version="1.0" encoding="utf-8"?>\n' + body + "\n", encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--src", required=True, help="folder with <Group>.<locale>.resx files")
    parser.add_argument("--group", default="Game")
    parser.add_argument("--out", required=True, help="overlay output folder")
    parser.add_argument("--audit", required=True, help="folder for the orphan key report")
    parser.add_argument("--manual", help="json with hand-written translations, keyed by group")
    args = parser.parse_args()

    src = Path(args.src)
    out_dir = Path(args.out)
    audit_dir = Path(args.audit)

    en = load(src / f"{args.group}.en.resx")
    merged: dict[str, str] = {}
    legacy: dict[str, str] = {}

    for loc, bucket in (("zh-CN", merged), ("zh-CN1", legacy)):
        path = src / f"{args.group}.{loc}.resx"
        if path.exists():
            loaded = load(path)
            new = {k: v for k, v in loaded.items() if k not in bucket}
            bucket.update(new)
            print(f"{loc}: {len(loaded)} entries")

    # zh-CN wins; zh-CN1 fills the rest
    for key, text in legacy.items():
        merged.setdefault(key, text)

    # Hand-written texts win over both drafts.
    if args.manual:
        manual_all = json.loads(Path(args.manual).read_text(encoding="utf-8"))
        manual = manual_all.get(args.group, {})
        if manual:
            merged.update(manual)
            print(f"manual: {len(manual)} entries")

    order = [d.get("name") for d in ET.parse(src / f"{args.group}.en.resx").getroot().findall("data")]
    order = [k for k in order if k]

    kept = {k: v for k, v in merged.items() if k in en}
    orphan = {k: v for k, v in merged.items() if k not in en}

    write_overlay(src / f"{args.group}.en.resx", kept, order, out_dir / f"{args.group}.zh-CN.resx")

    missing = [k for k in en if k not in kept]
    print(f"\noverlay written: {len(kept)}/{len(en)}  ({len(kept) * 100 // len(en)}%)")
    print(f"still missing: {len(missing)}")
    print(f"orphan keys dropped: {len(orphan)}")

    audit_dir.mkdir(parents=True, exist_ok=True)
    report = audit_dir / f"{args.group}-orphan-keys.md"
    lines = [
        f"# {args.group}: keys the upstream default locale no longer has",
        "",
        f"{len(orphan)} keys exist in the local Chinese drafts but not in "
        f"`{args.group}.en.resx`. They are dropped from the overlay (ResxGen would skip them).",
        "Each one means the upstream renamed the key or removed the text; the Chinese value",
        "below is the old wording and needs to be re-mapped by hand.",
        "",
        "| old key | old Chinese value |",
        "|---|---|",
    ]
    for key in sorted(orphan):
        text = orphan[key].replace("|", "\\|").replace("\n", " ")[:90]
        lines.append(f"| `{key}` | {text} |")
    report.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"orphan report: {report}")

    if missing:
        sample = audit_dir / f"{args.group}-missing-keys.txt"
        sample.write_text("\n".join(missing) + "\n", encoding="utf-8")
        print(f"missing keys list: {sample}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
