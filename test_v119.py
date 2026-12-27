"""Regression tests for the independently lighter current-rank panel."""
import unittest
from unittest.mock import patch
from PIL import Image, ImageChops
from test_v116 import art
from pathlib import Path
from tempfile import TemporaryDirectory

class TestIndependentTransparency(unittest.TestCase):
    def test_upper_tint_lighter_lower_pixels_unchanged(self):
        image = Image.new("RGB", (240,240), "#E4B68A")
        baseline = image.copy()
        art._soft_panel(baseline, 20,20,200,200)
        art._soft_panel(image, 20,20,200,200, lighter_top=120)
        expected = Image.blend(Image.new("RGB",(1,1),"#E4B68A"),
                               Image.new("RGB",(1,1),"#202127"),.10).getpixel((0,0))
        self.assertEqual(image.getpixel((120,100)), expected)
        self.assertGreater(image.getpixel((120,100))[0],baseline.getpixel((120,100))[0])
        self.assertIsNone(ImageChops.difference(baseline.crop((0,140,240,240)),
                                                image.crop((0,140,240,240))).getbbox())

    def test_rank_only_is_lighter(self):
        image = Image.new("RGB", (240,240), "#E4B68A")
        art._soft_panel(image, 20,20,200,200, lighter_top=200)
        expected = Image.blend(Image.new("RGB",(1,1),"#E4B68A"),
                               Image.new("RGB",(1,1),"#202127"),.10).getpixel((0,0))
        self.assertEqual(image.getpixel((120,180)), expected)

    def test_renderer_only_reduces_rank_tint(self):
        with TemporaryDirectory() as tmp:
            bg = Path(tmp) / "background.jpg"
            out = Path(tmp) / "image.jpg"
            Image.new("RGB", (1920,1080), "#E4B68A").save(bg)
            with patch.object(art, "BACKGROUND_IMAGE", str(bg)), patch.object(art,"_soft_panel", wraps=art._soft_panel) as panel:
                art.create_now_playing_image("Artist", "Song", None, str(out), rank=100,
                                             next_artist="Next artist",next_song="Next song")
                self.assertEqual(panel.call_args.kwargs["lighter_top"],423)
                art.create_now_playing_image("Artist", "Song", None, str(out), source="unavailable",
                                             next_artist="Next artist",next_song="Next song")
                self.assertEqual(panel.call_args.kwargs["lighter_top"],0)
                art.create_now_playing_image("Artist", "Song", None, str(out), rank=1)
                self.assertEqual(panel.call_args.kwargs["lighter_top"],423)
