"""UTF-8 text slots for MuMain legacy BMD files.

MuMain decodes every BMD text slot with CP_UTF8 (CMultiLanguage::ConvertFromUtf8,
MultiLanguage.cpp:60), while the localization skill's bmdlib uses GBK. Encryption,
checksum and XOR are format-level and shared, so we reuse bmdlib.read_bmd/write_bmd
and only replace the slot encode/decode with UTF-8.

MuMain's Eng Skill*.bmd is the new 108-byte-stride / 50-byte-name layout; the old
S6 files are 88/32. Layouts are passed in explicitly per file.
"""

from __future__ import annotations

import shutil
import struct
import sys
from pathlib import Path

# bmdlib lives in the localization skill, not in this repo. Locate it via an
# explicit path so the generator does not depend on a network checkout.
_SKILL_SCRIPTS = Path(
    r"D:/MU/MUSource/00OpenSource/mu-zhcn-localization奇迹MU S6汉化技能"
    r"/mu-zhcn-localization/scripts"
)
if str(_SKILL_SCRIPTS) not in sys.path:
    sys.path.insert(0, str(_SKILL_SCRIPTS))
import bmdlib  # noqa: E402


def profile(kind: str, *, stride: int | None = None, cap: int | None = None,
            slots: list[dict] | None = None) -> dict:
    p = dict(bmdlib.PROFILES[kind])
    if stride is not None:
        p["stride"] = stride
    if slots is not None:
        p["slots"] = slots
    elif cap is not None:
        p["slots"] = [{"id": s["id"], "offset": s["offset"], "cap": cap} for s in p["slots"]]
    return p


def read(path: str | Path, prof: dict) -> dict:
    return bmdlib.read_bmd(path, prof)


def write(data: dict, prof: dict) -> bytes:
    return bmdlib.write_bmd(data, prof)


def get_text(record: bytes, prof: dict, slot_id: str) -> str:
    slot = bmdlib.slot_map(prof)[slot_id]
    off = bmdlib._record_offset(prof, slot, slot_id)
    raw = record[off:off + slot["cap"]].split(b"\0")[0]
    return raw.decode("utf-8", errors="replace")


def patch_text(record: bytearray, prof: dict, slot_id: str, text: str) -> None:
    """Write UTF-8 text into a fixed-layout slot, truncating at a UTF-8 boundary."""
    slot = bmdlib.slot_map(prof)[slot_id]
    off = bmdlib._record_offset(prof, slot, slot_id)
    cap = slot["cap"]
    encoded = text.encode("utf-8")
    if len(encoded) > cap:
        encoded = encoded[:cap]
        while encoded and encoded[-1] & 0xC0 == 0x80:  # drop trailing continuation bytes
            encoded = encoded[:-1]
    record[off:off + cap] = encoded + b"\0" * (cap - len(encoded))


# ------------------------------------------------------------ QuestWords.bmd
# QuestWords is a stream of (dword id, word len-with-NUL, text), each XORed with
# the 3-byte key at phase 0. English entries are kept byte-for-byte: only entries
# with a Chinese translation are re-encoded (as UTF-8, matching ConvertFromUtf8).

def read_quest_words(path: str | Path) -> tuple[bytes, list[dict]]:
    raw = Path(path).read_bytes()
    entries = bmdlib.read_quest_words(raw)["entries"]  # gives ids + GBK-decoded text
    # Re-walk raw to keep each entry's original encoded text bytes.
    pos = 0
    originals: list[bytes] = []
    while pos < len(raw):
        _ident, length = struct.unpack("<IH", bmdlib.xor3(raw[pos:pos + 6]))
        originals.append(bmdlib.xor3(raw[pos + 6:pos + 6 + length]))
        pos += 6 + length
    for e, orig in zip(entries, originals):
        e["raw"] = orig
    return raw, entries


def write_quest_words(entries: list[dict]) -> bytes:
    out = bytearray()
    for e in entries:
        text = e.get("zh")
        if text is not None:
            body = text.encode("utf-8") + b"\0"
        else:
            body = e["raw"]  # keep the original English bytes untouched
        out += bmdlib.xor3(struct.pack("<IH", int(e["id"]), len(body)))
        out += bmdlib.xor3(body)
    return bytes(out)
