"""Pure S7 address parsing and contiguous read planning.

This module does not connect to a PLC or perform writes.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Literal

Area = Literal["DB", "I", "Q", "M"]
_DB = re.compile(r"DB(\d+)\.DB([XBWD])(\d+)(?:\.(\d+))?", re.IGNORECASE)
_AREA = re.compile(r"([IQM])([XBWD]?)(\d+)(?:\.(\d+))?", re.IGNORECASE)
_WIDTH = {"X": 1, "B": 1, "W": 2, "D": 4}


@dataclass(frozen=True)
class S7Address:
    area: Area
    db: int
    offset: int
    width: int
    bit: int | None = None


def parse_s7_address(text: str) -> S7Address:
    """Parse DB10.DBD4, DB10.DBX0.2, MW20, I0.1 and Q0.0.

    Offsets are zero-based bytes. An unprefixed I/Q/M offset with a bit
    denotes a bit address. Explicit X addresses require a bit.
    German E/A mnemonics and peripheral PI/PQ addresses are not supported.
    """
    value = text.strip().upper()
    db_match = _DB.fullmatch(value)
    if db_match:
        db, kind, offset, bit = db_match.groups()
        area: Area = "DB"
        db_number = int(db)
        if not 1 <= db_number <= 65535:
            raise ValueError(f"invalid data block number in {text!r}")
    else:
        match = _AREA.fullmatch(value)
        if not match:
            raise ValueError(f"invalid S7 address {text!r}")
        area_text, kind, offset, bit = match.groups()
        if area_text == "I":
            area = "I"
        elif area_text == "Q":
            area = "Q"
        else:
            area = "M"
        db_number = 0
        if not kind:
            kind = "X" if bit is not None else "B"
    if (kind == "X") != (bit is not None):
        raise ValueError(f"bit offset required only for X addresses in {text!r}")
    bit_number = int(bit) if bit is not None else None
    if bit_number is not None and not 0 <= bit_number <= 7:
        raise ValueError(f"invalid bit offset in {text!r}")
    byte_offset = int(offset)
    if byte_offset + _WIDTH[kind] > 65536:
        raise ValueError(f"address exceeds S7 byte range in {text!r}")
    return S7Address(area, db_number, byte_offset, _WIDTH[kind], bit_number)


@dataclass
class S7ReadBlock:
    area: Area
    db: int
    start: int
    size: int
    tags: list[tuple[str, S7Address]] = field(default_factory=list)


def plan_s7_reads(tags: Iterable[tuple[str, S7Address]], max_bytes: int = 222) -> list[S7ReadBlock]:
    """Merge overlapping or adjacent ranges within the same area and DB.

    The caller must choose a limit compatible with the negotiated PDU.
    The default 222 illustrates a 240-byte S7 PDU minus 18 bytes for a
    single-item read response header, parameters and item header. It is not
    a negotiated limit; callers must account for their actual response layout.
    No gap bytes are read and no individual tag is split.
    """
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    items = list(tags)
    if len({name for name, _ in items}) != len(items):
        raise ValueError("duplicate tag name")
    if any(addr.width > max_bytes for _, addr in items):
        raise ValueError("tag exceeds max_bytes")
    items.sort(key=lambda item: (item[1].area, item[1].db, item[1].offset, item[0]))
    blocks: list[S7ReadBlock] = []
    for name, addr in items:
        end = addr.offset + addr.width
        if blocks:
            block = blocks[-1]
            merged_end = max(block.start + block.size, end)
            if (
                (block.area, block.db) == (addr.area, addr.db)
                and addr.offset <= block.start + block.size
                and merged_end - block.start <= max_bytes
            ):
                block.size = merged_end - block.start
                block.tags.append((name, addr))
                continue
        blocks.append(S7ReadBlock(addr.area, addr.db, addr.offset, addr.width, [(name, addr)]))
    return blocks
