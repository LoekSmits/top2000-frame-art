"""Offline regression tests; never connects to a physical TV or NPO."""
import asyncio
import sys
import tempfile
import types
import unittest
from unittest.mock import patch, AsyncMock
from datetime import datetime, timedelta
from pathlib import Path

# HTTP and Samsung dependencies are mocked. These tests run without network.
sys.modules.setdefault("requests", types.SimpleNamespace(get=lambda *a, **k: None, post=lambda *a, **k: None))
sys.modules.setdefault("samsungtvws", types.ModuleType("samsungtvws"))
sys.modules.setdefault("samsungtvws.async_art", types.SimpleNamespace(SamsungTVAsyncArt=None))

from now_playing import Chart, NowPlaying, SourceSelector, CET, is_fresh
import samsung_frame_upload as samsung
import image_generator as art
from PIL import Image


def dt(s):
    return datetime.fromisoformat(s + "+01:00")


def fixture():
    # A full synthetic chart with four real time/rank observations from
    # 27 December inserted at their official times.
    times = [dt("2026-12-25T00:02:00") + i * timedelta(seconds=290) for i in range(2000)]
    samples = {
        1279: ("2026-12-27T08:22:22", "Macklemore & Ryan Lewis ft. Ray Dalton", "Can't Hold Us", 1500),
        1278: ("2026-12-27T08:27:14", "Triggerfinger", "I Follow Rivers", 1200),
        1277: ("2026-12-27T08:31:22", "ZZ Top", "Gimme All Your Lovin'", 1250),
        1276: ("2026-12-27T08:35:22", "Xavier Rudd", "Follow The Sun", 1077),
    }
    # Keep test-only tracks away from the real fixture times.
    shifted = [t for t in times if not (dt("2026-12-27T08:00:00") <= t < dt("2026-12-27T09:00:00"))]
    others = iter(shifted + [dt("2026-12-31T23:00:00") + timedelta(seconds=60*i) for i in range(60)])
    rows = []
    for rank in range(1, 2001):
        if rank in samples:
            s, artist, title, prev = samples[rank]
            start = dt(s)
        else:
            start = next(others)
            artist, title, prev = "Test Artist", f"Test track {rank}", rank
        rows.append({"broadcastTime":start.isoformat(),
                     "position":{"current":rank,"previous":prev,"type":"stale"},
                     "track":{"artist":artist,"title":title,"coverUrl":"https://example.test/cover.jpg"}})
    return {"chartDate":"2026-12-25 00:00:00","positions":rows}


class TestSource(unittest.TestCase):
    def setUp(self):
        self.selector = SourceSelector()
        self.selector.chart = Chart(2026, fixture())
        self.now = dt("2026-12-27T08:36:00")

    def test_stale_overnight(self):
        stale = NowPlaying("old", "Hurt", "Christina Aguilera", "2026-12-26T22:34:46+01:00",
                           "2026-12-26T22:38:49+01:00")
        self.assertFalse(is_fresh(stale, self.now))
        selected = self.selector.select(self.now, stale)
        self.assertEqual((selected.source, selected.rank, selected.previous), ("planning", 1276, 1077))

    def test_live_recovers_and_rank_is_enriched(self):
        live = NowPlaying("live", "Follow The Sun", "Xavier Rudd", "2026-12-27T08:35:40+01:00",
                          "2026-12-27T08:39:50+01:00")
        a = self.selector.select(self.now, None)
        b = self.selector.select(self.now, live)
        self.assertEqual((b.source, b.rank, b.previous), ("live", 1276, 1077))
        self.assertNotEqual(a.display_key, b.display_key)
        self.assertTrue(b.cover_url)

    def test_fresh_live_wins_even_when_schedule_differs(self):
        live = NowPlaying("live", "Different Song", "Other Artist", "2026-12-27T08:35:40+01:00",
                          "2026-12-27T08:39:50+01:00")
        selected = self.selector.select(self.now, live)
        self.assertEqual(selected.source, "live")
        self.assertIsNone(selected.rank)

    def test_expired_song_never_live(self):
        live = NowPlaying("live", "Song", "Artist", "2026-12-27T08:25:00+01:00",
                          "2026-12-27T08:35:15+01:00")
        self.assertTrue(is_fresh(live, dt("2026-12-27T08:35:14")))
        self.assertFalse(is_fresh(live, dt("2026-12-27T08:35:15")))
        self.assertFalse(is_fresh(live, self.now))

    def test_no_current_data(self):
        self.selector.chart = None
        self.assertEqual(self.selector.select(self.now, None).source, "unavailable")

    def test_future_live_rejected(self):
        live = NowPlaying("live", "Song", "Artist", "2026-12-27T08:50:00+01:00",
                          "2026-12-27T08:55:00+01:00")
        self.assertFalse(is_fresh(live, self.now))

    def test_no_stale_chart_outside_edition(self):
        self.assertEqual(self.selector.select(dt("2027-01-01T10:00:00"), None).source, "unavailable")

    def test_hourly_gap(self):
        self.assertIsNone(self.selector.chart.at(dt("2026-12-27T08:02:00")))

    def test_bad_chart_rejected(self):
        data = fixture()
        data["positions"].pop()
        with self.assertRaises(ValueError):
            Chart(2026, data)

    def test_chart_cache_on_failed_refresh(self):
        original = self.selector.chart
        self.selector.year = 2026
        with patch("now_playing.requests.get", side_effect=OSError):
            self.selector.refresh_chart(self.now)
        self.assertIs(self.selector.chart, original)


