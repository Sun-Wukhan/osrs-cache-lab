# The JS5 cache format, as implemented here

This document describes the on-disk layout that cachelab reads and
writes. It is written from the byte layout the code implements, in
our own words, so it can be published alongside the code. Field
sizes and orderings are facts of the format; the explanations are
ours.

## The folder

A cache is a directory holding one data file and a family of index
files:

| File | Role |
| --- | --- |
| `main_file_cache.dat2` | Every stored byte lives here, in sectors |
| `main_file_cache.idx255` | Index of the reference tables |
| `main_file_cache.idxN` | Index of archive N, for each N in use |

An index file is a flat run of six byte entries, one per group id,
in id order. An entry holds a three byte big endian length and a
three byte big endian sector number. A zero length means the group
is absent. Entry number 255's file is special: its groups are not
game content but the reference tables, one per archive, keyed by the
archive they describe.

## Sectors

The data file is cut into 520 byte sectors. Each sector opens with
a header saying which group this slice belongs to, which slice of
that group it is, and where the next slice lives:

| Bytes | Meaning |
| --- | --- |
| 2 (or 4) | Group id |
| 2 | Part number, counting from 0 |
| 3 | Sector number of the next slice, 0 when the chain ends |
| 1 | Index id the group belongs to |
| rest | Payload: 512 bytes, or 510 with the long header |

When a group id exceeds 65535 the header widens: the id takes four
bytes and the payload shrinks to 510 bytes. A reader follows the
chain from the sector named in the index entry, collecting payload
until it has the entry's declared length. Because each sector
repeats its group id, part number and index id, a reader can check
every hop and refuse a chain that wanders into the wrong group.

## Containers

A group's stored bytes are wrapped in a container:

| Bytes | Meaning |
| --- | --- |
| 1 | Compression kind: 0 none, 1 BZip2, 2 GZip |
| 4 | Length of the payload that follows |
| 4 | Decompressed length, only when compression is not 0 |
| n | The payload |
| 2 | Optional version stamp |

BZip2 payloads arrive with their first four bytes missing. A stock
stream begins with the letters `BZh` and a block size digit; this
format strips that prefix, and the streams were produced with the
smallest block size, so a reader restores the prefix `BZh1` before
decompressing. GZip payloads are ordinary gzip streams. The version
stamp is detectable purely by counting: the declared payload length
tells you where the payload ends, and exactly two leftover bytes
can only be the stamp.

## Bundles

A decompressed group may hold several files. Their bytes are
interleaved in chunks: imagine dealing cards, where in each round
every file contributes its next slice, and the slices are written
out round by round. A trailer at the end of the payload records
the dealing:

| Part | Meaning |
| --- | --- |
| 1 byte | How many chunks (rounds) there are |
| per chunk, per file: 4 bytes | Signed delta: this slice's length minus the previous file's slice length in the same chunk |
| per file: 4 bytes | The file's name hash |

Slice lengths are recovered by running totals within each chunk,
which keeps the numbers small when files grow at similar rates. The
trailer alone does not say how many files there are; that comes
from the reference table, which is why a bundle can only be split
by a reader who has the table.

## Reference tables

Each archive's reference table is itself a group, stored in index
255 under the archive's id, wrapped in a container like any other
group. Unwrapped, its layout is column by column:

1. One byte protocol: 6, or 7 when a revision field follows.
2. Four byte table revision, protocol 7 only.
3. One byte of flags. Bit 0: name hashes are present. Bit 1:
   Whirlpool digests are present. Bit 2: a sizes column is present.
4. Two byte group count.
5. Group ids, each a two byte delta from the previous id.
6. If named: one four byte name hash per group.
7. One four byte CRC per group, taken over the group's stored
   container bytes.
8. If flagged: one 64 byte Whirlpool digest per group.
9. If sizes are flagged: two four byte values per group, the
   stored size and the decompressed size of the group's container.
10. One four byte version per group.
11. One two byte file count per group.
12. File ids per group, each a two byte delta from the previous.
13. If named: one four byte name hash per file.

## Configuration records

The config archive (index 2) stores definition groups; in current
caches group 10 holds items and group 9 holds NPCs, each file in
the group being one definition. A definition is a stream of fields
with no header: read a one byte opcode, read the operand that
opcode implies, repeat until opcode 0 ends the record. Strings are
zero terminated bytes. There is no length prefix and no field
count, so the opcode table is the schema, and a decoder meeting an
opcode it does not know cannot safely skip it. cachelab stops at
that point and reports the opcode and its position rather than
guessing.
