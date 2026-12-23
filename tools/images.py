"""The game's executable images, unpacked from the player's own disks as the game does it."""

from __future__ import annotations

import hashlib
import struct
import tomllib
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "config/images.toml"

LENGTH_BASE = (6, 10, 10, 18)
LENGTH_BITS = (1, 1, 1, 1, 2, 3, 3, 4, 4, 5, 7, 14)


class Refused(Exception):
    """The files are not the disks this repository describes."""


@dataclass
class Image:
    name: str
    base: int
    data: bytes
    entries: tuple[int, ...]
    a5: int | None

    @property
    def end(self) -> int:
        return self.base + len(self.data)


class _Bits:
    """The bit stream, read backwards a byte at a time; a set low bit marks the buffer's end."""

    def __init__(self, memory: bytearray, position: int, buffer: int) -> None:
        self.memory, self.position, self.buffer = memory, position, buffer

    def byte(self) -> int:
        self.position -= 1
        return self.memory[self.position]

    def bit(self) -> int:
        out = self.buffer >> 7
        self.buffer = (self.buffer << 1) & 0xFF
        if self.buffer == 0:
            loaded = self.byte()
            self.buffer = ((loaded << 1) | out) & 0xFF
            out = loaded >> 7
        return out

    def bits(self, count: int) -> int:
        value = 0
        for _ in range(count):
            value = value << 1 | self.bit()
        return value


def decrunch(packed: bytes) -> bytes:
    """`Decrunch` ($765E4): an LZ stream in an Amiga Imploder container, unpacked from its end."""
    if packed[:4] not in (b"ATN!", b"IMP!"):
        raise Refused(f"not a crunched block: it starts with {packed[:4].hex()}")
    size, tail = struct.unpack(">II", packed[4:12])
    memory = bytearray(packed) + bytearray(max(0, size - len(packed)))
    first = memory[tail : tail + 12]
    memory[0:12] = first[8:12] + first[4:8] + first[0:4]
    literals, start = struct.unpack(">IH", memory[tail + 12 : tail + 18])
    table = bytes(memory[tail + 18 : tail + 46])
    offset_base = struct.unpack(">8H", table[:16])
    stream = _Bits(memory, tail if start & 0x8000 else tail - 1, start & 0xFF)
    out = size
    while True:
        for _ in range(literals):
            out -= 1
            memory[out] = stream.byte()
        if out <= 0:
            return bytes(memory[:size])
        kind = next((n for n in range(4) if stream.bit() == 0), 4)
        if kind < 4:
            length = kind + 2
        elif stream.bit() == 1:
            length = stream.byte()
        else:
            length = stream.bits(3) + 6
        kind = min(kind, 3)
        base, row = 0, kind
        if stream.bit():
            wide = stream.bit()
            base, row = (LENGTH_BASE[kind], kind + 8) if wide else (2, kind + 4)
        literals = stream.bits(LENGTH_BITS[row]) + base
        base, row = 0, kind
        if stream.bit():
            wide = stream.bit()
            base, row = offset_base[kind + 4 * wide], kind + (8 if wide else 4)
        source = out + base + stream.bits(table[16 + row]) + 1
        for _ in range(length):
            out -= 1
            source -= 1
            memory[out] = memory[source]


def relocate(code: bytes, table: bytes, bases: tuple[int, int]) -> bytes:
    """The gameplay loader's two passes ($204-$23C): each adds a running base to listed longs."""
    out, at = bytearray(code), 0
    for base in bases:
        for _ in range(2):
            count, adjust = struct.unpack_from(">II", table, at)
            at += 8
            base += adjust
            for offset in struct.unpack_from(f">{count + 1}I", table, at):
                value = struct.unpack_from(">I", out, offset)[0]
                struct.pack_into(">I", out, offset, (value + base) & 0xFFFFFFFF)
            at += 4 * (count + 1)
    return bytes(out)


def _disks(folder: Path, config: dict) -> dict[int, bytes]:
    disks = {}
    for disk in config["disk"]:
        path = folder / disk["name"]
        if not path.is_file():
            raise Refused(f"{path} is missing")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != disk["sha256"]:
            raise Refused(f"{path} is not the {disk['name']} this repository describes")
        disks[disk["number"]] = data
    return disks


def load(folder: Path, *, check: bool = True) -> dict[str, Image]:
    """Every image, from Disk.1 to Disk.3 in `folder`; each must match its pinned SHA-256."""
    config = tomllib.loads(CONFIG.read_text())
    disks = _disks(folder, config)
    images: dict[str, Image] = {}
    for entry in config["image"]:
        if "copy" in entry:
            origin = images[entry["copy"]]
            start = entry["from"] - origin.base
            data = origin.data[start : start + entry["length"]]
        else:
            data = disks[entry["disk"]][entry["offset"] : entry["offset"] + entry["length"]]
        if entry.get("crunched"):
            data = decrunch(data)
        if "relocation" in entry:
            bases = (entry["base"], images[entry["second_base"]].base)
            data = relocate(data, images[entry["relocation"]].data, bases)
        digest = hashlib.sha256(data).hexdigest()
        if check and digest != entry["sha256"]:
            raise Refused(f"{entry['name']} came out as {digest}, not {entry['sha256']}")
        for section in entry.get("sections", ()):
            if (section["start"], section["size"]) != (entry["base"], len(data)):
                raise Refused(f"{entry['name']}: its section does not cover the unpacked image")
        entries = tuple(entry.get("entries", ()))
        images[entry["name"]] = Image(entry["name"], entry["base"], data, entries, entry.get("a5"))
    return images
