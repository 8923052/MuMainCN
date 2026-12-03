"""Generate data-layer Chinese patches from the translation corpus.

Matches by stable numbers, never by English text: the corpus keeps the original
client's group/index for items and the NPC number for monsters, while MuMain names
its entries in English. An English name would break on every upstream rename (and
`Warps.json` already spells Elbeland as "Elveland").

Writes only patches that match something, and reports what it could not match so the
rest can be translated by hand.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def load_corpus(corpus: Path):
    items = json.loads((corpus / "items.json").read_text(encoding="utf-8"))["items"]
    npcs = json.loads((corpus / "npcs.json").read_text(encoding="utf-8"))["npcs"]
    maps = json.loads((corpus / "maps.json").read_text(encoding="utf-8"))["maps"]

    item_zh = {}
    for it in items:
        zh = (it.get("name") or "").strip()
        if zh:
            item_zh[(it["group"], it["index"])] = zh

    npc_zh = {}
    for npc in npcs:
        zh = (npc.get("name") or "").strip()
        if zh:
            npc_zh.setdefault(npc["id"], zh)

    map_zh = {m["id"]: (m.get("zh") or "").strip() for m in maps}
    return item_zh, npc_zh, map_zh


def dump(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def gen_items(data_dir: Path, out_dir: Path, item_zh: dict) -> tuple[int, int]:
    matched = total = 0
    for path in sorted((data_dir / "Items").glob("Group*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        group = doc.get("group")
        if group is None:
            continue
        entries = []
        for item in doc.get("items", []):
            total += 1
            number = item.get("number")
            zh = item_zh.get((group, number))
            if zh:
                matched += 1
                entries.append({"number": number, "name": {"zh-CN": zh}})
        if entries:
            dump(out_dir / "Items" / path.name, {"_key": {"items": "number"}, "items": entries})
    return matched, total


def gen_monsters(data_dir: Path, out_dir: Path, npc_zh: dict) -> tuple[int, int, list]:
    path = data_dir / "Monsters" / "Monsters.json"
    doc = json.loads(path.read_text(encoding="utf-8"))
    entries, ambiguous = [], []
    total = matched = 0

    for monster in doc.get("monsters", []):
        total += 1
        numbers = monster.get("numbers") or []
        if not numbers:
            # No stable anchor: skipped, and counted below.
            continue
        anchor = numbers[0].get("number")
        if anchor is None:
            continue
        names = set()
        for number in numbers:
            zh = npc_zh.get(number.get("number"))
            if zh:
                names.add(zh)
        if len(names) == 1:
            matched += 1
            entries.append({"numbers[0].number": anchor, "name": {"zh-CN": names.pop()}})
        elif len(names) > 1:
            # Several numbers point at different NPC entries: a guess would be wrong.
            ambiguous.append((anchor, sorted(names)))

    if entries:
        dump(out_dir / "Monsters" / "Monsters.json", {"_key": {"monsters": "numbers[0].number"}, "monsters": entries})
    return matched, total, ambiguous


def gen_warps(data_dir: Path, out_dir: Path, map_zh: dict) -> tuple[int, int]:
    doc = json.loads((data_dir / "Maps" / "Warps.json").read_text(encoding="utf-8"))
    entries = []
    warps = doc.get("warps", [])
    for warp in warps:
        zh = map_zh.get(warp.get("index"))
        if zh:
            entries.append({"index": warp["index"], "name": {"zh-CN": zh}})
    if entries:
        dump(out_dir / "Maps" / "Warps.json", {"_key": {"warps": "index"}, "warps": entries})
    return len(entries), len(warps)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", required=True, help="mu-zhcn-localization skill folder")
    parser.add_argument("--data", default="src/bin/Data")
    parser.add_argument("--out", default="zh-cn/Data")
    args = parser.parse_args()

    corpus = Path(args.corpus) / "data" / "json"
    data_dir = Path(args.data)
    out_dir = Path(args.out)
    item_zh, npc_zh, map_zh = load_corpus(corpus)

    im, it = gen_items(data_dir, out_dir, item_zh)
    print(f"items    : {im}/{it} matched")

    mm, mt, ambiguous = gen_monsters(data_dir, out_dir, npc_zh)
    print(f"monsters : {mm}/{mt} matched, {len(ambiguous)} ambiguous")
    for model, names in ambiguous[:5]:
        print(f"    {model}: {names}")
    if len(ambiguous) > 5:
        print(f"    ... and {len(ambiguous) - 5} more")

    wm, wt = gen_warps(data_dir, out_dir, map_zh)
    print(f"warps    : {wm}/{wt} matched")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
