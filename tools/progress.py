"""progress.py [--write]: how much of the code found by split.py is named, noted and in C.

Run split.py first. A function is named when the symbol map names its address, and noted when a
page under docs/ mentions the address or the name. No function is in C yet. --write puts the
table into the README.
"""

from __future__ import annotations

import re
import sys

from split import read_symbols

from images import ROOT

BEGIN, END = "<!-- progress -->", "<!-- /progress -->"
LINE = re.compile(r"^\s*/\* ([0-9A-F]{8}) ")


def functions(image: str) -> list[int]:
    found, waiting = [], False
    for line in (ROOT / "asm" / f"{image}.s").read_text().splitlines():
        if line.startswith("glabel "):
            waiting = True
        elif waiting and (address := LINE.match(line)):
            found.append(int(address[1], 16))
            waiting = False
    return found


def share(part: int, whole: int) -> str:
    return f"{100 * part / whole:.1f} %"


def table() -> str:
    notes = "\n".join(path.read_text() for path in sorted((ROOT / "docs").rglob("*.md")))
    upper = notes.upper()
    rows = ["| image | functions | in C | named | noted |", "|---|---:|---:|---:|---:|"]
    total = [0, 0, 0]
    for path in sorted((ROOT / "asm").glob("*.s")):
        symbols, starts = read_symbols(path.stem), functions(path.stem)
        named = sum(start in symbols for start in starts)
        noted = 0
        for start in starts:
            mentioned = re.search(rf"\$0*{start:X}\b", upper)
            name = symbols.get(start, ("", ""))[0]
            noted += bool(mentioned or (name and re.search(rf"\b{name}\b", notes)))
        count = len(starts)
        rows.append(
            f"| {path.stem} | {count} | 0 | {share(named, count)} | {share(noted, count)} |"
        )
        total = [a + b for a, b in zip(total, (count, named, noted), strict=True)]
    count, named, noted = total
    rows.append(f"| **all** | {count} | 0 | {share(named, count)} | {share(noted, count)} |")
    return "\n".join(rows)


def main() -> int:
    measured = table()
    print(measured)
    if "--write" in sys.argv[1:]:
        readme = ROOT / "README.md"
        text = readme.read_text()
        before, after = text.index(BEGIN) + len(BEGIN), text.index(END)
        readme.write_text(f"{text[:before]}\n{measured}\n{text[after:]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
