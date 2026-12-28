import unittest
from unittest.mock import patch

from hancast_sidecar.media.bili_resolver import BiliResolver


class BiliEpisodesTest(unittest.TestCase):
    def test_requested_part_uses_its_own_cid_and_exposes_all_parts(self):
        resolver = BiliResolver()
        info = {
            "title": "课程", "cid": 11, "pic": "", "pages": [
                {"page": 1, "cid": 11, "part": "入门"},
                {"page": 2, "cid": 22, "part": "进阶", "duration": 60},
            ],
        }
        with patch.object(resolver, "_get_anti_crawl_cookie", return_value=""), \
             patch.object(resolver, "_fetch_video_info", return_value=info), \
             patch.object(resolver, "_get_stream_url", return_value=("video", None)) as stream:
            result = resolver.resolve("https://www.bilibili.com/video/BV1234567890?p=2")
        self.assertEqual(result["duration"], 60)
        stream.assert_called_once_with("BV1234567890", 22, "")
        self.assertEqual(result["pages"][1]["url"], "https://www.bilibili.com/video/BV1234567890?p=2")
        self.assertEqual(result["pages"][1]["title"], "课程 · 进阶")

    def test_invalid_part_does_not_play_the_first_part(self):
        resolver = BiliResolver()
        with patch.object(resolver, "_get_anti_crawl_cookie", return_value=""), \
             patch.object(resolver, "_fetch_video_info", return_value={"cid": 11, "pages": [{"cid": 11}]}), \
             patch.object(resolver, "_get_stream_url") as stream:
            with self.assertRaises(ValueError):
                resolver.resolve("https://www.bilibili.com/video/BV1234567890?p=2")

        stream.assert_not_called()

    def test_short_link_uses_redirected_part_unless_overridden(self):
        resolver = BiliResolver()
        info = {"title": "课程", "cid": 11, "pic": "", "pages": [{"cid": 11}, {"cid": 22}]}
        with patch.object(resolver.session, "get") as redirect, \
             patch.object(resolver, "_get_anti_crawl_cookie", return_value=""), \
             patch.object(resolver, "_fetch_video_info", return_value=info), \
             patch.object(resolver, "_get_stream_url", return_value=("video", None)):
            redirect.return_value.headers = {"Location": "https://www.bilibili.com/video/BV1234567890?p=2"}
            self.assertEqual(resolver.resolve("https://b23.tv/abc")["episode_index"], 1)
            self.assertEqual(resolver.resolve("https://b23.tv/abc?p=1")["episode_index"], 0)
