"""A synthetic cache writer, and the invented test cache it builds.

The reader modules are only half a proof. To show they understand
the format rather than merely survive one example, this module
writes complete cache folders from scratch: it containers payloads,
lays them into the data file sector by sector, writes the index
files, and builds reference tables describing what it wrote. Every
byte of content in the generated cache is invented here, names like
"Test sword" and "Practice dummy" included, so the fixture can live
in the open with nothing borrowed from any real game data.

Sector allocation is deliberately simple: sectors are handed out
sequentially as blobs arrive, each blob's chain linking forward to
the next sector it owns. Nothing is reused or compacted, which is
fine for a fixture and keeps the layout easy to audit.
"""

from __future__ import annotations

import os

from . import defs
from .container import (COMPRESSION_BZIP2, COMPRESSION_GZIP,
                        COMPRESSION_NONE, encode_container, join_bundle,
                        name_hash)
from .datfile import (EXTENDED_PAYLOAD_SIZE, PAYLOAD_SIZE, SECTOR_SIZE)
from .reftable import (GroupInfo, ReferenceTable, build_reference_table,
                        crc32_of)

DATA_NAME = "main_file_cache.dat2"
REFERENCE_INDEX = 255


class _SectorAllocator:
    def __init__(self):
        self.sectors: list[bytes] = []

    def store(self, index_id: int, group_id: int, blob: bytes) -> tuple[int, int]:
        """Append a blob as a sector chain; return (first sector, length)."""
        extended = group_id > 0xFFFF
        payload_size = EXTENDED_PAYLOAD_SIZE if extended else PAYLOAD_SIZE
        chunks = [blob[i:i + payload_size]
                  for i in range(0, len(blob), payload_size)] or [b""]
        first = len(self.sectors)
        for part, chunk in enumerate(chunks):
            sector_index = len(self.sectors)
            next_sector = sector_index + 1 if part + 1 < len(chunks) else 0
            header = bytearray()
            if extended:
                header += group_id.to_bytes(4, "big")
            else:
                header += group_id.to_bytes(2, "big")
            header += part.to_bytes(2, "big")
            header += next_sector.to_bytes(3, "big")
            header.append(index_id)
            sector = bytes(header) + chunk
            sector = sector + bytes(SECTOR_SIZE - len(sector))
            self.sectors.append(sector)
        return first, len(blob)

    def bytes(self) -> bytes:
        return b"".join(self.sectors)


def _index_bytes(entries: dict[int, tuple[int, int]], highest: int) -> bytes:
    out = bytearray()
    for group_id in range(highest + 1):
        length, sector = entries.get(group_id, (0, 0))
        out += length.to_bytes(3, "big")
        out += sector.to_bytes(3, "big")
    return bytes(out)


def build_cache(folder: str,
                groups: dict[int, dict[int, dict]],
                protocol: int = 7,
                named: bool = True) -> None:
    """High level cache assembly.

    ``groups`` maps index id -> group id -> a spec dict with keys:
    ``data`` (decompressed payload bytes) or ``files`` (a list of
    (file_id, bytes) pairs to bundle), ``compression`` (default 0),
    ``version`` (container version stamp, optional) and
    ``table_version`` (reference table version, default 1).
    """
    os.makedirs(folder, exist_ok=True)
    allocator = _SectorAllocator()
    # First pass: store every real group, remembering where it went.
    placements: dict[int, dict[int, tuple[int, int]]] = {}
    tables: dict[int, ReferenceTable] = {}
    for index_id in sorted(groups):
        placements[index_id] = {}
        infos: list[GroupInfo] = []
        for group_id in sorted(groups[index_id]):
            spec = groups[index_id][group_id]
            if "files" in spec:
                pairs = sorted(spec["files"], key=lambda p: p[0])
                payload = join_bundle(
                    [data for _fid, data in pairs],
                    name_hashes=[name_hash(str(fid)) for fid, _ in pairs]
                    if named else None)
                file_ids = [fid for fid, _ in pairs]
            else:
                payload = spec["data"]
                file_ids = [0]
            blob = encode_container(
                payload,
                compression=spec.get("compression", COMPRESSION_NONE),
                version=spec.get("version"))
            first, length = allocator.store(index_id, group_id, blob)
            placements[index_id][group_id] = (length, first)
            infos.append(GroupInfo(
                group_id=group_id,
                file_ids=file_ids,
                name_hash=name_hash(str(group_id)) if named else None,
                crc=crc32_of(blob),
                version=spec.get("table_version", 1),
                file_name_hashes=[name_hash(str(fid)) for fid in file_ids]
                if named else None))
        tables[index_id] = ReferenceTable(
            protocol=protocol, revision=1, named=named, groups=infos)
    # Second pass: store each reference table as a group of index 255,
    # keyed by the index it describes.
    ref_placements: dict[int, tuple[int, int]] = {}
    for index_id in sorted(tables):
        payload = build_reference_table(tables[index_id])
        blob = encode_container(payload, compression=COMPRESSION_NONE)
        first, length = allocator.store(REFERENCE_INDEX, index_id, blob)
        ref_placements[index_id] = (length, first)
    with open(os.path.join(folder, DATA_NAME), "wb") as handle:
        handle.write(allocator.bytes())
    for index_id, entries in placements.items():
        highest = max(entries) if entries else -1
        path = os.path.join(folder, f"main_file_cache.idx{index_id}")
        with open(path, "wb") as handle:
            handle.write(_index_bytes(
                {gid: v for gid, v in entries.items()}, highest))
    highest_ref = max(ref_placements) if ref_placements else -1
    with open(os.path.join(folder, "main_file_cache.idx255"), "wb") as handle:
        handle.write(_index_bytes(ref_placements, highest_ref))


