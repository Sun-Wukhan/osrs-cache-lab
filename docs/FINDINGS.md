# Reverse engineering notes

Observations made while implementing a reader and a writer for
this format from its byte layout. These are our interpretations of
why the format is shaped the way it is.

## Sector chaining is a tiny file system

The data file solves the same problem a file system solves: blobs
of arbitrary size must live in a fixed size container, grow without
moving their neighbours, and survive being scattered. The answer
here is the classic one, a linked list of blocks, but with a twist:
every block carries its owner's identity and its own sequence
number. That redundancy costs eight or ten bytes per 520, and in
exchange any reader can validate a chain hop by hop, and a writer
can append forever without a free space map. For a cache that is
patched incrementally by a downloader, append friendliness matters
more than the few percent the headers cost.

## Delta encoding everywhere is a bet on density

Group ids, file ids and even bundle slice sizes are stored as
differences from the previous value. That only pays off if the
values are dense and similarly sized, and in this format they are:
definitions are numbered consecutively, and files in a bundle tend
to be records of the same kind. The format is betting on the shape
of its own content, and the bet is visible everywhere once you look
for it. It also explains the reference table's column layout: a
column of small deltas compresses and scans far better than rows of
wide records would.

## The missing BZip2 header is a fossil

Stripping the first four bytes of every BZip2 stream saves almost
nothing. It reads like an accident of the first encoder, which
evidently wrote the stream starting after the magic, that then
became load bearing: once a million clients expect the short form,
the short form is the format. Every independent reader since has
had to rediscover that the prefix to restore is `BZh1`, block size
included. Formats accrete these fossils; documenting them plainly
is most of what reverse engineering a format actually is.

## Two integrity systems, two different jobs

Each group carries a CRC in its reference table, and optionally a
64 byte Whirlpool digest. The CRC is cheap and catches damaged
transfers. The digest is far stronger and far more expensive, and
it is optional, switched by a table flag. That split suggests two
audiences: the downloader checking its own work with the CRC, and
a launcher wanting cryptographic assurance before running content,
paying for the strong check only where it matters.

## The opcode stream is a schema that can grow

Configuration definitions have no version field and no length
prefix, just a sequence of numbered fields closed by a zero. A
producer can add a new field type by minting a new opcode, and old
records simply never contain it. The cost lands on readers: an
unknown opcode cannot be skipped, because its length is exactly
what you do not know. Our decoders stop and report rather than
guess, and we would argue any honest reader of this format has to
do the same. It is a neat, ruthless design: forward extensible for
the writer, unforgiving for everyone else.

## What a current real cache taught us

We validated this reader against a current cache obtained from a
public archive (kept outside this repository; only aggregate
observations are recorded here). Three findings mattered:

* Several reference tables carry a flags value of 4 or 5, and only
  line up to the byte when a sizes column is included: two four
  byte values per group, evidently the stored and decompressed
  sizes of each container. With that column implemented, the
  tables for three large archives parse and re-serialise through
  our own builder byte for byte identically, across tens of
  thousands of groups. That round trip is the strongest evidence
  in this project that the column layout is right.
* The config archive's table does not line up under the same
  layout, and its groups hold far more files than any other
  archive's. Something extra is going on there that we have not
  derived yet; we would rather say so than force a fit.
* Current definition records carry more than the classic opcode
  subset: our item decoder, pointed at a real item group whose
  container and bundle layers decoded cleanly, stops early on an
  opcode outside its verified set, exactly as designed. The layers
  below the definitions are solid; the definition layer has grown
  new fields since the classic layout, and mapping them is future
  work rather than something to guess at.

## The reference table is the real index

Nothing in the data file is self describing. Sectors know their
group but not their meaning; containers know their compression but
not their files; bundles cannot even be split without an external
file count. All semantics live in the reference tables in index
255. Whoever controls those tables controls the cache, which is
why they carry the integrity material. Read the tables first is
not just our parser's architecture, it is the format's.
