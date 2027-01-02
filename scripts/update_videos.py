#!/usr/bin/env python3
"""Merge public YouTube channel feed uploads into the static video catalogue."""

from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlparse

CHANNELS = (
    ("Parrot", "UCPLMPHT-d8GZOqL_AHJFdQQ"),
    ("Wemmbu", "UCkzzNLnuM-VsATWC53ehwOQ"),
    ("Flame", "UCvYPobTo42NM36X7VC4dLhA"),
    ("Spoke", "UCk2uxbWi5py_iJXaEsh2YRA"),
)
ATOM_NS = "http://www.w3.org/2005/Atom"
YT_NS = "http://www.youtube.com/xml/schemas/2015"
NS = {"atom": ATOM_NS, "yt": YT_NS}
VIDEO_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{11}$")


class FeedError(ValueError):
    """Raised when a public channel feed is malformed or belongs to another channel."""


def feed_url(channel_id: str) -> str:
    return f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"


def fetch_feed(channel_id: str) -> bytes:
    request = urllib.request.Request(
        feed_url(channel_id),
        headers={"User-Agent": "MYunstablewatch video catalogue updater"},
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return response.read()


def parse_feed(payload: bytes, display_name: str, channel_id: str) -> list[list[str]]:
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as exc:
        raise FeedError(f"{display_name}: invalid XML feed: {exc}") from exc

    if root.tag != f"{{{ATOM_NS}}}feed":
        raise FeedError(f"{display_name}: response is not an Atom feed")

    author_uri = root.findtext("atom:author/atom:uri", namespaces=NS) or ""
    author = urlparse(author_uri)
    if (
        author.scheme != "https"
        or author.hostname not in {"youtube.com", "www.youtube.com"}
        or author.path.rstrip("/") != f"/channel/{channel_id}"
    ):
        raise FeedError(f"{display_name}: feed author does not match channel {channel_id}")

    entries = root.findall("atom:entry", NS)
    if not entries:
        raise FeedError(f"{display_name}: feed contains no video entries")

    videos: list[list[str]] = []
    seen: set[str] = set()
    for entry in entries:
        entry_channel = entry.findtext("yt:channelId", namespaces=NS) or ""
        video_id = (entry.findtext("yt:videoId", namespaces=NS) or "").strip()
        title = (entry.findtext("atom:title", namespaces=NS) or "").strip()
        if entry_channel != channel_id:
            raise FeedError(f"{display_name}: video entry has unexpected channel ID {entry_channel!r}")
        if not VIDEO_ID_PATTERN.fullmatch(video_id):
            raise FeedError(f"{display_name}: invalid video ID {video_id!r}")
        if not title:
            raise FeedError(f"{display_name}: video {video_id} has no title")
        if video_id not in seen:
            seen.add(video_id)
            videos.append([display_name, video_id, title])
    return videos


def load_catalogue(path: Path) -> list[list[str]]:
    try:
        catalogue = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise FeedError(f"cannot read video catalogue {path}: {exc}") from exc
    if not isinstance(catalogue, list):
        raise FeedError("video catalogue must be a JSON array")

    known_channels = {name for name, _ in CHANNELS}
    for row in catalogue:
        if (
            not isinstance(row, list)
            or len(row) < 3
            or not isinstance(row[0], str)
            or row[0] not in known_channels
            or not isinstance(row[1], str)
            or not VIDEO_ID_PATTERN.fullmatch(row[1])
            or not isinstance(row[2], str)
            or not row[2].strip()
        ):
            raise FeedError(f"invalid video catalogue entry: {row!r}")
    return catalogue


def merge_videos(
    existing: list[list[str]], incoming: list[list[str]]
) -> tuple[list[list[str]], int]:
    known_ids = {row[1] for row in existing}
    additions: list[list[str]] = []
    for row in incoming:
        if row[1] not in known_ids:
            known_ids.add(row[1])
            additions.append(row)
    return additions + existing, len(additions)


def write_catalogue(path: Path, catalogue: list[list[str]]) -> None:
    content = json.dumps(catalogue, ensure_ascii=False, separators=(",", ":")) + "\n"
    descriptor, temporary_name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as stream:
            stream.write(content)
        os.replace(temporary_name, path)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def update_catalogue(
    path: Path,
    channels: tuple[tuple[str, str], ...] = CHANNELS,
    fetcher=fetch_feed,
) -> tuple[int, int]:
    existing = load_catalogue(path)
    incoming: list[list[str]] = []
    for display_name, channel_id in channels:
        incoming.extend(parse_feed(fetcher(channel_id), display_name, channel_id))

    merged, added = merge_videos(existing, incoming)
    if added:
        write_catalogue(path, merged)
    return added, len(merged)


def main() -> int:
    try:
        added, total = update_catalogue(Path(__file__).resolve().parents[1] / "videos.json")
    except (FeedError, OSError, urllib.error.URLError) as exc:
        print(f"Video catalogue update failed: {exc}", file=sys.stderr)
        return 1
    if added:
        print(f"Added {added} new videos; catalogue now contains {total} entries.")
    else:
        print(f"Video catalogue is up to date ({total} entries).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
