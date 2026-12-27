"""Preserve the existing café/background art, with a clear chart information card."""
import os
from io import BytesIO

import requests
from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageFilter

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


def _soft_panel(img, x, y, w, h, *, lighter_top=0):
    # Blur the artwork only underneath the card, then apply a
    # translucent charcoal tint. The surrounding cover stays untouched.
    backdrop = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(10))
    tint = Image.new("RGB", (w, h), "#202127")
    panel = Image.blend(backdrop, tint, 0.35)
    # The upper café artwork is naturally darker than the background
    # behind the upcoming track. Reduce tint on the rank section only,
    # leaving the approved lower section and its blur unchanged.
    if lighter_top:
        top_box = (0, 0, w, min(lighter_top, h))
        panel.paste(Image.blend(backdrop.crop(top_box), tint.crop(top_box), 0.10), (0, 0))
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=35, fill=255)
    img.paste(panel, (x, y), mask)


def _panel_text(draw, xy, text, *, font, fill):
    # A narrow, dark edge keeps text readable on lighter cover art.
    draw.text(xy, text, font=font, fill=fill, stroke_width=3, stroke_fill="#202127")


def create_now_playing_image(artist, title, cover_url, output_path=None,
                             rank=None, previous=None, movement=None, source="live",
                             next_artist=None, next_song=None):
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

    # Keep the familiar rank card, with softer translucent artwork
    # behind it and a compact preview of the next scheduled track.
    has_next = bool(next_artist and next_song)
    if rank is not None or source == "unavailable" or has_next:
        x, y, w = 80, 90, 800
        rank_height = 423 if rank is not None else (124 if source == "unavailable" else 0)
        h = rank_height + (220 if has_next else 0)
        _soft_panel(img, x, y, w, h, lighter_top=rank_height if rank is not None else 0)
        draw = ImageDraw.Draw(img)
        if rank is not None:
            _panel_text(draw, (x + 43, y + 34), "TOP 2000", font=_font(66), fill="#E8E8EB")
            _panel_text(draw, (x + 33, y + 105), f"#{rank}", font=_font(148), fill="white")
            if previous:
                delta = previous - rank
                trend = f"+{delta} gestegen" if delta > 0 else f"{abs(delta)} gedaald" if delta < 0 else "Ongewijzigd"
                color = "#7EDBA0" if delta > 0 else "#FF9494" if delta < 0 else "#EEEEEE"
                _panel_text(draw, (x + 43, y + 283), f"Vorig jaar: #{previous}",
                          font=_font(49, False), fill="#F0F0F2")
                _panel_text(draw, (x + 43, y + 347), trend, font=_font(52), fill=color)
            else:
                _panel_text(draw, (x + 43, y + 298), "Nieuw / terug in lijst", font=_font(47), fill="#F0F0F2")
        elif source == "unavailable":
            _panel_text(draw, (x + 43, y + 30), "Geen actuele bron", font=_font(49), fill="#FFD58A")

        if has_next:
            top = y + rank_height
            if rank_height:
                draw.line((x + 43, top, x + w - 43, top), fill="#B5B6BF", width=2)
            _panel_text(draw, (x + 43, top + 20), "Hierna gepland", font=_font(41, False), fill="#E6E6EB")
            next_artist_text, afont = _fit(draw, str(next_artist), w - 86, 56, 38)
            _panel_text(draw, (x + 43, top + 75), next_artist_text, font=afont, fill="white")
            next_song_text, sfont = _fit(draw, str(next_song), w - 86, 53, 36)
            _panel_text(draw, (x + 43, top + 144), next_song_text, font=sfont, fill="white")

    # A two-line red title strip leaves enough space for long song names.
    x0, y0 = 700, HEIGHT - 310
    draw.rectangle((x0, y0, WIDTH, HEIGHT - 90), fill=RED)
    for text, yy, preferred in [(artist, y0 + 24, 77), (title, y0 + 108, 87)]:
        fitted, font = _fit(draw, str(text), WIDTH - x0 - 100, preferred)
        draw.text((x0 + 50, yy), fitted, font=font, fill="white")

    img.save(output_path, "JPEG", quality=94)
    return output_path
