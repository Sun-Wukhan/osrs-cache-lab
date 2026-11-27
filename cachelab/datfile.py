"""Reading the two low level file kinds in a JS5 style cache folder.

A cache folder stores nearly everything in one large data file,
conventionally named ``main_file_cache.dat2``, and keeps a small index
file per archive, ``main_file_cache.idxN``. Index 255 is special: its
entries point at the reference tables that describe every other index.

Each index entry is six bytes: a three byte big endian length followed
by a three byte big endian sector number. The length counts the bytes
of the stored blob (a container, see :mod:`cachelab.container`) and
the sector number says where that blob's chain starts in the data
file.

The data file is a sequence of 520 byte sectors. A sector carries a
short header and then payload bytes, and the header names the next
sector in the chain, so a blob can be scattered across the file and
still be reassembled in order. When the group id fits in sixteen bits
the header is eight bytes (two byte id, two byte part number, three
byte next sector, one byte index id) leaving 512 payload bytes. When
the id needs more room the header grows to ten bytes with a four byte
id, leaving 510 payload bytes.
"""

from __future__ import annotations

import os
from dataclasses import dataclass

SECTOR_SIZE = 520
HEADER_SIZE = 8
EXTENDED_HEADER_SIZE = 10
PAYLOAD_SIZE = SECTOR_SIZE - HEADER_SIZE
EXTENDED_PAYLOAD_SIZE = SECTOR_SIZE - EXTENDED_HEADER_SIZE


@dataclass
class IndexEntry:
    """One six byte record from an index file."""

    length: int
    sector: int

    @property
    def present(self) -> bool:
        return self.length > 0


def parse_index(data: bytes) -> list[IndexEntry]:
    """Split raw index file bytes into entries."""
    if len(data) % 6 != 0:
        raise ValueError("index file size is not a multiple of 6")
    entries = []
    for offset in range(0, len(data), 6):
        length = int.from_bytes(data[offset:offset + 3], "big")
        sector = int.from_bytes(data[offset + 3:offset + 6], "big")
        entries.append(IndexEntry(length=length, sector=sector))
    return entries


def load_index(path: str) -> list[IndexEntry]:
    with open(path, "rb") as handle:
        return parse_index(handle.read())


class DatFile:
    """Random access reader for the sector chained data file."""

    def __init__(self, path: str):
        self.path = path
        self._handle = open(path, "rb")
        self._handle.seek(0, os.SEEK_END)
        self.size = self._handle.tell()

    def close(self) -> None:
        self._handle.close()

    def __enter__(self) -> "DatFile":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def sector_count(self) -> int:
        return self.size // SECTOR_SIZE

    def read_sector(self, sector: int) -> bytes:
        if sector < 0 or (sector + 1) * SECTOR_SIZE > self.size:
            raise ValueError(f"sector {sector} is outside the data file")
        self._handle.seek(sector * SECTOR_SIZE)
        data = self._handle.read(SECTOR_SIZE)
        if len(data) != SECTOR_SIZE:
            raise ValueError(f"short read on sector {sector}")
        return data

    def read_blob(self, index_id: int, group_id: int,
                  entry: IndexEntry) -> bytes:
        """Follow a sector chain and return the stored blob.

        ``index_id`` and ``group_id`` are the caller's expectation of
        what the chain belongs to; every sector header is checked
        against them so a corrupt chain fails loudly instead of
        returning somebody else's bytes.
        """
        if not entry.present:
            raise ValueError("cannot read an empty index entry")
        extended = group_id > 0xFFFF
        header_size = EXTENDED_HEADER_SIZE if extended else HEADER_SIZE
        payload_size = SECTOR_SIZE - header_size
        out = bytearray()
        sector = entry.sector
        part = 0
        remaining = entry.length
        while remaining > 0:
            raw = self.read_sector(sector)
            if extended:
                found_id = int.from_bytes(raw[0:4], "big")
                found_part = int.from_bytes(raw[4:6], "big")
                next_sector = int.from_bytes(raw[6:9], "big")
                found_index = raw[9]
            else:
                found_id = int.from_bytes(raw[0:2], "big")
                found_part = int.from_bytes(raw[2:4], "big")
                next_sector = int.from_bytes(raw[4:7], "big")
                found_index = raw[7]
            if found_id != group_id:
                raise ValueError(
                    f"sector {sector} holds group {found_id}, "
                    f"expected {group_id}")
            if found_part != part:
                raise ValueError(
                    f"sector {sector} is part {found_part}, "
                    f"expected part {part}")
            if found_index != index_id:
                raise ValueError(
                    f"sector {sector} belongs to index {found_index}, "
                    f"expected {index_id}")
            take = min(payload_size, remaining)
            out += raw[header_size:header_size + take]
            remaining -= take
            part += 1
            if remaining > 0:
                if next_sector == 0:
                    raise ValueError("sector chain ended early")
                sector = next_sector
        return bytes(out)
