"""Command line front end.

Subcommands:

* ``info <cache_dir>``: JSON summary of the cache, per index group
  and file counts plus stored sizes.
* ``items <cache_dir>``: decode the config archive's item group and
  print the definitions as JSON.
* ``npcs <cache_dir>``: the same for the NPC group.
* ``make-test-cache <dir>``: write the invented fixture cache.

The commands work on any folder laid out as a cache, including the
synthetic one this project generates. Nothing here writes outside
the folder named on the command line.
"""

from __future__ import annotations

import argparse
import json
import sys

from . import defs
from .cache import CONFIG_INDEX, ITEMS_GROUP, NPCS_GROUP, Cache
from .writer import make_test_cache


def _clean(defn: dict, file_id: int) -> dict:
    out = {"id": file_id}
    for key, value in defn.items():
        out[key] = value
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cachelab")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("info", "items", "npcs"):
        sub.add_parser(name).add_argument("cache_dir")
    sub.add_parser("make-test-cache").add_argument("cache_dir")
    args = parser.parse_args(argv)

    if args.command == "make-test-cache":
        make_test_cache(args.cache_dir)
        print(json.dumps({"created": args.cache_dir}))
        return 0

    with Cache(args.cache_dir) as cache:
        if args.command == "info":
            print(json.dumps(cache.stats(), indent=2))
        elif args.command == "items":
            files = cache.read_group_files(CONFIG_INDEX, ITEMS_GROUP)
            decoded = [_clean(defs.decode_item(data), fid)
                       for fid, data in sorted(files.items())]
            print(json.dumps(decoded, indent=2))
        elif args.command == "npcs":
            files = cache.read_group_files(CONFIG_INDEX, NPCS_GROUP)
            decoded = [_clean(defs.decode_npc(data), fid)
                       for fid, data in sorted(files.items())]
            print(json.dumps(decoded, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
