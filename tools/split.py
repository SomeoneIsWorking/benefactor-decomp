"""split.py <folder with Disk.1 to Disk.3>: unpack, check and disassemble the game's images.

Writes `images/<image>.bin` and `asm/<image>.s`. Code is found by following it from the image's
entries and from every function the symbol map names; what nothing reaches is not listed, because
data and code that only a table points at look the same.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import capstone
from capstone import m68k

import images as game

ROOT = game.ROOT
SYMBOL = re.compile(
    r"^(?P<name>[A-Za-z_]\w*)\s*=\s*0x(?P<address>[0-9A-Fa-f]+)\s*;"
    r"(?:\s*//(?=.*\btype:(?P<type>\w+))?.*)?$"
)
BIT_TESTS = {"bchg", "bclr", "bset", "btst"}
ENDS = {"rts", "rte", "rtr", "jmp", "bra", "illegal", "stop", "reset"}


def read_symbols(image: str) -> dict[int, tuple[str, str]]:
    """The image's symbol map: address to name and type (`func`, `label` or `data`)."""
    path = ROOT / "config/symbols" / f"{image}.txt"
    symbols: dict[int, tuple[str, str]] = {}
    names: set[str] = set()
    if not path.is_file():
        return symbols
    for number, line in enumerate(path.read_text().splitlines(), 1):
        text = line.strip()
        if not text or text.startswith("//"):
            continue
        found = SYMBOL.match(text)
        if not found:
            raise SystemExit(f"{path.name}:{number}: cannot read {text!r}")
        name, address = found["name"], int(found["address"], 16)
        if address in symbols or name in names:
            raise SystemExit(f"{path.name}:{number}: {name} or its address is there twice")
        names.add(name)
        symbols[address] = (name, found["type"] or "data")
    return symbols


class Code:
    """What following the code of one image found."""

    def __init__(self, image: game.Image, starts: list[int]) -> None:
        self.image = image
        # The game is 68000 code, but turns off the cache of a 68020 with movec.
        self.decoder = capstone.Cs(capstone.CS_ARCH_M68K, capstone.CS_MODE_M68K_020)
        self.decoder.detail = True
        self.lines: dict[int, capstone.CsInsn] = {}
        self.functions: dict[int, list[int]] = {}
        self.broken: list[int] = []
        waiting = list(starts)
        while waiting:
            start = waiting.pop()
            if start not in self.functions and self.inside(start):
                self.functions[start], calls = self.follow(start)
                waiting += calls

    def inside(self, address: int) -> bool:
        return self.image.base <= address < self.image.end and address % 2 == 0

    def target(self, line: capstone.CsInsn) -> int | None:
        """Where a branch, jump or call goes, when the instruction itself says so."""
        operand = line.operands[-1]
        if operand.type == m68k.M68K_OP_BR_DISP:
            return line.address + 2 + operand.br_disp.disp
        if operand.address_mode == m68k.M68K_AM_PCI_DISP:
            return line.address + 2 + operand.mem.disp
        if operand.address_mode in (
            m68k.M68K_AM_ABSOLUTE_DATA_LONG,
            m68k.M68K_AM_ABSOLUTE_DATA_SHORT,
        ):
            return operand.imm & 0xFFFFFF
        of_a5 = operand.mem.base_reg == m68k.M68K_REG_A5
        if operand.address_mode == m68k.M68K_AM_REGI_ADDR_DISP and of_a5 and self.image.a5:
            return self.image.a5 + operand.mem.disp
        return None

    def follow(self, start: int) -> tuple[list[int], list[int]]:
        body: set[int] = set()
        calls: list[int] = []
        waiting = [start]
        while waiting:
            address = waiting.pop()
            while self.inside(address) and address not in body:
                line = self.lines.get(address)
                if line is None:
                    at = address - self.image.base
                    line = next(self.decoder.disasm(self.image.data[at : at + 10], address), None)
                    if line is None or line.mnemonic.startswith("dc"):
                        self.broken.append(address)
                        break
                    self.lines[address] = line
                body.add(address)
                kind = line.mnemonic.split(".")[0]
                if kind in ("jsr", "bsr"):
                    if (called := self.target(line)) is not None:
                        calls.append(called)
                elif kind == "jmp":
                    # A jump may be a tail call; its target is a function of its own.
                    if (called := self.target(line)) is not None:
                        calls.append(called)
                elif kind.startswith(("b", "db")) and kind not in BIT_TESTS:
                    if (branch := self.target(line)) is not None:
                        waiting.append(branch)
                if kind in ENDS:
                    break
                address += line.size
        return sorted(body), calls


def explore(image: game.Image, symbols: dict[int, tuple[str, str]]) -> Code:
    functions = [address for address, (_, kind) in symbols.items() if kind == "func"]
    return Code(image, [*image.entries, *functions])


def listing(code: Code, symbols: dict[int, tuple[str, str]]) -> str:
    out = [f"; {code.image.name}: ${code.image.base:06X}-${code.image.end:06X}"]
    expected = None
    for address in sorted(code.lines):
        line = code.lines[address]
        if address != expected:
            out.append("")
        if address in code.functions:
            out.append(f"glabel {symbols.get(address, (f'func_{address:08X}', ''))[0]}")
        elif address in symbols:
            out.append(f"{symbols[address][0]}:")
        goes = code.target(line) if line.mnemonic.startswith(("b", "db", "j")) else None
        named = f"  ; {symbols[goes][0]}" if goes in symbols else ""
        text = f"{line.mnemonic} {line.op_str}".strip()
        out.append(f"    /* {address:08X} {line.bytes.hex().upper():<20} */ {text}{named}")
        expected = address + line.size
    return "\n".join(out) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("disks", type=Path)
    options = parser.parse_args()
    try:
        images = game.load(options.disks)
    except game.Refused as refused:
        print(f"split: {refused}", file=sys.stderr)
        return 1
    for folder in ("images", "asm"):
        (ROOT / folder).mkdir(exist_ok=True)
    for name, image in images.items():
        (ROOT / "images" / f"{name}.bin").write_bytes(image.data)
        symbols = read_symbols(name)
        for address, (symbol, _) in symbols.items():
            if not image.base <= address < image.end:
                print(f"split: {name}: {symbol} is outside the image", file=sys.stderr)
                return 1
        code = explore(image, symbols)
        if code.functions:
            (ROOT / "asm" / f"{name}.s").write_text(listing(code, symbols))
        size = sum(line.size for line in code.lines.values())
        print(
            f"{name}: ${image.base:06X}-${image.end:06X}, matches its SHA-256; "
            f"{len(code.functions)} functions, {size} bytes of code"
            + (f"; not code after all: {[hex(a) for a in code.broken]}" if code.broken else "")
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
