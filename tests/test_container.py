import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from cachelab.container import (COMPRESSION_BZIP2, COMPRESSION_GZIP,
                                COMPRESSION_NONE, decode_container,
                                encode_container, join_bundle,
                                split_bundle)

SAMPLE = b"The quick brown fox jumps over the lazy dog. " * 40


@pytest.mark.parametrize("compression", [COMPRESSION_NONE,
                                         COMPRESSION_BZIP2,
                                         COMPRESSION_GZIP])
def test_container_round_trip(compression):
    blob = encode_container(SAMPLE, compression=compression)
    result = decode_container(blob)
    assert result.data == SAMPLE
    assert result.compression == compression
    assert result.version is None


@pytest.mark.parametrize("compression", [COMPRESSION_NONE,
                                         COMPRESSION_BZIP2,
                                         COMPRESSION_GZIP])
def test_container_version_trailer(compression):
    blob = encode_container(SAMPLE, compression=compression, version=513)
    result = decode_container(blob)
    assert result.data == SAMPLE
    assert result.version == 513


def test_bzip2_payload_has_no_magic_prefix():
    blob = encode_container(SAMPLE, compression=COMPRESSION_BZIP2)
    # Header is 1 compression byte + 4 length bytes + 4 size bytes;
    # the payload after it must not open with the usual BZh letters,
    # because the format strips them.
    assert not blob[9:].startswith(b"BZh")
    assert decode_container(blob).data == SAMPLE


def test_large_payload_round_trip_all_compressions():
    payload = bytes(range(256)) * 60  # 15360 bytes, many sectors worth
    for compression in (COMPRESSION_NONE, COMPRESSION_BZIP2,
                        COMPRESSION_GZIP):
        blob = encode_container(payload, compression=compression)
        assert decode_container(blob).data == payload


def test_bundle_round_trip_single_chunk():
    files = [b"alpha", b"beta beta", b"", b"gamma" * 30]
    packed = join_bundle(files, name_hashes=[11, 22, 33, 44])
    assert split_bundle(packed, len(files)) == files


def test_bundle_round_trip_many_chunks():
    files = [bytes([i]) * (37 * i + 5) for i in range(1, 6)]
    packed = join_bundle(files, chunk_size=16)
    assert split_bundle(packed, len(files)) == files


def test_bundle_single_file_is_identity():
    assert split_bundle(b"just bytes", 1) == [b"just bytes"]


def test_decode_rejects_truncated_container():
    blob = encode_container(SAMPLE, compression=COMPRESSION_NONE)
    with pytest.raises(ValueError):
        decode_container(blob[:-10])
