#!/usr/bin/env python3
"""Fetch one Parquet member from a ListenBrainz Spark dump without downloading the archive.

The official Spark dump is a single *uncompressed* tar (about 245 GB) served by
data.metabrainz.org, which supports HTTP Range requests. A tar file is a list of
512-byte headers, each followed by its member's bytes, so we can:

  list   walk the headers with tiny Range requests (512 bytes each) and print
         "data_offset<TAB>size<TAB>name" for every regular member
  fetch  read the header that precedes a member, check that its name and size
         match, then download exactly that member's byte range

Standard library only. Example (the pilot's member; see README):

  python3.12 scripts/listenbrainz_fetch.py fetch \
      --member listenbrainz-spark-dump-2789-20261115-000003-full/NNN.parquet \
      --header-offset OFFSET --out data/raw/listenbrainz/
"""

from __future__ import annotations

import argparse
import hashlib
import http.client
import sys
import tarfile
import time
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_URL = (
    "https://data.metabrainz.org/pub/musicbrainz/listenbrainz/fullexport/"
    "listenbrainz-dump-2789-20261115-000003-full/"
    "listenbrainz-spark-dump-2789-20261115-000003-full.tar"
)
BLOCK = 512
USER_AGENT = "wrapped-stress-test-pilot/0.1 (range fetch of one dump member)"


class RangeReader:
    """Keep-alive HTTPS client that only issues byte-range GETs."""

    def __init__(self, url: str) -> None:
        parts = urlsplit(url)
        if parts.scheme != "https":
            raise SystemExit("error: only https URLs are supported")
        self.host, self.path = parts.netloc, parts.path
        self.conn = http.client.HTTPSConnection(self.host, timeout=60)

    def _reset(self) -> None:
        self.conn.close()
        self.conn = http.client.HTTPSConnection(self.host, timeout=60)

    def total_size(self) -> int:
        self.conn.request("HEAD", self.path, headers={"User-Agent": USER_AGENT})
        resp = self.conn.getresponse()
        resp.read()
        if resp.headers.get("Accept-Ranges") != "bytes":
            raise SystemExit("error: server does not advertise byte-range support")
        return int(resp.headers["Content-Length"])

    def get(self, start: int, length: int, sink=None, attempts: int = 5) -> bytes:
        """Return bytes [start, start+length), or stream them to sink."""
        end = start + length - 1
        for attempt in range(1, attempts + 1):
            try:
                self.conn.request(
                    "GET", self.path, headers={"Range": f"bytes={start}-{end}", "User-Agent": USER_AGENT}
                )
                resp = self.conn.getresponse()
                if resp.status != 206:
                    resp.read()
                    raise RuntimeError(f"expected HTTP 206 Partial Content, got {resp.status}")
                if sink is None:
                    data = resp.read()
                    if len(data) != length:
                        raise RuntimeError(f"short read: {len(data)} of {length} bytes")
                    return data
                got = 0
                while chunk := resp.read(1 << 20):
                    sink.write(chunk)
                    got += len(chunk)
                if got != length:
                    raise RuntimeError(f"short read: {got} of {length} bytes")
                return b""
            except (OSError, http.client.HTTPException, RuntimeError) as exc:
                if attempt == attempts or sink is not None:
                    raise SystemExit(f"error: range {start}-{end} failed: {exc}") from None
                time.sleep(2 * attempt)
                self._reset()
        raise AssertionError("unreachable")


def parse_header(block: bytes) -> tarfile.TarInfo | None:
    if block == b"\0" * BLOCK:
        return None
    return tarfile.TarInfo.frombuf(block, "utf-8", "surrogateescape")


def cmd_list(args: argparse.Namespace) -> int:
    reader = RangeReader(args.url)
    offset, shown = args.start, 0
    while shown < args.max:
        info = parse_header(reader.get(offset, BLOCK))
        if info is None:
            print(f"# end of archive at byte {offset}", file=sys.stderr)
            break
        if info.isreg():
            print(f"{offset}\t{offset + BLOCK}\t{info.size}\t{info.name}", flush=True)
            shown += 1
        offset += BLOCK + -(-info.size // BLOCK) * BLOCK
    return 0


def cmd_fetch(args: argparse.Namespace) -> int:
    reader = RangeReader(args.url)
    info = parse_header(reader.get(args.header_offset, BLOCK))
    if info is None or not info.isreg():
        raise SystemExit(f"error: no regular tar member header at byte {args.header_offset}")
    if info.name != args.member:
        raise SystemExit(f"error: header at {args.header_offset} names {info.name!r}, not {args.member!r}")

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / Path(info.name).name
    partial = target.with_suffix(target.suffix + ".part")
    print(f"fetching {info.name} ({info.size:,} bytes) from byte {args.header_offset + BLOCK}", file=sys.stderr)
    with partial.open("wb") as sink:
        reader.get(args.header_offset + BLOCK, info.size, sink=sink)

    data = partial.read_bytes()
    if len(data) != info.size:
        raise SystemExit(f"error: downloaded {len(data)} bytes, header says {info.size}")
    if not (data[:4] == b"PAR1" and data[-4:] == b"PAR1"):
        raise SystemExit("error: downloaded member is not a complete Parquet file (PAR1 magic missing)")
    partial.replace(target)
    print(f"ok: {target}  size={info.size}  sha256={hashlib.sha256(data).hexdigest()}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--url", default=DEFAULT_URL, help="Spark dump .tar URL (default: 2026-11-15 full dump)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_list = sub.add_parser("list", help="walk tar headers and print header_offset, data_offset, size, name")
    p_list.add_argument("--start", type=int, default=0, help="byte offset of a tar header to start from")
    p_list.add_argument("--max", type=int, default=50, help="stop after this many regular members")
    p_list.set_defaults(func=cmd_list)

    p_fetch = sub.add_parser("fetch", help="download one member by its header offset")
    p_fetch.add_argument("--member", required=True, help="full member name inside the tar")
    p_fetch.add_argument("--header-offset", type=int, required=True, help="byte offset of the member's tar header")
    p_fetch.add_argument("--out", default="data/raw/listenbrainz", help="output directory (git-ignored)")
    p_fetch.set_defaults(func=cmd_fetch)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
