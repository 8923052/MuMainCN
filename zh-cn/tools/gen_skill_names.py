"""Generate the skill-name patch from the official S6 corpus.

Skills.json holds one display name per skill number, and the game shows that name
directly (`g_SkillDatabase.Build(..., locale)`), so a missing translation is visible
as English in the skill window. The corpus keeps the same numbering, so the names are
taken by id instead of through the shared dictionary — a skill called "Ice" must not
collide with an item of the same English name.

    python zh-cn/tools/gen_skill_names.py --corpus ../mu-zhcn-localization
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--corpus", required=True, help="mu-zhcn-localization 目录")
    parser.add_argument("--data", default="zh-cn/upstream/Data", help="上游 Data 目录（读英文名做核对）")
    parser.add_argument("--out", default="zh-cn/Data/Skills/Skills.json")
    args = parser.parse_args()

    corpus = Path(args.corpus) / "data" / "json" / "skills.json"
    if not corpus.is_file():
        print(f"no corpus file: {corpus}")
        return 1
    names = {entry["index"]: entry["name"] for entry in json.loads(corpus.read_text(encoding="utf-8"))["skills"]}

    upstream = Path(args.data) / "Skills" / "Skills.json"
    english = {}
    if upstream.is_file():
        for skill in json.loads(upstream.read_text(encoding="utf-8"))["skills"]:
            english[skill["number"]] = (skill.get("displayName") or {}).get("en", "")

    entries, skipped = [], []
    for number in sorted(english or names):
        name = names.get(number)
        if not name:
            skipped.append(number)
            continue
        entries.append({"number": number, "displayName": {"zh-CN": name}})

    patch = {"_key": {"skills": "number"}, "skills": entries}
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(patch, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"技能名补丁：{len(entries)} 条 → {out}")
    if skipped:
        print(f"语料缺名、保持英文：{len(skipped)} 条 {skipped[:10]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
