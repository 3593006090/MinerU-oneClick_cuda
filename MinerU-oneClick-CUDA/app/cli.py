"""Load the wheel's real console entry point, preserving each Windows argument."""
from __future__ import annotations

import importlib.metadata as metadata
import sys

from pkg_info import COMMANDS


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] == "--list":
        print("\n".join(COMMANDS))
        return 0
    name, *args = sys.argv[1:]
    if name not in COMMANDS:
        print(f"未知 MinerU 命令 {name}", file=sys.stderr)
        return 2
    entry = next(ep for ep in metadata.distribution("mineru").entry_points
                 if ep.group == "console_scripts" and ep.name == name)
    sys.argv[:] = [name, *args]
    result = entry.load()()
    return result if isinstance(result, int) else 0


if __name__ == "__main__":
    raise SystemExit(main())
