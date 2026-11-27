"""A whole cache folder behind one small class.

Opening a cache means: find the data file and the index files, read
index 255 to fetch every index's reference table, and after that
answer group reads by following the three layers the format stacks
up: index entry to sector chain (datfile), sector chain to container
(container), container payload to individual files (bundle splitting
when the reference table says the group holds more than one file).
"""

from __future__ import annotations

import os
from typing import Optional

from .container import decode_container, split_bundle
from .datfile import DatFile, IndexEntry, load_index
from .reftable import ReferenceTable, parse_reference_table

DATA_NAME = "main_file_cache.dat2"
REFERENCE_INDEX = 255
CONFIG_INDEX = 2
ITEMS_GROUP = 10
NPCS_GROUP = 9


class Cache:
    def __init__(self, folder: str):
        self.folder = folder
        dat_path = os.path.join(folder, DATA_NAME)
        if not os.path.exists(dat_path):
            raise FileNotFoundError(f"no {DATA_NAME} in {folder}")
        self._dat = DatFile(dat_path)
        self._indexes: dict[int, list[IndexEntry]] = {}
        for name in os.listdir(folder):
            if name.startswith("main_file_cache.idx"):
                suffix = name[len("main_file_cache.idx"):]
                if suffix.isdigit():
                    self._indexes[int(suffix)] = load_index(
                        os.path.join(folder, name))
        if REFERENCE_INDEX not in self._indexes:
            raise FileNotFoundError("no main_file_cache.idx255 in "
                                    f"{folder}")
        self._tables: dict[int, ReferenceTable] = {}
        for index_id, entry in enumerate(
                self._indexes[REFERENCE_INDEX]):
            if not entry.present:
                continue
            blob = self._dat.read_blob(REFERENCE_INDEX, index_id, entry)
            container = decode_container(blob)
            self._tables[index_id] = parse_reference_table(container.data)

    def close(self) -> None:
        self._dat.close()

    def __enter__(self) -> "Cache":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ------------------------------------------------------------ queries

    def list_indexes(self) -> list[int]:
        """Index ids that carry a reference table."""
        return sorted(self._tables)

    def reference_table(self, index_id: int) -> ReferenceTable:
        return self._tables[index_id]

    def index_entries(self, index_id: int) -> list[IndexEntry]:
        return self._indexes.get(index_id, [])

    def group_entry(self, index_id: int, group_id: int) -> IndexEntry:
        entries = self._indexes[index_id]
        if group_id >= len(entries):
            raise KeyError(f"index {index_id} has no group {group_id}")
        return entries[group_id]

    # -------------------------------------------------------------- reads

    def read_group(self, index_id: int, group_id: int) -> bytes:
        """Return the decompressed payload of one group."""
        entry = self.group_entry(index_id, group_id)
        if not entry.present:
            raise KeyError(f"group {group_id} in index {index_id} "
                           "is empty")
        blob = self._dat.read_blob(index_id, group_id, entry)
        return decode_container(blob).data

    def read_group_files(self, index_id: int,
                         group_id: int) -> dict[int, bytes]:
        """Return a group as a mapping of file id to file bytes.

        Single file groups come back as ``{file_id: payload}`` using
        the file id the reference table declares (normally 0).
        Multi file groups are split using the bundle trailer, with
        the file count and ids taken from the reference table.
        """
        payload = self.read_group(index_id, group_id)
        table = self._tables.get(index_id)
        info = table.group(group_id) if table else None
        if info is None or len(info.file_ids) <= 1:
            file_id = info.file_ids[0] if info and info.file_ids else 0
            return {file_id: payload}
        parts = split_bundle(payload, len(info.file_ids))
        return dict(zip(info.file_ids, parts))

    # -------------------------------------------------------------- stats

    def index_stats(self, index_id: int) -> dict:
        table = self._tables[index_id]
        entries = self._indexes.get(index_id, [])
        stored = 0
        present = 0
        for entry in entries:
            if entry.present:
                present += 1
                stored += entry.length
        return {
            "index": index_id,
            "groups": len(table.groups),
            "files": sum(len(g.file_ids) for g in table.groups),
            "present_entries": present,
            "stored_bytes": stored,
            "protocol": table.protocol,
        }

    def stats(self) -> dict:
        per_index = [self.index_stats(i) for i in self.list_indexes()]
        return {
            "indexes": per_index,
            "total_groups": sum(s["groups"] for s in per_index),
            "total_files": sum(s["files"] for s in per_index),
            "total_stored_bytes": sum(s["stored_bytes"]
                                      for s in per_index),
            "dat2_bytes": self._dat.size,
        }
