"""Conservative extraction of short, attributed track facts from NPO.
Never read media, lyrics, artist biographies, scripts or unrelated pages.
"""
from html.parser import HTMLParser
import re
from now_playing import normalize, base_title, same_track

NPO = "https://www.nporadio2.nl"
PATH = re.compile(r"/muziek/nummers/[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}/[a-zA-Z0-9_-]+")
PARAGRAPH = "MainContentParagraph__StyledParagraph"
WRAPPER = "TrackDetailPage__ArtistPageGridWrapper"
VOID = set("area base br col embed hr img input link meta param source track wbr".split())


def validated_url(path):
    return NPO + path if isinstance(path, str) and PATH.fullmatch(path) else None


class TrackPage(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.heading = []
        self.paragraphs = []
        self.images = []

    def handle_starttag(self, tag, attrs):
        if tag == "img":
            at = dict(attrs)
            if any(WRAPPER in frame[1] or frame[0] == "main" for frame in self.stack):
                self.images.append((at.get("alt", ""), at.get("src","")))
        if tag in VOID:
            if tag == "br" and self.stack and self.stack[-1][2] is not None:
                self.stack[-1][2].append(" ")
            return
        classes = dict(attrs).get("class", "") or ""
        inside = any(WRAPPER in frame[1] for frame in self.stack)
        capture = self.stack[-1][2] if self.stack else None
        if tag in ("script", "style", "noscript", "svg", "iframe"):
            capture = None
        elif tag == "h1":
            capture = self.heading
        elif inside and PARAGRAPH in classes:
            capture = []
            self.paragraphs.append(capture)
        self.stack.append((tag, classes, capture))

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack)-1, -1, -1):
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.stack and self.stack[-1][2] is not None:
            self.stack[-1][2].append(data)


# A single short factual quotation (at most 20 words, never lyrics).
# No quoted passages, rankings, personal quotations, or arbitrary descriptions.
FACTUAL = re.compile(r"\b(?:opgenom\w*|opname\w*|uitgebracht|verscheen|verschijnt|schreef|geschreven|compon\w*|producer\w*|geproduceerd|studio\w*|geïnspireerd|inspiratie|ontstond|ontstaan|cover|videoclip|film\w*|single|album|geschreven|instrument\w*|televisie\w*|muzikant\w*|samenwerk\w*)\b", re.I)
STORY = re.compile(r"\b(?:geïnspireerd|inspiratie|ontstond|ontstaan|film\w*|videoclip|studio\w*|cover|televisie\w*|samenwerk\w*)\b", re.I)
EXCLUDE = re.compile(r"\b(?:songtekst\w*|lyrics?|refrein\w*|couplet\w*|zingt|gezongen|woorden|tekst|zinnetje|zegt|vertelt|quote|top\s*2000|nummer\s*1|hitlijst|notering\w*|positie\w*|plaats\w*|gestegen|gedaald|luister|bekijk|klik|cookies)\b", re.I)

def verified_page(html, artist, song):
    page = TrackPage()
    page.feed(html)
    heading = " ".join("".join(page.heading).split())
    # NPO H1 contains title followed by artist; allow only known version suffixes.
    parts = heading.rsplit(" - ", 1)
    if len(parts) != 2 or not same_track(artist,song,parts[1],parts[0]):
        return None
    return page


def extract_fact(html, artist, song):
    page=verified_page(html,artist,song)
    if not page:
        return None
    options = []
    for paragraph in page.paragraphs:
        prose = " ".join("".join(paragraph).split())
        for sentence in re.split(r"(?<=[.!?])\s+", prose):
            # Reject quotes except apostrophes inside words, and whole lyrics-like
            # or context-dependent passages. Return only complete Dutch sentences.
            if not (8 <= len(sentence.split()) <= 20 and len(sentence) <= 165 and sentence.endswith(".")
                    and re.match(r"[A-ZÀ-Þ]", sentence) and FACTUAL.search(sentence)
                    and not EXCLUDE.search(sentence)
                    and not re.search(r'["“”„«»‘’]|(?<!\w)\'|\'(?!\w)|[:;!?]', sentence)
                    and not re.match(r"^(?:Hij|Zij|Ze|Hetzelfde|Daarna|Hierdoor|Ook|Daarom|Vervolgens)\b", sentence)):
                continue
            options.append(sentence)
    if not options:
        return None
    sentence = max(options, key=lambda x: (bool(STORY.search(x)), -len(x)))
    return "“" + sentence + "” — NPO Radio 2"
