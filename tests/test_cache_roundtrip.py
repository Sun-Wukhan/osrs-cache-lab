import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cachelab.cache import Cache
from cachelab.datfile import DatFile, IndexEntry, load_index
from cachelab.writer import (TEST_ITEMS, TEST_NPCS, _SectorAllocator,
                             make_test_cache)


@pytest.fixture()
def cache_dir(tmp_path):
    folder = str(tmp_path / "cache")
    make_test_cache(folder)
    return folder


def test_synthetic_cache_items_recovered(cache_dir):
    with Cache(cache_dir) as cache:
        files = cache.read_group_files(2, 10)
    from cachelab import defs
    decoded = {fid: defs.decode_item(data)
               for fid, data in files.items()}
    assert sorted(decoded) == [0, 1, 2]
    for expected in TEST_ITEMS:
        got = decoded[expected["id"]]
        assert got["_complete"] is True
        assert got["name"] == expected["name"]
        assert got["model_id"] == expected["model_id"]
        assert got["value"] == expected["value"]
        assert got["zoom"] == expected["zoom"]
        assert got["stackable"] == expected.get("stackable", False)
        assert got["members"] == expected.get("members", False)
        assert got["tradeable"] == expected.get("tradeable", False)
        assert got["ground_actions"] == expected["ground_actions"] \
            if "ground_actions" in expected else True
        if "x_offset" in expected:
            assert got["x_offset"] == expected["x_offset"]
            assert got["y_offset"] == expected["y_offset"]


def test_synthetic_cache_npcs_recovered(cache_dir):
    from cachelab import defs
    with Cache(cache_dir) as cache:
        files = cache.read_group_files(2, 9)
    decoded = {fid: defs.decode_npc(data) for fid, data in files.items()}
    for expected in TEST_NPCS:
        got = decoded[expected["id"]]
        assert got["_complete"] is True
        assert got["name"] == expected["name"]
        assert got["models"] == expected["models"]
        assert got["size"] == expected["size"]
        assert got["options"] == expected["options"]


def test_synthetic_cache_raw_groups(cache_dir):
    with Cache(cache_dir) as cache:
        assert cache.read_group(0, 0) == b"synthetic cache says hello"
        big = cache.read_group(5, 3)
        assert big == bytes(range(256)) * 24
        assert cache.list_indexes() == [0, 2, 5]


def test_synthetic_cache_stats(cache_dir):
    with Cache(cache_dir) as cache:
        stats = cache.stats()
    assert stats["total_groups"] == 4
    assert stats["total_files"] == 1 + 3 + 2 + 1
    assert stats["dat2_bytes"] % 520 == 0


def test_sector_chain_exact_payload_boundary(tmp_path):
    # A stored blob of exactly one payload (512 data bytes plus its
    # 5 byte container header is 517, so use a container whose total
    # length lands exactly on two full payloads instead) and a blob
    # of exactly 512 bytes total.
    folder = str(tmp_path / "cache")
    from cachelab.writer import build_cache
    exact = bytes(512 - 5)  # container total: 512 bytes exactly
    build_cache(folder, {0: {0: {"data": exact}}}, named=False)
    with Cache(folder) as cache:
        assert cache.read_group(0, 0) == exact


def test_extended_sector_header_round_trip(tmp_path):
    # Exercise the ten byte header form directly at the data file
    # layer: a group id above 65535 chained across several sectors.
    path = str(tmp_path / "main_file_cache.dat2")
    allocator = _SectorAllocator()
    blob = bytes(range(256)) * 9  # 2304 bytes, needs 5 extended sectors
    first, length = allocator.store(3, 70001, blob)
    with open(path, "wb") as handle:
        handle.write(allocator.bytes())
    with DatFile(path) as dat:
        entry = IndexEntry(length=length, sector=first)
        assert dat.read_blob(3, 70001, entry) == blob


def test_sector_chain_rejects_wrong_index(tmp_path):
    path = str(tmp_path / "main_file_cache.dat2")
    allocator = _SectorAllocator()
    first, length = allocator.store(3, 5, b"x" * 100)
    with open(path, "wb") as handle:
        handle.write(allocator.bytes())
    with DatFile(path) as dat:
        entry = IndexEntry(length=length, sector=first)
        with pytest.raises(ValueError):
            dat.read_blob(4, 5, entry)


def test_index_file_entry_count(cache_dir):
    entries = load_index(os.path.join(cache_dir, "main_file_cache.idx2"))
    assert entries[9].present and entries[10].present
    assert not entries[0].present
