"""Regression tests for the lighter translucent rank overlay."""
import unittest
from unittest.mock import Mock
from PIL import Image, ImageChops
from test_v116 import art

class TestTransparency(unittest.TestCase):
    def test_tint_uses_35_percent_and_background_remains(self):
        image = Image.new("RGB", (240,240), "#E4B68A")
        original = image.copy()
        art._soft_panel(image, 20,20,200,200)
        expected = Image.blend(Image.new("RGB",(1,1),"#E4B68A"),
                               Image.new("RGB",(1,1),"#202127"),.35).getpixel((0,0))
        self.assertEqual(image.getpixel((120,120)), expected)
        self.assertIsNone(ImageChops.difference(original.crop((0,0,20,240)),
                                                image.crop((0,0,20,240))).getbbox())
        self.assertEqual(image.getpixel((20,20)), original.getpixel((20,20)))

    def test_panel_text_has_subtle_outline(self):
        draw = Mock()
        font = object()
        art._panel_text(draw,(10,10),"Next",font=font,fill="white")
        draw.text.assert_called_once_with((10,10),"Next",font=font,fill="white",
                                          stroke_width=3,stroke_fill="#202127")
