"""Reference tables: the map that makes a pile of groups navigable.

Every index has one reference table, itself stored as a group inside
the special index 255, keyed by the index it describes. The table
lists each group in the index along with the files inside it, plus
integrity material (a CRC per group and, when flagged, a 64 byte
Whirlpool digest) so a downloader can check a group without trusting
the transfer.

The layout is column oriented rather than row oriented: all the
group ids come first, then all the name hashes, then all the CRCs,
and so on. Ids are delta encoded as unsigned shorts; each value says
how far the id advances from the previous one, so the dense id runs
that real caches use cost almost nothing. File ids inside a group
are delta encoded the same way.

Two protocol revisions exist. Protocol 6 is the plain layout.
Protocol 7 inserts a four byte revision number for the whole table
near the start. A flags byte controls optional columns: bit 0 means
name hashes are present for groups and files, bit 1 means Whirlpool
digests are present for groups, and bit 2 means a sizes column is
present: two four byte values per group, the stored (compressed)
and decompressed sizes of that group's container. The sizes column
was confirmed empirically during this project: several real tables
only line up to the byte when it is included, and the value pairs
look like what they are named, a small stored size beside a larger
decompressed one.
"""

from __future__ import annotations

import zlib
from dataclasses import dataclass, field
from typing import Optional

FLAG_NAMED = 0x01
FLAG_WHIRLPOOL = 0x02
FLAG_SIZES = 0x04
WHIRLPOOL_SIZE = 64


@dataclass
class GroupInfo:
    group_id: int
    file_ids: list[int]
    name_hash: Optional[int] = None
    crc: int = 0
    whirlpool: Optional[bytes] = None
    sizes: Optional[tuple[int, int]] = None
    version: int = 0
    file_name_hashes: Optional[list[int]] = None


@dataclass
class ReferenceTable:
    protocol: int = 7
    revision: int = 0
    named: bool = False
    whirlpool: bool = False
    sizes: bool = False
    groups: list[GroupInfo] = field(default_factory=list)

    def group(self, group_id: int) -> Optional[GroupInfo]:
        for entry in self.groups:
            if entry.group_id == group_id:
                return entry
        return None


class _Reader:
    def __init__(self, data: bytes):
        self.data = data
        self.pos = 0

    def u8(self) -> int:
        value = self.data[self.pos]
        self.pos += 1
        return value

    def u16(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 2], "big")
        self.pos += 2
        return value

    def i32(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 4], "big",
                               signed=True)
        self.pos += 4
        return value

    def u32(self) -> int:
        value = int.from_bytes(self.data[self.pos:self.pos + 4], "big")
        self.pos += 4
        return value

    def take(self, count: int) -> bytes:
        value = self.data[self.pos:self.pos + count]
        self.pos += count
        return value


def parse_reference_table(data: bytes) -> ReferenceTable:
    reader = _Reader(data)
    protocol = reader.u8()
    if protocol not in (6, 7):
        raise ValueError(f"unsupported reference table protocol {protocol}")
    revision = reader.u32() if protocol == 7 else 0
    flags = reader.u8()
    named = bool(flags & FLAG_NAMED)
    has_whirlpool = bool(flags & FLAG_WHIRLPOOL)
    has_sizes = bool(flags & FLAG_SIZES)
    count = reader.u16()
    group_ids = []
    running = 0
    for _ in range(count):
        running += reader.u16()
        group_ids.append(running)
    groups = [GroupInfo(group_id=gid, file_ids=[]) for gid in group_ids]
    if named:
        for entry in groups:
            entry.name_hash = reader.i32()
    for entry in groups:
        entry.crc = reader.u32()
    if has_whirlpool:
        for entry in groups:
            entry.whirlpool = reader.take(WHIRLPOOL_SIZE)
    if has_sizes:
        for entry in groups:
            entry.sizes = (reader.u32(), reader.u32())
    for entry in groups:
        entry.version = reader.u32()
    file_counts = [reader.u16() for _ in groups]
    for entry, file_count in zip(groups, file_counts):
        ids = []
        running = 0
        for _ in range(file_count):
            running += reader.u16()
            ids.append(running)
        entry.file_ids = ids
    if named:
        for entry in groups:
            entry.file_name_hashes = [reader.i32() for _ in entry.file_ids]
    return ReferenceTable(protocol=protocol, revision=revision,
                          named=named, whirlpool=has_whirlpool,
                          sizes=has_sizes, groups=groups)


def build_reference_table(table: ReferenceTable) -> bytes:
    out = bytearray()
    out.append(table.protocol)
    if table.protocol == 7:
        out += table.revision.to_bytes(4, "big")
    elif table.protocol != 6:
        raise ValueError(f"unsupported protocol {table.protocol}")
    flags = (FLAG_NAMED if table.named else 0) \
        | (FLAG_WHIRLPOOL if table.whirlpool else 0) \
        | (FLAG_SIZES if table.sizes else 0)
    out.append(flags)
    groups = sorted(table.groups, key=lambda g: g.group_id)
    out += len(groups).to_bytes(2, "big")
    running = 0
    for entry in groups:
        out += (entry.group_id - running).to_bytes(2, "big")
        running = entry.group_id
    if table.named:
        for entry in groups:
            out += (entry.name_hash or 0).to_bytes(4, "big", signed=True)
    for entry in groups:
        out += (entry.crc & 0xFFFFFFFF).to_bytes(4, "big")
    if table.whirlpool:
        for entry in groups:
            digest = entry.whirlpool or bytes(WHIRLPOOL_SIZE)
            if len(digest) != WHIRLPOOL_SIZE:
                raise ValueError("whirlpool digest must be 64 bytes")
            out += digest
    if table.sizes:
        for entry in groups:
            compressed, decompressed = entry.sizes or (0, 0)
            out += (compressed & 0xFFFFFFFF).to_bytes(4, "big")
            out += (decompressed & 0xFFFFFFFF).to_bytes(4, "big")
    for entry in groups:
        out += (entry.version & 0xFFFFFFFF).to_bytes(4, "big")
    for entry in groups:
        out += len(entry.file_ids).to_bytes(2, "big")
    for entry in groups:
        running = 0
        for file_id in entry.file_ids:
            out += (file_id - running).to_bytes(2, "big")
            running = file_id
    if table.named:
        for entry in groups:
            hashes = entry.file_name_hashes \
                or [0] * len(entry.file_ids)
            if len(hashes) != len(entry.file_ids):
                raise ValueError("file name hash count mismatch")
            for value in hashes:
                out += value.to_bytes(4, "big", signed=True)
    return bytes(out)


def crc32_of(data: bytes) -> int:
    """The CRC flavour the tables carry: plain CRC-32 of the stored
    container bytes, as an unsigned 32 bit value."""
    return zlib.crc32(data) & 0xFFFFFFFF
