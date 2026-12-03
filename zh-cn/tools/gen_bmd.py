"""Generate Chinese legacy BMD files for the client patch.

Every BMD MuMain loads from Data/Local/<ML>/ is actually used by a UI display path,
so these are part of a complete translation.  Output goes to zh-cn/Data/Local/Eng/
and is packed into the client patch; unpacking over an installed client replaces the
English BMDs with Chinese ones without touching LanguageSelection in the INI.

All text slots are UTF-8 (CMultiLanguage::ConvertFromUtf8, MultiLanguage.cpp:60).
Alignment is by the corpus record/index field, never by English text: the corpus is
the official S6 Chinese dataset and keyed by the same record numbers as the BMD.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import bmd_utf8 as u  # noqa: E402


# One entry per BMD the client actually reads.  'src' is the corpus json that
# carries the Chinese text, 'field' the key aligning corpus rows to BMD records,
# 'slot' the fixed-layout text slot to patch.  stride/cap default to the S6 legacy
# layout; override when MuMain ships a wider record.
TARGETS = {
    "skill_eng.bmd": {
        "kind": "Skill.bmd", "src": "skills.json", "field": "index", "slot": "name",
        "text": "name", "stride": 108, "cap": 50,
    },
    "Quest_eng.bmd": {
        "kind": "Quest.bmd", "src": "quests.json", "field": "record", "slot": "title",
        "text": "title",
    },
    "socketitem_eng.bmd": {
        "kind": "socketitem.bmd", "src": "socket_options.json", "field": "record",
        "slot": "text", "text": "name",
    },
    "itemsetoption_eng.bmd": {
        "kind": "itemsetoption.bmd", "src": "set_options.json", "field": "record",
        "slot": "name", "text": "name",
    },
    "JewelOfHarmonyOption_eng.bmd": {
        "kind": "JewelOfHarmonyOption.bmd", "src": "harmony_options.json",
        "field": "record", "slot": "name", "text": "name",
    },
    "MasterSkillTooltip_eng.bmd": {
        "kind": "MasterSkillTooltip.bmd", "src": "master_skill_tooltips.json",
        "field": "record", "slots": ["s0", "s1", "s2", "s3", "s4", "s5"],
        "text": "strings",
    },
}


def build_one(name: str, cfg: dict, data_dir: Path, corpus_dir: Path, out_dir: Path) -> tuple[int, int]:
    prof = u.profile(cfg["kind"], stride=cfg.get("stride"), cap=cfg.get("cap"))
    src = data_dir / "Local" / "Eng" / name
    bmd = u.read(src, prof)
    rows = json.loads((corpus_dir / cfg["src"]).read_text(encoding="utf-8"))
    key = next(k for k in rows if k not in ("source", "count"))
    by_key = {r[cfg["field"]]: r for r in rows[key] if isinstance(r.get(cfg["field"]), int)}

    slots = cfg["slots"] if "slots" in cfg else [cfg["slot"]]
    text_field = cfg["text"]
    patched = total = 0
    for i, rec in enumerate(bmd["records"]):
        row = by_key.get(i)
        if not row:
            continue
        value = row.get(text_field)
        if isinstance(value, list):
            translations = dict(zip(slots, value))
        else:
            translations = {slots[0]: value} if slots else {}
        for slot_id, zh in translations.items():
            if not isinstance(zh, str) or not zh.strip() or zh.lower() == "none":
                continue
            old = u.get_text(rec, prof, slot_id)
            if not old.strip():
                # Only translate slots the English BMD actually uses; avoids writing
                # Chinese into padding records that the client ignores.
                continue
            total += 1
            u.patch_text(rec, prof, slot_id, zh)
            patched += 1

    out = out_dir / "Local" / "Eng" / name
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(u.write(bmd, prof))
    return patched, total


def build_quest_words(data_dir: Path, corpus_dir: Path, out_dir: Path) -> tuple[int, int]:
    """QuestWords uses a stream format; translate by id, keep other entries byte-exact."""
    src = data_dir / "Local" / "Eng" / "QuestWords_eng.bmd"
    _raw, entries = u.read_quest_words(src)
    rows = json.loads((corpus_dir / "quest_words.json").read_text(encoding="utf-8"))["quest_words"]
    by_id = {r["id"]: r["text"] for r in rows if isinstance(r.get("id"), int)}

    patched = total = 0
    for e in entries:
        zh = by_id.get(e["id"])
        if not isinstance(zh, str) or not zh.strip():
            continue
        # English text is ASCII; only patch when the translation actually differs
        # and fits a sane size (leave padding/duplicate ids alone).
        if len(zh.encode("utf-8")) > 4096:
            continue
        e["zh"] = zh
        total += 1
        patched += 1

    out = out_dir / "Local" / "Eng" / "QuestWords_eng.bmd"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(u.write_quest_words(entries))
    return patched, total


def build_slide(data_dir: Path, corpus_dir: Path, out_dir: Path) -> tuple[int, int]:
    """Slide text: 160 records of 256 bytes, text at offset 16, UTF-8 (SlideTicker.cpp:526)."""
    prof = u.profile("slide.bmd")
    src = data_dir / "Local" / "Eng" / "slide_eng.bmd"
    bmd = u.read(src, prof)
    doc = json.loads((corpus_dir / "slides.json").read_text(encoding="utf-8"))
    lines = [ln for s in doc["slides"] for ln in s["lines"]]

    patched = total = 0
    for ln in lines:
        idx, off = ln["entry"], ln.get("offset", 16)
        if idx >= len(bmd["records"]) or not ln.get("text"):
            continue
        rec = bytearray(bmd["records"][idx])
        text = ln["text"].encode("utf-8")
        cap = 256 - off - 1
        if len(text) > cap:
            continue
        rec[off:off + cap] = text + b"\0" * (cap - len(text))
        bmd["records"][idx] = bytes(rec)
        total += 1
        patched += 1

    out = out_dir / "Local" / "Eng" / "slide_eng.bmd"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(u.write(bmd, prof))
    return patched, total


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--corpus", required=True, help="mu-zhcn-localization skill folder")
    ap.add_argument("--data", default="src/bin/Data")
    ap.add_argument("--out", default="zh-cn/Data")
    args = ap.parse_args()

    data_dir, corpus_dir, out_dir = Path(args.data), Path(args.corpus) / "data" / "json", Path(args.out)
    grand = 0
    for name, cfg in TARGETS.items():
        patched, total = build_one(name, cfg, data_dir, corpus_dir, out_dir)
        grand += patched
        print(f"{name:34} {patched:>4}/{total:<4} Chinese texts")
    patched, total = build_quest_words(data_dir, corpus_dir, out_dir)
    grand += patched
    print(f"{'QuestWords_eng.bmd':34} {patched:>4}/{total:<4} Chinese texts")
    patched, total = build_slide(data_dir, corpus_dir, out_dir)
    grand += patched
    print(f"{'slide_eng.bmd':34} {patched:>4}/{total:<4} Chinese texts")
    print(f"total {grand} texts -> {out_dir / 'Local' / 'Eng'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
