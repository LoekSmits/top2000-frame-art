"""Offline next-track and visual regression tests for 1.1.7."""
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_v116 import fixture, dt
from now_playing import Chart, NowPlaying, SourceSelector
import image_generator as art
from PIL import Image, ImageDraw


class TestNextTrack(unittest.TestCase):
    def setUp(self):
        self.selector = SourceSelector()
        self.selector.chart = Chart(2026, fixture())
        self.now = dt("2026-12-27T08:29:00")

    def test_planning_previews_sequential_song(self):
        selected = self.selector.select(self.now, None)
        self.assertEqual((selected.rank, selected.next_artist, selected.next_song),
                         (1278, "ZZ Top", "Gimme All Your Lovin'"))

    def test_live_match_previews_same_next_song(self):
        live = NowPlaying("live", "I Follow Rivers", "Triggerfinger",
                          "2026-12-27T08:28:00+01:00", "2026-12-27T08:31:00+01:00")
        selected = self.selector.select(self.now, live)
        self.assertEqual((selected.source, selected.rank, selected.next_artist, selected.next_song),
                         ("live", 1278, "ZZ Top", "Gimme All Your Lovin'"))

    def test_live_unmatched_shows_first_future_schedule(self):
        live = NowPlaying("live", "Unmatched", "Artist", "2026-12-27T08:28:00+01:00",
                          "2026-12-27T08:31:00+01:00")
        selected = self.selector.select(self.now, live)
        self.assertEqual((selected.source, selected.rank, selected.next_artist, selected.next_song),
                         ("live", None, "ZZ Top", "Gimme All Your Lovin'"))

    def test_hourly_gap_previews_upcoming(self):
        selected = self.selector.select(dt("2026-12-27T08:02:00"), None)
        self.assertEqual(selected.source, "unavailable")
        self.assertEqual(selected.next_song, "Can't Hold Us")

    def test_no_chart_no_guessed_next_song(self):
        self.selector.chart = None
        selected = self.selector.select(self.now, None)
        self.assertIsNone(selected.next_song)

    def test_last_track_has_no_next(self):
        chart = self.selector.chart
        selected = self.selector.select(chart.starts[-1], None)
        self.assertIsNone(selected.next_song)
        self.assertIsNone(selected.next_artist)

    def test_changed_preview_triggers_render(self):
        current = self.selector.select(self.now, None)
        key = current.display_key
        current.next_song = "Different scheduled title"
        self.assertNotEqual(key, current.display_key)


class TestVisual(unittest.TestCase):
    def test_translucent_panel_and_preview_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            bg = Path(tmp) / "background.jpg"
            out = Path(tmp) / "rendered.jpg"
            Image.new("RGB", (1920,1080), "#E4B68A").save(bg)
            labels = []
            original = ImageDraw.ImageDraw.text
            def record(draw, xy, text, *a, **kw):
                labels.append(text)
                return original(draw, xy, text, *a, **kw)
            with patch.object(art, "BACKGROUND_IMAGE", str(bg)), patch.object(ImageDraw.ImageDraw, "text", record):
                art.create_now_playing_image("Triggerfinger", "I Follow Rivers", None, str(out),
                                             rank=1278, previous=1200, source="planning",
                                             next_artist="ZZ Top", next_song="Gimme All Your Lovin'")
            self.assertIn("Hierna gepland", labels)
            self.assertIn("ZZ Top", labels)
            self.assertIn("Gimme All Your Lovin'", labels)
            self.assertNotIn("Volgens planning", labels)
            with Image.open(out) as rendered:
                panel_pixel = rendered.getpixel((850, 550))
                back_pixel = rendered.getpixel((1000, 550))
                self.assertGreater(panel_pixel[0], 50)
                self.assertLess(panel_pixel[0], back_pixel[0] - 50)
                self.assertEqual(rendered.size, (3840, 2160))

    def test_preview_long_title_fits(self):
        img = Image.new("RGB", (800, 640))
        draw = ImageDraw.Draw(img)
        text, font = art._fit(draw, "Very long song title " * 20, 714, 53, 36)
        self.assertLessEqual(draw.textlength(text, font=font), 714)

    def test_no_preview_when_end_of_chart(self):
        with tempfile.TemporaryDirectory() as tmp:
            bg = Path(tmp) / "background.jpg"
            out = Path(tmp) / "rendered.jpg"
            Image.new("RGB", (1920,1080), "#E4B68A").save(bg)
            labels = []
            original = ImageDraw.ImageDraw.text
            def record(draw, xy, text, *a, **kw):
                labels.append(text)
                return original(draw, xy, text, *a, **kw)
            with patch.object(art, "BACKGROUND_IMAGE", str(bg)), patch.object(ImageDraw.ImageDraw, "text", record):
                art.create_now_playing_image("Final Artist", "Final Song", None, str(out),
                                             rank=1, previous=1, source="planning")
            self.assertNotIn("Hierna gepland", labels)
            self.assertNotIn("Volgens planning", labels)


if __name__ == "__main__":
    unittest.main(verbosity=2)
