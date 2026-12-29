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


def _soft_panel(img, x, y, w, h, *, lighter_top=0, opacity=0.35):
    # Blur the artwork only underneath the card, then apply a
    # translucent charcoal tint. The surrounding cover stays untouched.
    backdrop = img.crop((x, y, x + w, y + h)).filter(ImageFilter.GaussianBlur(10))
    tint = Image.new("RGB", (w, h), "#202127")
    panel = Image.blend(backdrop, tint, opacity)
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


_cover_cache = (None, None)


def _cached_cover(url):
    global _cover_cache
    if not isinstance(url,str) or not url.startswith("https://"):
        return None
    if _cover_cache[0] == url:
        return _cover_cache[1]
    try:
        response = requests.get(url, timeout=(4,10))
        response.raise_for_status()
        with Image.open(BytesIO(response.content)) as original:
            cover = original.convert("RGB")
            cover.thumbnail((3000, HEIGHT), Image.Resampling.LANCZOS)
            scale = min(HEIGHT / cover.height, 3000 / cover.width)
            cover = cover.resize((int(cover.width * scale), int(cover.height * scale)),
                                 Image.Resampling.LANCZOS)
        _cover_cache = (url, cover)
        return cover
    except Exception as exc:
        print(f"Cover unavailable: {type(exc).__name__}")
        return None


def _wrap(draw, text, width, font):
    lines, line = [], ""
    for word in str(text).split():
        next_line = (line + " " + word).strip()
        if line and draw.textlength(next_line,font=font) > width:
            lines.append(line)
            line = ""
        if draw.textlength(word,font=font) > width:
            # Very long URLs/words are not allowed to run into the cover.
            while word and draw.textlength(word+"…",font=font)>width:
                word=word[:-1]
            word += "…"
        line = (line + " " + word).strip()
    if line:
        lines.append(line)
    return lines


def _fit_plain(draw, text, width, size, minimum=20, bold=True):
    size=max(size,minimum)
    while size>minimum and draw.textlength(text,font=_font(size,bold))>width:
        size=max(minimum,size-2)
    font=_font(size,bold)
    if draw.textlength(text,font=font)>width:
        while text and draw.textlength(text+"…",font=font)>width:
            text=text[:-1]
        text+="…"
    return text,font


