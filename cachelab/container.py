"""The container wrapper that surrounds every stored group.

Nothing in the data file is stored bare. Each blob begins with a one
byte compression tag and a four byte length for the payload that
follows. Compression 0 means the payload is the data itself. Values 1
and 2 mean the payload is a BZip2 or GZip stream, and in those cases a
second four byte field records the decompressed length so a reader
can size its buffer before inflating.

Two quirks are worth knowing:

* The BZip2 streams in this format are missing their first four
  bytes. A normal stream opens with the ASCII letters ``BZh`` and a
  digit giving the block size; cache writers strip that prefix, so a
  reader has to put it back before handing the bytes to a standard
  decompressor. The writers this format grew up with used the
  smallest block size, so the restored prefix is ``BZh1`` and the
  encoder here does the mirror image: compress at block size 1 and
  drop the prefix.
* A container may carry a two byte version stamp after the payload.
  Because the payload length is declared up front, a reader can tell
  the stamp is there simply by counting what is left over.

A decompressed group can also be a bundle of several files rather
than one. In that case the file bytes are laid out in chunks: the
payload is written chunk by chunk, and inside each chunk the files
take turns contributing a slice. A trailer at the very end records
how the slicing went: one byte counting the chunks, then, for every
chunk and every file, a four byte signed delta saying how much longer
that file's slice is than the previous file's slice in the same
chunk, and finally one four byte name hash per file. Sizes are
recovered by running accumulation, which keeps the trailer small
when neighbouring files are similar in size.
"""

from __future__ import annotations

import bz2
import gzip
from dataclasses import dataclass
from typing import Optional

COMPRESSION_NONE = 0
COMPRESSION_BZIP2 = 1
COMPRESSION_GZIP = 2

_BZIP_PREFIX = b"BZh1"


@dataclass
class Container:
    compression: int
    data: bytes
    version: Optional[int] = None


def _bzip2_compress(data: bytes) -> bytes:
    raw = bz2.compress(data, compresslevel=1)
    if not raw.startswith(_BZIP_PREFIX):
        raise ValueError("unexpected bzip2 stream header")
    return raw[len(_BZIP_PREFIX):]


def _bzip2_decompress(payload: bytes, expected_size: int) -> bytes:
    out = bz2.decompress(_BZIP_PREFIX + payload)
    if len(out) != expected_size:
        raise ValueError(
            f"bzip2 stream produced {len(out)} bytes, "
            f"header promised {expected_size}")
    return out


def encode_container(data: bytes, compression: int = COMPRESSION_NONE,
                     version: Optional[int] = None) -> bytes:
    if compression == COMPRESSION_NONE:
        payload = data
        out = bytes([compression]) + len(payload).to_bytes(4, "big") + payload
    elif compression == COMPRESSION_BZIP2:
        payload = _bzip2_compress(data)
        out = (bytes([compression]) + len(payload).to_bytes(4, "big")
               + len(data).to_bytes(4, "big") + payload)
    elif compression == COMPRESSION_GZIP:
        payload = gzip.compress(data)
        out = (bytes([compression]) + len(payload).to_bytes(4, "big")
               + len(data).to_bytes(4, "big") + payload)
    else:
        raise ValueError(f"unknown compression {compression}")
    if version is not None:
        out += version.to_bytes(2, "big")
    return out


def decode_container(blob: bytes) -> Container:
    if len(blob) < 5:
        raise ValueError("container is shorter than its own header")
    compression = blob[0]
    payload_length = int.from_bytes(blob[1:5], "big")
    pos = 5
    expected_size = None
    if compression != COMPRESSION_NONE:
        if len(blob) < 9:
            raise ValueError("compressed container is missing its size field")
        expected_size = int.from_bytes(blob[5:9], "big")
        pos = 9
    payload = blob[pos:pos + payload_length]
    if len(payload) != payload_length:
        raise ValueError("container payload is truncated")
    pos += payload_length
    leftover = len(blob) - pos
    version = None
    if leftover == 2:
        version = int.from_bytes(blob[pos:pos + 2], "big")
    elif leftover != 0:
        raise ValueError(f"container has {leftover} unexplained trailing bytes")
    if compression == COMPRESSION_NONE:
        data = payload
    elif compression == COMPRESSION_BZIP2:
        data = _bzip2_decompress(payload, expected_size)
    elif compression == COMPRESSION_GZIP:
        data = gzip.decompress(payload)
        if len(data) != expected_size:
            raise ValueError(
                f"gzip stream produced {len(data)} bytes, "
                f"header promised {expected_size}")
    else:
        raise ValueError(f"unknown compression {compression}")
    return Container(compression=compression, data=data, version=version)


