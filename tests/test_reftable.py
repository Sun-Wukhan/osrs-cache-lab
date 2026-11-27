import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cachelab.reftable import (GroupInfo, ReferenceTable,
                               build_reference_table,
                               parse_reference_table)


def sample_table(**overrides):
    table = ReferenceTable(
        protocol=7, revision=42, named=True, whirlpool=False,
        groups=[
            GroupInfo(group_id=0, file_ids=[0], name_hash=111,
                      crc=123456, version=3, file_name_hashes=[999]),
            GroupInfo(group_id=9, file_ids=[0, 1, 2, 7], name_hash=-55,
                      crc=777, version=1,
                      file_name_hashes=[1, 2, 3, 4]),
            GroupInfo(group_id=10, file_ids=[0, 5], name_hash=222,
                      crc=888, version=2, file_name_hashes=[5, 6]),
        ])
    for key, value in overrides.items():
        setattr(table, key, value)
    return table


def assert_same_table(expected, actual):
    assert actual.protocol == expected.protocol
    assert actual.revision == (expected.revision
                              if expected.protocol == 7 else 0)
    assert actual.named == expected.named
    assert actual.whirlpool == expected.whirlpool
    assert len(actual.groups) == len(expected.groups)
    for want, got in zip(sorted(expected.groups,
                                key=lambda g: g.group_id),
                         actual.groups):
        assert got.group_id == want.group_id
        assert got.file_ids == want.file_ids
        assert got.crc == want.crc
        assert got.version == want.version
        if expected.named:
            assert got.name_hash == want.name_hash
            assert got.file_name_hashes == want.file_name_hashes
        if expected.whirlpool:
            assert got.whirlpool == (want.whirlpool or bytes(64))


def test_round_trip_protocol7_named():
    table = sample_table()
    assert_same_table(table, parse_reference_table(
        build_reference_table(table)))


def test_round_trip_protocol6_unnamed():
    table = sample_table(protocol=6, named=False)
    assert_same_table(table, parse_reference_table(
        build_reference_table(table)))


def test_round_trip_whirlpool_flag():
    table = sample_table(whirlpool=True)
    table.groups[0].whirlpool = bytes(range(64))
    assert_same_table(table, parse_reference_table(
        build_reference_table(table)))


def test_round_trip_sizes_flag():
    table = sample_table(sizes=True)
    table.groups[0].sizes = (1234, 56789)
    table.groups[1].sizes = (55, 66)
    table.groups[2].sizes = (0, 0)
    actual = parse_reference_table(build_reference_table(table))
    assert actual.sizes is True
    assert [g.sizes for g in actual.groups] == \
        [g.sizes for g in table.groups]


def test_empty_table_round_trip():
    table = ReferenceTable(protocol=7, revision=0, named=False,
                           groups=[])
    actual = parse_reference_table(build_reference_table(table))
    assert actual.groups == []
