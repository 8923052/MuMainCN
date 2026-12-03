#!/usr/bin/env python3
"""Insert an exe-relative config.ini override into the zh-CN build.

Only inserts at stable anchors (an #include line and a function signature);
upstream edits inside the function body cannot break the patch.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

MARKER = "zh-CN patch: config.ini beside Main.exe"

INCLUDE_ANCHOR = '#include "GameConfigConstants.h"\n'
INCLUDE_INSERT = '#include "Core/Utilities/PlatformInfo.h"  // zh-CN patch: exe-relative config.ini\n'

FUNC_ANCHOR = """std::filesystem::path ResolveConfigPath(const std::filesystem::path& userFolder, const char* overridePath)
{
"""
FUNC_INSERT = """    // zh-CN patch: config.ini beside Main.exe; AppData is only a fallback.
    if (const std::filesystem::path clientFolder = Core::Platform::GetExecutablePath().parent_path();
        !clientFolder.empty())
    {
        return clientFolder / CfgFiles::CfgFileName;
    }

"""


def insert_once(text: str, anchor: str, snippet: str, label: str) -> str:
    count = text.count(anchor)
    if count != 1:
        raise ValueError(f"{label}: expected one anchor, found {count}")
    return text.replace(anchor, anchor + snippet, 1)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-dir", required=True, type=pathlib.Path)
    args = parser.parse_args()

    target = args.source_dir / "src/source/Data/GameConfig/GameConfigValidation.cpp"
    if not target.is_file():
        print(f"error: {target} not found", file=sys.stderr)
        return 1

    raw = target.read_bytes().decode("utf-8")
    newline = "\r\n" if "\r\n" in raw else "\n"
    text = raw.replace("\r\n", "\n")

    if MARKER in text:
        print(f"config-portable: already patched: {target}")
        return 0

    try:
        text = insert_once(text, INCLUDE_ANCHOR, INCLUDE_INSERT, "include")
        text = insert_once(text, FUNC_ANCHOR, FUNC_INSERT, "ResolveConfigPath")
    except ValueError as exc:
        print(f"error: {exc}; upstream changed, refusing to patch", file=sys.stderr)
        return 1

    target.write_bytes(text.replace("\n", newline).encode("utf-8"))
    print(f"config-portable: patched {target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
