"""cachelab: an original, from scratch reader for JS5 style caches.

Written for interoperability research. Contains no game data and no
code from any game client; the synthetic fixtures are invented.
"""

from .cache import Cache
from .container import (COMPRESSION_BZIP2, COMPRESSION_GZIP,
                        COMPRESSION_NONE, decode_container,
                        encode_container)
from .reftable import parse_reference_table, build_reference_table

__all__ = [
    "Cache",
    "COMPRESSION_NONE",
    "COMPRESSION_BZIP2",
    "COMPRESSION_GZIP",
    "encode_container",
    "decode_container",
    "parse_reference_table",
    "build_reference_table",
]

__version__ = "0.1.0"
