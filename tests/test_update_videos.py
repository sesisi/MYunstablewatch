import json
import tempfile
import unittest
from pathlib import Path

from scripts.update_videos import FeedError, merge_videos, parse_feed, update_catalogue


CHANNEL_ID = "UCPLMPHT-d8GZOqL_AHJFdQQ"


def make_feed(channel_id=CHANNEL_ID, video_id="abcdefghijk", title="A new video"):
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom" xmlns:yt="http://www.youtube.com/xml/schemas/2015">
      <author><name>Parrot</name><uri>https://www.youtube.com/channel/{channel_id}</uri></author>
      <entry>
        <yt:videoId>{video_id}</yt:videoId>
        <yt:channelId>{channel_id}</yt:channelId>
        <title>{title}</title>
      </entry>
    </feed>""".encode()


class ParseFeedTests(unittest.TestCase):
    def test_parses_channel_upload(self):
        self.assertEqual(
            parse_feed(make_feed(), "Parrot", CHANNEL_ID),
            [["Parrot", "abcdefghijk", "A new video"]],
        )

    def test_rejects_feed_from_another_channel(self):
        with self.assertRaisesRegex(FeedError, "author does not match"):
            parse_feed(make_feed(channel_id="UCkzzNLnuM-VsATWC53ehwOQ"), "Parrot", CHANNEL_ID)

    def test_rejects_entry_from_another_channel(self):
        payload = make_feed().decode().replace(
            f"<yt:channelId>{CHANNEL_ID}</yt:channelId>",
            "<yt:channelId>UCkzzNLnuM-VsATWC53ehwOQ</yt:channelId>",
        ).encode()
        with self.assertRaisesRegex(FeedError, "unexpected channel ID"):
            parse_feed(payload, "Parrot", CHANNEL_ID)


class MergeTests(unittest.TestCase):
    def test_preserves_existing_and_deduplicates_by_video_id(self):
        existing = [["Parrot", "oldvideo123", "Existing"]]
        incoming = [
            ["Parrot", "newvideo123", "New"],
            ["Parrot", "oldvideo123", "Existing duplicate"],
            ["Spoke", "newvideo123", "Same ID"],
        ]

        merged, added = merge_videos(existing, incoming)

        self.assertEqual(added, 1)
        self.assertEqual(
            merged,
            [["Parrot", "newvideo123", "New"], ["Parrot", "oldvideo123", "Existing"]],
        )

    def test_update_does_not_write_when_no_video_is_new(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "videos.json"
            original = [["Parrot", "abcdefghijk", "A new video"]]
            path.write_text(json.dumps(original), encoding="utf-8")
            before = path.read_bytes()

            added, total = update_catalogue(
                path,
                channels=(("Parrot", CHANNEL_ID),),
                fetcher=lambda channel_id: make_feed(),
            )

            self.assertEqual((added, total), (0, 1))
            self.assertEqual(path.read_bytes(), before)

    def test_update_adds_new_feed_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "videos.json"
            path.write_text(json.dumps([["Parrot", "oldvideo123", "Old"]]), encoding="utf-8")

            added, total = update_catalogue(
                path,
                channels=(("Parrot", CHANNEL_ID),),
                fetcher=lambda channel_id: make_feed(),
            )

            self.assertEqual((added, total), (1, 2))
            self.assertEqual(
                json.loads(path.read_text(encoding="utf-8")),
                [
                    ["Parrot", "abcdefghijk", "A new video"],
                    ["Parrot", "oldvideo123", "Old"],
                ],
            )

    def test_update_does_not_write_partial_results_on_feed_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "videos.json"
            original = [["Parrot", "oldvideo123", "Old"]]
            path.write_text(json.dumps(original), encoding="utf-8")
            before = path.read_bytes()
            channels = (
                ("Parrot", CHANNEL_ID),
                ("Wemmbu", "UCkzzNLnuM-VsATWC53ehwOQ"),
            )

            with self.assertRaises(FeedError):
                update_catalogue(
                    path,
                    channels=channels,
                    fetcher=lambda channel_id: make_feed(),
                )

            self.assertEqual(path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