def _rich_left(img, rank, source, fact, next_artist, next_song):
    x,y,w=80,90,760
    draw=ImageDraw.Draw(img)
    has_next=bool(next_artist and next_song)
    fact=str(fact or "") if source!="unavailable" else ""
    if not (rank is not None or fact or has_next or source=="unavailable"):
        return
    base=265 if rank is not None else (124 if source=="unavailable" else 0)
    font_size=48
    while True:
        font=_font(font_size,False)
        lines=_wrap(draw,fact,w-86,font)
        pitch=font_size+14
        if len(lines)*pitch<=820 or font_size<=36:
            break
        font_size-=2
    if len(lines)*pitch>820:
        lines=lines[:820//pitch]
        lines[-1]=lines[-1].rstrip("…")+"…"
    rank_height=base+(len(lines)*pitch+38 if lines else 0)
    h=rank_height+(220 if has_next else 0)
    if not h:
        return
    _soft_panel(img,x,y,w,h, lighter_top=rank_height if rank is not None or fact else 0)
    draw=ImageDraw.Draw(img)
    if rank is not None:
        _panel_text(draw,(x+43,y+34),"TOP 2000",font=_font(66),fill="#E8E8EB")
        _panel_text(draw,(x+33,y+105),f"#{rank}",font=_font(148),fill="white")
    elif source=="unavailable":
        _panel_text(draw,(x+43,y+30),"Geen actuele bron",font=_font(46),fill="#FFD58A")
    for i,line in enumerate(lines):
        _panel_text(draw,(x+43,y+base+12+i*pitch),line,font=font,fill="#FFFFFF")
    if has_next:
        top=y+rank_height
        if rank_height:
            draw.line((x+43,top,x+w-43,top),fill="#B5B6BF",width=2)
        _panel_text(draw,(x+43,top+20),"Hierna gepland",font=_font(41,False),fill="#E6E6EB")
        a,af=_fit_plain(draw,str(next_artist),w-86,56,36)
        t,tf=_fit_plain(draw,str(next_song),w-86,53,34)
        _panel_text(draw,(x+43,top+75),a,font=af,fill="white")
        _panel_text(draw,(x+43,top+144),t,font=tf,fill="white")


def _hour_sidebar(img, heading, rows):
    # The 4k square cover ends at x=3000. Use the existing right café
    # margin; only exceptionally wide artwork can extend into this panel.
    x,y,w=3010,405,750
    available=1420
    row_h=min(128,(available-130)//len(rows))
    row_h=max(1,row_h)
    h=130+row_h*len(rows)
    _soft_panel(img,x,y,w,h,opacity=0.26)
    draw=ImageDraw.Draw(img)
    title,font=_fit_plain(draw,str(heading),w-60,48,25)
    _panel_text(draw,(x+30,y+22),title,font=font,fill="white")
    for i,(rank,artist,song,status) in enumerate(rows):
        yy=y+95+i*row_h
        if status in ("current", "played", "past"):
            tint, opacity, accent = {
                "current": ("#A81528", 0.54, "#FF596D"),
                "played": ("#085F39", 0.36, "#70FF9E"),
                "past": ("#704109", 0.26, "#FFD07B"),
            }[status]
            box=(x+16,yy,x+w-16,yy+row_h-3)
            region=img.crop(box)
            img.paste(Image.blend(region,Image.new("RGB",region.size,tint),opacity),(box[0],box[1]))
            draw=ImageDraw.Draw(img)
            draw.rounded_rectangle((x+15,yy+3,x+25,yy+row_h-6),radius=4,fill=accent)
        if i:
            draw.line((x+25,yy-2,x+w-25,yy-2),fill="#77777B",width=1)
        marker="✓ " if status=="played" else "▸ " if status=="current" else ""
        color="#ABFFC5" if status=="played" else "#FFE0A4" if status=="past" else "white"
        # Artist & position on the first line and title on the second.
        # Shrink for longer hours, never clip into the next row.
        size=min(47,max(19,(row_h-6)//2))
        a,af=_fit_plain(draw,f"{marker}{rank}  {artist}",w-62,size,min(24,size))
        t,tf=_fit_plain(draw,str(song),w-95,max(17,size-5),min(20,max(17,size-5)),False)
        _panel_text(draw,(x+30,yy+2),a,font=af,fill=color)
        _panel_text(draw,(x+55,yy+2+size),t,font=tf,fill=color)


def _news_view(img, heading, rows):
    x,y,w,h=230,300,3380,1510
    _soft_panel(img,x,y,w,h,opacity=0.32)
    draw=ImageDraw.Draw(img)
    title,font=_fit_plain(draw,str(heading or "Komend uur"),w-140,94,58)
    tw=draw.textlength(title,font=font)
    _panel_text(draw,(int(x+(w-tw)/2),y+46),title,font=font,fill="white")
    # Use two columns for a long hour and a generous table for a short one.
    if len(rows)>13:
        columns=2
    else:
        columns=1
    per_column=(len(rows)+columns-1)//columns if rows else 1
    col_w=(w-100)//columns
    row_h=min(190,(h-215)//max(1,per_column))
    for i,(rank,artist,song,status) in enumerate(rows):
        col=i//per_column
        ri=i%per_column
        xx=x+50+col*col_w
        yy=y+180+ri*row_h
        if ri:
            draw.line((xx+15,yy-10,xx+col_w-20,yy-10),fill="#87878A",width=2)
        size=min(68,max(25,row_h-20 if columns==1 else (row_h-10)//2))
        if columns==1:
            ar,af=_fit_plain(draw,str(artist),1030,size,32)
            so,sf=_fit_plain(draw,str(song),col_w-1340,size,32,False)
            _panel_text(draw,(xx+15,yy),f"#{rank}",font=_font(size),fill="#F3E2C7")
            _panel_text(draw,(xx+280,yy),ar,font=af,fill="white")
            _panel_text(draw,(xx+1330,yy),so,font=sf,fill="white")
        else:
            ar,af=_fit_plain(draw,f"#{rank}  {artist}",col_w-70,size,25)
            so,sf=_fit_plain(draw,str(song),col_w-110,max(24,size-7),22,False)
            _panel_text(draw,(xx+15,yy),ar,font=af,fill="white")
            _panel_text(draw,(xx+46,yy+size),so,font=sf,fill="#ECECEC")
    # Do not claim that a news segment is confirmed by the live source.
    _panel_text(draw,(WIDTH-630,HEIGHT-145),"Geplande volgorde",font=_font(39,False),fill="#EDEDED")


def create_now_playing_image(artist, title, cover_url, output_path=None,
                             rank=None, previous=None, movement=None, source="live",
                             next_artist=None, next_song=None, *, rich_layout=False, fact="",
                             hour_rows=(), hour_heading="", news=False, prepared_cover=None):
    output_path = output_path or DEFAULT_OUTPUT

    with Image.open(BACKGROUND_IMAGE) as original:
        img = ImageOps.fit(original.convert("RGB"), (WIDTH, HEIGHT), method=Image.Resampling.LANCZOS)

    if news:
        _news_view(img, hour_heading, hour_rows)
        _logo(img, NPO_RADIO2_LOGO, 320, WIDTH - 400, 80)
        _logo(img, TOP2000_LOGO, 600, 40, HEIGHT - 80, bottom=True)
        img.save(output_path, "JPEG", quality=94)
        return output_path

    # Keep the cover prominent. If none can be retrieved, show the current
    # track info on the café background instead of retaining the older track.
    cover = None
    if prepared_cover:
        try:
            with Image.open(prepared_cover) as original:
                cover = original.convert("RGB")
                scale = min(HEIGHT / cover.height, 3000 / cover.width)
                cover = cover.resize((int(cover.width * scale),int(cover.height * scale)),Image.Resampling.LANCZOS)
        except (OSError,ValueError):
            print("Prepared cover unavailable")
    elif cover_url:
        cover = _cached_cover(cover_url)
    if cover:
        if rich_layout and cover.width > 2160:
            # Panoramic covers still fit between the two side panels;
            # square album covers keep their original full height.
            cover = cover.copy()
            cover.thumbnail((2160, HEIGHT), Image.Resampling.LANCZOS)
        img.paste(cover, ((WIDTH - cover.width) // 2, (HEIGHT - cover.height) // 2))

    # Official logos remain in their familiar positions.
    _logo(img, NPO_RADIO2_LOGO, 320, WIDTH - 400, 80)
    _logo(img, TOP2000_LOGO, 600, 40, HEIGHT - 80, bottom=True)
    draw = ImageDraw.Draw(img)

    # Keep the familiar rank card, with softer translucent artwork
    # behind it and a compact preview of the next scheduled track.
    has_next = bool(next_artist and next_song)
    if rich_layout:
        _rich_left(img, rank, source, fact, next_artist, next_song)
        if hour_rows:
            _hour_sidebar(img, hour_heading, hour_rows)
        draw = ImageDraw.Draw(img)
    elif rank is not None or source == "unavailable" or has_next:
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