# ------------------------------------------------------------- test cache

TEST_ITEMS = [
    {"id": 0, "model_id": 1001, "name": "Test sword", "zoom": 2000,
     "rotation_x": 512, "rotation_y": 128, "x_offset": -3, "y_offset": 5,
     "value": 12345, "members": True,
     "ground_actions": ["Take", None, None, None, "Examine"],
     "inventory_actions": ["Wield", None, "Drop", None, "Examine"],
     "tradeable": True},
    {"id": 1, "model_id": 1002, "name": "Practice shield", "zoom": 1500,
     "value": 250,
     "ground_actions": ["Take", None, None, None, None],
     "inventory_actions": ["Wear", None, None, None, None]},
    {"id": 2, "model_id": 1003, "name": "Training apple", "zoom": 900,
     "stackable": True, "value": 7,
     "inventory_actions": ["Eat", None, "Drop", None, None]},
]

TEST_NPCS = [
    {"id": 0, "models": [2001, 2002], "name": "Test goblin", "size": 1,
     "stand_animation": 300, "walk_animation": 301,
     "movement_animations": [301, 302, 303, 304],
     "options": ["Talk-to", "Attack", None, None, None]},
    {"id": 1, "models": [2003], "name": "Practice dummy", "size": 1,
     "stand_animation": 0, "walk_animation": 0,
     "options": ["Hit", None, None, None, "Examine"]},
]

CONFIG_INDEX = 2
ITEMS_GROUP = 10
NPCS_GROUP = 9


def make_test_cache(folder: str) -> None:
    """Build the invented fixture cache used by the CLI and tests.

    Contents: one raw group in index 0 (gzip), the config index with
    an items group (bzip2) and an NPC group (uncompressed), and a
    large group in index 5 whose payload spans many sectors so chain
    following is exercised end to end. (The extended sector header
    form is covered separately at the data file layer by the tests;
    reference tables delta encode group ids in sixteen bits, so a
    fixture group id beyond that range could not be described by its
    own table.)
    """
    items_payload = [(item["id"], defs.encode_item(item))
                     for item in TEST_ITEMS]
    npcs_payload = [(npc["id"], defs.encode_npc(npc)) for npc in TEST_NPCS]
    groups = {
        0: {0: {"data": b"synthetic cache says hello",
                "compression": COMPRESSION_GZIP}},
        CONFIG_INDEX: {
            ITEMS_GROUP: {"files": items_payload,
                          "compression": COMPRESSION_BZIP2},
            NPCS_GROUP: {"files": npcs_payload,
                         "compression": COMPRESSION_NONE},
        },
        5: {3: {"data": bytes(range(256)) * 24,
                "compression": COMPRESSION_NONE}},
    }
    build_cache(folder, groups, protocol=7, named=True)