class TestArt(unittest.TestCase):
    def test_render_without_cover(self):
        with tempfile.TemporaryDirectory() as tmp:
            bg = Path(tmp) / "background.jpg"
            out = Path(tmp) / "output.jpg"
            Image.new("RGB", (1920,1080), "#223341").save(bg)
            with patch.object(art, "BACKGROUND_IMAGE", str(bg)):
                art.create_now_playing_image("Xavier Rudd", "Follow The Sun", None, str(out),
                                             rank=1276, previous=1077, source="planning")
            with Image.open(out) as rendered:
                self.assertEqual(rendered.size, (3840,2160))
                # Ensure red title band and dark info panel were generated.
                self.assertGreater(rendered.getpixel((720, 1900))[0], 150)
                # The panel is intentionally translucent from v1.1.7 onward.
                panel = rendered.getpixel((850, 150))
                background = rendered.getpixel((1000, 150))
                self.assertLess(max(panel), max(background))
                self.assertGreater(max(panel), 32)


class TestSafety(unittest.TestCase):
    def setUp(self):
        samsung._owned.clear()

    def fake_tv(self, current, inventory, new):
        return types.SimpleNamespace(
            start_listening=AsyncMock(), close=AsyncMock(), supported=AsyncMock(return_value=True),
            get_current=AsyncMock(return_value={"content_id":current}),
            available=AsyncMock(return_value=[{"content_id":i} for i in inventory]),
            upload=AsyncMock(return_value=new), select_image=AsyncMock(), delete_list=AsyncMock())

    def upload(self, tv):
        with tempfile.TemporaryDirectory() as tmp:
            image = Path(tmp) / "cover.jpg"
            image.write_bytes(b"fake")
            with patch.object(samsung, "SamsungTVAsyncArt", return_value=tv), patch.object(samsung.asyncio, "sleep", new_callable=AsyncMock):
                return asyncio.run(samsung.upload_to_samsung_frame_async("tv", str(image)))

    def test_personal_photo_kept(self):
        tv = self.fake_tv("personal", ["personal"], "new")
        self.assertEqual(self.upload(tv), "new")
        tv.delete_list.assert_not_called()

    def test_only_confirmed_app_photo_removed(self):
        samsung._owned["tv"] = "previous-app"
        tv = self.fake_tv("previous-app", ["personal", "previous-app"], "new")
        self.upload(tv)
        tv.delete_list.assert_awaited_once_with(["previous-app"])

    def test_no_deletion_with_existing_id(self):
        samsung._owned["tv"] = "previous-app"
        tv = self.fake_tv("previous-app", ["personal", "previous-app"], "personal")
        self.upload(tv)
        tv.delete_list.assert_not_called()

    def test_no_deletion_if_inventory_unknown(self):
        samsung._owned["tv"] = "previous-app"
        tv = self.fake_tv("previous-app", ["personal", "previous-app"], "new")
        tv.available.side_effect = OSError
        self.upload(tv)
        tv.delete_list.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
