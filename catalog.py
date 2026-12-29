"""Public NPO track search and shared, conservative metadata resolution.
The observed search page is /zoeken/<query>?filterType=Track; only its
number links and exact track headings are accepted. No music is requested.
"""
from dataclasses import dataclass
from html.parser import HTMLParser
from urllib.parse import quote, urlsplit
import logging
import re
import threading
import time
import requests
from now_playing import artist_key, base_title, normalize, same_track
from npo_facts import NPO, validated_url, verified_page, extract_fact

log = logging.getLogger(__name__)
USER_AGENT="Top2000FrameArt-Fotoveilig/1.2.12 (https://github.com/LoekSmits/top2000-frame-art)"
MAX_HTML=2_000_000
IMAGE_HOSTS={"npo-artistdb.b-cdn.net","i.scdn.co","cms-assets.nporadio.nl",
             "lastfm.freetls.fastly.net","lastfm-img2.akamaized.net"}
PLACEHOLDER="2a96cbd8b46e442fc41c2b86b821562f"


def image_url(value):
    if not isinstance(value,str):
        return None
    try:
        u=urlsplit(value)
        if u.scheme != "https" or not (u.hostname in IMAGE_HOSTS or (u.hostname or "").endswith((".npo.nl",".nporadio.nl",".nporadio2.nl"))) or u.username or u.password or u.port not in (443,None):
            return None
        if not u.path or PLACEHOLDER in u.path.lower() or u.path.lower().endswith((".mp3",".aac",".m4a",".mp4",".wav",".flac",".ogg",".m3u8")):
            return None
        return value
    except ValueError:
        return None


class CatalogUnavailable(RuntimeError):
    pass


@dataclass(frozen=True)
class Record:
    url: str
    cover: str | None
    fact: str | None


class SearchResults(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.main=0
        self.link=None
        self.parts=[]
        self.paragraph=None
        self.results=[]

    def handle_starttag(self,tag,attrs):
        if tag=="main":
            self.main+=1
        if not self.main:
            return
        if tag=="a":
            href=dict(attrs).get("href","")
            self.link=href if validated_url(href) else None
            self.parts=[]
        elif tag=="p" and self.link:
            self.paragraph=[]

    def handle_data(self,data):
        if self.paragraph is not None:
            self.paragraph.append(data)

    def handle_endtag(self,tag):
        if tag=="p" and self.paragraph is not None:
            self.parts.append(" ".join("".join(self.paragraph).split()))
            self.paragraph=None
        elif tag=="a" and self.link:
            if len(self.parts)>=2 and self.parts[0]=="Track":
                self.results.append((self.link,self.parts[1]))
            self.link=None
            self.paragraph=None
        elif tag=="main":
            self.main=max(0,self.main-1)


def search_match(html,artist,song):
    parser=SearchResults()
    parser.feed(html)
    matches=set()
    for path,title in parser.results:
        pair=title.rsplit(" - ",1)
        if len(pair)==2 and same_track(artist,song,pair[1],pair[0]):
            matches.add(path)
    return next(iter(matches)) if len(matches)==1 else None


class Catalog:
    def __init__(self):
        # Shared between the cover and facts background workers. Only these
        # workers call get(); no network waits ever enter TV polling.
        self.lock=threading.Lock()
        self.memo={}
        self.next_request=0
        self.blocked_until=0

    def html(self,url):
        if time.monotonic()<self.blocked_until:
            raise CatalogUnavailable("NPO catalog cooling down")
        delay=self.next_request-time.monotonic()
        if delay>0:
            time.sleep(delay)
        self.next_request=time.monotonic()+1.2
        try:
            response=requests.get(url,headers={"User-Agent":USER_AGENT,"Accept":"text/html"},
                                  timeout=(3,6),allow_redirects=False)
            if response.status_code in (429,503):
                try:
                    seconds=float(response.headers.get("Retry-After","300"))
                except (TypeError,ValueError):
                    seconds=300
                self.blocked_until=time.monotonic()+max(300,min(1800,seconds))
                raise CatalogUnavailable(f"NPO catalog HTTP {response.status_code}")
            if response.status_code in (404,410):
                return None
            response.raise_for_status()
            if response.status_code!=200:
                raise CatalogUnavailable(f"NPO catalog HTTP {response.status_code}")
            if "text/html" not in response.headers.get("Content-Type","").lower() or len(response.content)>MAX_HTML:
                raise CatalogUnavailable("Invalid NPO catalog response")
            return response.content.decode("utf-8",errors="replace")
        except CatalogUnavailable:
            raise
        except Exception as exc:
            raise CatalogUnavailable(f"NPO catalog {type(exc).__name__}") from exc

    def read(self,artist,song,path):
        url=validated_url(path)
        if not url:
            return None
        html=self.html(url)
        if not html:
            return None
        page=verified_page(html,artist,song)
        if not page:
            return None
        covers={image_url(src) for alt,src in page.images if normalize(base_title(alt))==normalize(base_title(song)) and image_url(src)}
        cover=next(iter(covers)) if len(covers)==1 else None
        return Record(url,cover,extract_fact(html,artist,song))

    def get(self,artist,song,detail_url=None):
        key=(artist_key(artist),normalize(base_title(song)))
        with self.lock:
            saved=self.memo.get(key)
            if saved and saved[0]>time.monotonic() :
                return saved[1]
            record=self.read(artist,song,detail_url) if validated_url(detail_url) else None
            if record is None:
                # The actual search UI has a /zoeken/ path and Track filter.
                # Prefer "&" for the Dutch duo catalogue spelling.
                query=re.sub(r"\ben\b","&",artist,flags=re.I)+" "+base_title(song)
                search=self.html(NPO+"/zoeken/"+quote(query,safe="") +"?filterType=Track")
                path=search_match(search or "",artist,song)
                if path and path!=detail_url:
                    record=self.read(artist,song,path)
            self.memo[key]=(time.monotonic()+(86400 if record else 900),record)
            if len(self.memo)>300:
                self.memo.pop(next(iter(self.memo)))
            return record
