# OSRS Cache Lab

We reverse engineered the Old School RuneScape game cache format
(JS5) and built a parser for it from scratch: a reader, a writer,
definition decoders, and a full description of the format in our
own words.

## Clean room statement

Every line of code and prose in this repository is original. It was
written from the format's byte layout as implemented and tested
here. This repository contains no Jagex code, no decompiled client
code, and no game data of any kind: no cache files, no extracted
item or NPC databases, no sprites, models, or maps. The test
fixtures are synthetic caches whose contents were invented for this
project (items named things like "Test sword"). This is an
interoperability and research tool. It is not affiliated with or
endorsed by Jagex. Old School RuneScape and RuneScape are
trademarks of Jagex Ltd.

## What it does

* Reads a cache folder: the `main_file_cache.dat2` data file and
  its `main_file_cache.idxN` index files, following sector chains
  with both the 8 byte and the 10 byte (extended) sector headers.
* Decodes containers with no compression, BZip2 (including the
  format's stripped header quirk), or GZip, with optional version
  stamps.
* Splits multi file groups using the bundle trailer format.
* Parses and builds reference tables, protocol 6 and 7, named and
  unnamed, with or without Whirlpool digest and sizes columns.
* Decodes item and NPC configuration definitions from the config
  archive. The item decoder interprets 21 opcodes and the NPC
  decoder 11; both stop cleanly and report position on any opcode
  outside that verified subset rather than guessing.
* Writes complete synthetic caches from scratch, which the test
  suite round trips through the reader.
* Provides a CLI: cache statistics as JSON, decoded items and NPCs
  as JSON, and a fixture generator.

## Quickstart

Requires Python 3.10 or newer. The library uses only the standard
library; pytest is needed only to run the tests.

```sh
pip install -e .
python -m cachelab make-test-cache /tmp/demo-cache
python -m cachelab info /tmp/demo-cache
python -m cachelab items /tmp/demo-cache
python -m cachelab npcs /tmp/demo-cache
python -m pytest
```

Point `info`, `items`, or `npcs` at any folder laid out as a cache
and the same commands describe it.

## Layout

| Path | Contents |
| --- | --- |
| `cachelab/datfile.py` | Index entries and the sector chain reader |
| `cachelab/container.py` | Container codec and bundle split/join |
| `cachelab/reftable.py` | Reference table parse and build |
| `cachelab/cache.py` | The Cache class tying the layers together |
| `cachelab/defs.py` | Item and NPC definition decoders and encoders |
| `cachelab/writer.py` | Synthetic cache writer and fixture generator |
| `cachelab/cli.py` | Command line interface |
| `docs/JS5-FORMAT.md` | The format, described in our own words |
| `docs/FINDINGS.md` | Reverse engineering notes and design reading |
| `tests/` | The pytest suite |

## Honest limits

* Definition decoding covers a verified subset of opcodes (listed
  in `cachelab/defs.py`). Records using other opcodes decode up to
  the first unknown one and report where they stopped.
* The parser decodes group payloads; it does not interpret model,
  sprite, or map data formats.
* Reference table Whirlpool digests are carried and size checked,
  not recomputed (Python's standard library has no Whirlpool).
* Validated against a current real cache (kept outside this repo):
  most reference tables parse and re-serialise byte identically,
  but the config archive's table has additional structure we have
  not derived yet, and current definition records use opcodes
  beyond the verified subset, so real records may decode only
  partially. See docs/FINDINGS.md for the details.

## Licence

MIT, see LICENSE. The licence covers our code only.
