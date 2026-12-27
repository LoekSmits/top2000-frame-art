"""Preserve the existing café/background art, with a clear chart information card."""
import os
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps

OUTPUT_DIR = "resources"
NPO_RADIO2_LOGO = os.path.join(OUTPUT_DIR, "npo_radio2_logo.png")
TOP2000_LOGO = os.path.join(OUTPUT_DIR, "top2000_logo.png")
BACKGROUND_IMAGE = os.path.join(OUTPUT_DIR, "background_cafe.jpg")
DEFAULT_OUTPUT = os.path.join(OUTPUT_DIR, "now_playing.jpg")
WIDTH, HEIGHT = 3840, 2160
RED = "#DA0D14"


def _font(size, bold=True):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for path in (f"/usr/share/fonts/ttf-dejavu/{name}",
                 f"/usr/share/fonts/truetype/dejavu/{name}", name):
        try:
            return ImageFont.truetype(path, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _fit(draw, text, width, size, minimum=36):
    while size >= minimum:
        font = _font(size)
        if draw.textlength(text, font=font) <= width:
            return text, font
        size -= 4
    font = _font(minimum)
    while text and draw.textlength(text + "…", font=font) > width:
        text = text[:-1]
    return text + "…", font


def _logo(img, path, width, x, y, bottom=False):
    try:
        with Image.open(path) as original:
            logo = original.convert("RGBA")
            logo = logo.resize((width, int(width * logo.height / logo.width)), Image.Resampling.LANCZOS)
            if bottom:
                y -= logo.height
            img.paste(logo, (x, y), logo)
    except Exception as exc:
        print(f"Logo unavailable: {type(exc).__name__}")


def create_now_playing_image(artist, title, cover_url, output_path=None,
                             rank=None, previous=None, movement=None, source="live"):
    output_path = output_path or DEFAULT_OUTPUT

    with Image.open(BACKGROUND_IMAGE) as original:
        img = ImageOps.fit(original.convert("RGB"), (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)

    # Keep the cover prominent. If none can be retrieved, show the current
    # track info on the café background instead of retaining the older track.
    cover = None
    if isinstance(cover_url, str) and cover_url.startswith("https://"):
        try:
            response = requests.get(cover_url, timeout=(4, 10))
            response.raise_for_status()
            with Image.open(BytesIO(response.content)) as original:
                cover = original.convert("RGB")
                cover.thumbnail((3000, HEIGHT), Image.Resampling.LANCZOS)
                # Enlarge smaller official album covers to the existing full
                # screen composition, maintaining aspect ratio.
                scale = min(HEIGHT / cover.height, 3000 / cover.width)
                cover = cover.resize((int(cover.width * scale), int(cover.height * scale)),
                                     Image.Resampling.LANCZOS)
        except Exception as exc:
            print(f"Cover unavailable: {type(exc).__name__}")
    if cover:
        img.paste(cover, ((WIDTH - cover.width) // 2, (HEIGHT - cover.height) // 2))

    # Official logos remain in their familiar positions.
    _logo(img, NPO_RADIO2_LOGO, 320, WIDTH - 400, 80)
    _logo(img, TOP2000_LOGO, 600, 40, HEIGHT - 80, bottom=True)
    draw = ImageDraw.Draw(img)

    # A compact left-side chart card. A wide album cover may sit behind the
    # card, so use an opaque dark panel for predictable readability.
    if rank is not None or source != "live":
        x, y, w = 80, 90, 710
        h = 426 if rank is not None else 130
        if rank is not None and source == "planning":
            h += 95
        draw.rounded_rectangle((x, y, x + w, y + h), radius=32, fill="#131319")
        if rank is not None:
            draw.text((x + 43, y + 34), "TOP 2000", font=_font(66), fill="#E8E8EB")
            draw.text((x + 33, y + 105), f"#{rank}", font=_font(148), fill="white")
            if previous:
                delta = previous - rank
                trend = f"+{delta} gestegen" if delta > 0 else f"{abs(delta)} gedaald" if delta < 0 else "Ongewijzigd"
                color = "#7EDBA0" if delta > 0 else "#FF9494" if delta < 0 else "#EEEEEE"
                draw.text((x + 43, y + 283), f"Vorig jaar: #{previous}",
                          font=_font(49, False), fill="#DDDDDD")
                draw.text((x + 43, y + 347), trend, font=_font(52), fill=color)
            else:
                draw.text((x + 43, y + 298), "Nieuw / terug in lijst", font=_font(47), fill="#E8E8EB")
        if source != "live":
            label = "Volgens planning" if source == "planning" else "Geen actuele bron"
            draw.text((x + 43, y + h - 85), label, font=_font(49), fill="#FFD58A")

    # A two-line red title strip leaves enough space for long song names.
    x0, y0 = 700, HEIGHT - 310
    draw.rectangle((x0, y0, WIDTH, HEIGHT - 90), fill=RED)
    for text, yy, preferred in [(artist, y0 + 24, 77), (title, y0 + 108, 87)]:
        fitted, font = _fit(draw, str(text), WIDTH - x0 - 100, preferred)
        draw.text((x0 + 50, yy), fitted, font=font, fill="white")

    img.save(output_path, "JPEG", quality=94)
    return output_path