def name_hash(name: str) -> int:
    """The small string hash used for file and group names.

    Each character folds into a running value that is multiplied by
    31 and added to, a pattern simple enough to compute while loading
    a name list. Returned as a signed 32 bit value, the way the
    format stores it.
    """
    value = 0
    for char in name:
        value = (value * 31 + ord(char)) & 0xFFFFFFFF
    if value >= 0x80000000:
        value -= 0x100000000
    return value


def join_bundle(files: list[bytes], name_hashes: Optional[list[int]] = None,
                chunk_size: Optional[int] = None) -> bytes:
    """Pack several files into one bundle payload."""
    if not files:
        raise ValueError("a bundle needs at least one file")
    if name_hashes is None:
        name_hashes = [0] * len(files)
    if len(name_hashes) != len(files):
        raise ValueError("name hash count does not match file count")
    longest = max(len(f) for f in files)
    if chunk_size is None or longest == 0:
        chunks = 1
        step = max(longest, 1)
    else:
        step = chunk_size
        chunks = max(1, -(-longest // step))
    body = bytearray()
    deltas: list[list[int]] = []
    for chunk in range(chunks):
        sizes = []
        for data in files:
            segment = data[chunk * step:(chunk + 1) * step]
            sizes.append(len(segment))
            body += segment
        row = []
        previous = 0
        for size in sizes:
            row.append(size - previous)
            previous = size
        deltas.append(row)
    trailer = bytearray()
    trailer.append(chunks)
    for row in deltas:
        for delta in row:
            trailer += delta.to_bytes(4, "big", signed=True)
    for value in name_hashes:
        trailer += value.to_bytes(4, "big", signed=True)
    return bytes(body) + bytes(trailer)


def split_bundle(payload: bytes, file_count: int) -> list[bytes]:
    """Unpack a bundle payload whose file count is known.

    The file count cannot be recovered from the bundle alone; it
    comes from the reference table, which is why this function takes
    it as an argument.
    """
    if file_count < 1:
        raise ValueError("file count must be positive")
    if file_count == 1:
        return [payload]
    trailer_min = 1 + file_count * 4
    if len(payload) < trailer_min + 4:
        raise ValueError("bundle is too short for its trailer")
    # The chunk count byte sits at the start of the trailer, whose
    # size depends on the chunk count itself, so solve for it: the
    # trailer is 1 + chunks*file_count*4 + file_count*4 bytes long.
    chunks = None
    for guess in range(1, 256):
        size = 1 + guess * file_count * 4 + file_count * 4
        if len(payload) < size:
            break
        if payload[len(payload) - size] == guess:
            chunks = guess
            trailer_size = size
            break
    if chunks is None:
        raise ValueError("could not locate a consistent bundle trailer")
    trailer = payload[len(payload) - trailer_size:]
    body = payload[:len(payload) - trailer_size]
    pos = 1
    sizes: list[list[int]] = []
    for _chunk in range(chunks):
        row = []
        running = 0
        for _file in range(file_count):
            delta = int.from_bytes(trailer[pos:pos + 4], "big", signed=True)
            pos += 4
            running += delta
            if running < 0:
                raise ValueError("bundle trailer produced a negative size")
            row.append(running)
        sizes.append(row)
    files: list[list[bytes]] = [[] for _ in range(file_count)]
    offset = 0
    for chunk in range(chunks):
        for file_index in range(file_count):
            take = sizes[chunk][file_index]
            files[file_index].append(body[offset:offset + take])
            offset += take
    if offset != len(body):
        raise ValueError("bundle body and trailer disagree on size")
    return [b"".join(parts) for parts in files]
