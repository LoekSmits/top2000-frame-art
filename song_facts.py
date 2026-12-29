"""Non-blocking, conservative song information, with a persistent local cache.

Editorial stories are original Dutch paraphrases with sources. Automatic
fallback uses structured Wikidata/MusicBrainz metadata, never song lyrics.
"""
import itertools
import json
import logging
import os
import queue
import re
import threading
import time
from urllib.parse import urlsplit
from pathlib import Path
import requests
from now_playing import normalize, base_title, artist_key
from catalog import Catalog, CatalogUnavailable

log = logging.getLogger(__name__)
USER_AGENT = "Top2000FrameArt-Fotoveilig/1.2.11 (https://github.com/LoekSmits/top2000-frame-art)"
HEADERS = {"User-Agent": USER_AGENT, "Accept": "application/json"}
MAX_FACT = 360
SONG_TYPES = {"Q7366","Q134556","Q207628","Q114586269","Q2188189"}
NEGATIVE_TTL = 86400
ERROR_TTL = 120
LOOKUP_VERSION = 3
PROVIDER_ERRORS = (getattr(requests, 'RequestException', OSError), ValueError, TypeError, KeyError, RuntimeError)

class ProviderUnavailable(RuntimeError):
    pass
CACHE_PATH = "/data/top2000_facts_v1.json"
SEED = Path(__file__).with_name("facts_seed.json")

def identity(artist, song):
    artist_key = normalize(artist)
    # The official chart uses "en", while the live feed can use "&".
    if artist_key in {"acdaendemunnik", "acdademunnik"}:
        artist_key = "acdaendemunnik"
    return artist_key + "|" + normalize(base_title(song))

def editorial_identity(artist, song):
    return artist_key(artist) + "|" + normalize(base_title(song))

def names(entity):
    out = []
    for label in entity.get("labels", {}).values():
        out.append(label.get("value", ""))
    for aliases in entity.get("aliases", {}).values():
        out.extend(a.get("value", "") for a in aliases)
    return {normalize(x) for x in out if isinstance(x,str) and x}

def label(entity):
    labels = entity.get("labels", {})
    return next((labels[x]["value"] for x in ("nl","en") if x in labels), "")

def vals(entity, prop):
    out = []
    for claim in entity.get("claims", {}).get(prop, []):
        if claim.get("rank") == "deprecated":
            continue
        value = claim.get("mainsnak", {}).get("datavalue", {}).get("value")
        if value is not None:
            out.append(value)
    return out

def ids(entity, prop):
    return list(dict.fromkeys(v["id"] for v in vals(entity, prop) if isinstance(v,dict) and isinstance(v.get("id"),str)))

def join_names(values):
    return " en ".join(values) if len(values) <= 2 else ", ".join(values[:-1]) + " en " + values[-1]

def fact_text(sentences):
    result = ""
    for sentence in sentences:
        if len(result + " " + sentence) <= MAX_FACT:
            result = (result + " " + sentence).strip()
    return result

class Metadata:
    def __init__(self, catalog=None):
        self.catalog = catalog or Catalog()
        self.next_request = 0.0
        self.blocked_until = {}

    def request(self, url, params=None, html=False):
        # One worker, at most one network request per ~1.2 seconds, no
        # polling or retry loops. A request never blocks the TV cycle.
        host=urlsplit(url).netloc
        if self.blocked_until.get(host,0)>time.monotonic():
            raise ProviderUnavailable(f"{host}: cooldown")
        delay = self.next_request - time.monotonic()
        if delay > 0:
            time.sleep(delay)
        self.next_request = time.monotonic() + 1.2
        headers = {**HEADERS, "Accept": "text/html"} if html else HEADERS
        response = requests.get(url, params=params, headers=headers, timeout=(3,7),
                                allow_redirects=not html)
        if response.status_code in (429,503):
            try:
                retry=float(response.headers.get("Retry-After","300"))
            except ValueError:
                retry=300
            cooldown=max(300,min(1800,retry))
            self.blocked_until[host]=time.monotonic()+cooldown
            log.warning("Song information provider %s: HTTP %s, cooling down %.0fs",
                        host,response.status_code,cooldown)
            raise ProviderUnavailable(f"{host}: HTTP {response.status_code}")
        if html and response.status_code in (404,410):
            return None
        response.raise_for_status()
        if html and response.status_code != 200:
            raise ProviderUnavailable(f"{host}: HTTP {response.status_code}")
        return response

    def get(self, url, params):
        response=self.request(url,params)
        data=response.json()
        if not isinstance(data,dict) or data.get("error"):
            raise ValueError("Invalid metadata response")
        return data

    def entities(self, values):
        if not values:
            return {}
        response = self.get("https://www.wikidata.org/w/api.php",
                            {"action":"wbgetentities","ids":"|".join(values[:50]),
                             "props":"labels|aliases|claims","languages":"nl|en","format":"json"})
        return response.get("entities",{})

    def wikidata(self, artist, song):
        title = base_title(song)
        wanted_title, wanted_artist = normalize(title), normalize(artist)
        # Wikipedia search is used only to discover candidate Wikidata IDs;
        # we do not download article text or use unverified search snippets.
        for lang in ("nl", "en"):
            response = self.get(f"https://{lang}.wikipedia.org/w/api.php",
                                {"action":"query","generator":"search","gsrsearch":f'"{title}" "{artist}"',
                                 "gsrnamespace":0,"gsrlimit":5,"prop":"pageprops","ppprop":"wikibase_item",
                                 "format":"json"})
            candidates = list(dict.fromkeys(p.get("pageprops",{}).get("wikibase_item")
                               for p in response.get("query",{}).get("pages",{}).values()
                               if p.get("pageprops",{}).get("wikibase_item")))
            entities = self.entities(candidates)
            matches = {qid:e for qid,e in entities.items() if wanted_title in names(e) and
                       ids(e,"P175") and SONG_TYPES.intersection(ids(e,"P31"))}
            if not matches:
                continue
            people_ids = list(dict.fromkeys(p for e in matches.values()
                                   for prop in ("P175","P166","P144","P86","P676","P162")
                                   for p in ids(e,prop)))
            related = self.entities(people_ids)
            found = []
            for qid,e in matches.items():
                performers = ids(e,"P175")
                # Exact recording artist identity is mandatory. Never use an
                # unrelated track or an artist biography as song information.
                performer_labels = [label(related.get(p,{})) for p in performers]
                if len(performers) == 1:
                    if wanted_artist not in names(related.get(performers[0],{})):
                        continue
                elif wanted_artist != normalize(" & ".join(performer_labels)):
                    continue
                def getlabels(prop):
                    return [label(related.get(p,{})) for p in ids(e,prop) if label(related.get(p,{}))]
                sentences = []
                for prop, template in (
                    ("P144","Het nummer is gebaseerd op {}."),
                    ("P166","Het nummer kreeg een onderscheiding: {}."),
                    ("P86","De muziek werd geschreven door {}."),
                    ("P676","De tekst werd geschreven door {}."),
                    ("P162","De productie werd verzorgd door {}.")):
                    labels = getlabels(prop)
                    if labels and len(labels)<=4:
                        sentences.append(template.format(join_names(labels)))
                years = {v["time"][1:5] for v in vals(e,"P577") if isinstance(v,dict)
                         and re.match(r"^\+\d{4}-",str(v.get("time",""))) and v.get("precision",0)>=9}
                if len(years)==1:
                    sentences.append(f"Het nummer verscheen in {next(iter(years))}.")
                text = fact_text(sentences[:3])
                if text:
                    found.append((text, f"https://www.wikidata.org/wiki/{qid}"))
            if len(found)==1:
                return found[0]
            if len(found)>1:
                return None # Ambiguous item; don't pick one at random.
        return None

    def musicbrainz(self, artist, song):
        def quote(s):
            return '"' + re.sub(r'([\\"])',r'\\\1',s) + '"'
        title = base_title(song)
        response = self.get("https://musicbrainz.org/ws/2/recording",
                            {"query":f"recording:{quote(title)} AND artist:{quote(artist)}",
                             "fmt":"json","limit":15})
        matches=[]
        for r in response.get("recordings",[]):
            if int(r.get("score",0))<90 or normalize(r.get("title","")) != normalize(title):
                continue
            credit = "".join(c.get("name",c.get("artist",{}).get("name",""))+c.get("joinphrase","")
                             for c in r.get("artist-credit",[]))
            if normalize(credit)!=normalize(artist):
                continue
            date=r.get("first-release-date","")
            if re.match(r"^\d{4}(?:-|$)",date):
                matches.append((date,r))
        if not matches:
            return None
        matches.sort(key=lambda t:t[0])
        date,r = matches[0]
        if len({x[0][:4] for x in matches})>1 and len(matches)>1:
            # Multiple versions: the earliest known matching recording is
            # safe to describe, but not the exact version heard on radio.
            return None
        albums=[]
        for rel in r.get("releases",[]):
            group=rel.get("release-group",{})
            if group.get("primary-type")=="Album" and not group.get("secondary-types") and rel.get("status")=="Official":
                if rel.get("date","")[:4]==date[:4]:
                    albums.append(group.get("title",rel.get("title","")))
        if len(matches)==1 and len(set(albums))==1 and albums[0]:
            sentence=f"Dit nummer verscheen in {date[:4]} op het album {albums[0]}."
        else:
            sentence=f"De vroegste uitgave van deze opname dateert uit {date[:4]}."
        if len(sentence)<=MAX_FACT and r.get("id"):
            return sentence, "https://musicbrainz.org/recording/"+r["id"]
        return None

    def npo(self, artist, song, detail_url):
        record=self.catalog.get(artist,song,detail_url)
        return (record.fact,record.url) if record and record.fact else None

    def lookup(self, artist, song, detail_url=None):
        # A failed source never prevents independent alternatives being tried.
        providers=[("NPO",lambda: self.npo(artist,song,detail_url))]
        providers.extend((("Wikidata",lambda: self.wikidata(artist,song)),
                          ("MusicBrainz",lambda: self.musicbrainz(artist,song))))
        failures=[]
        for name,fetch in providers:
            try:
                result=fetch()
                if result:
                    return result
            except PROVIDER_ERRORS as exc:
                reason=str(exc) if isinstance(exc,(ProviderUnavailable,CatalogUnavailable)) else type(exc).__name__
                failures.append(f"{name}: {reason}")
                log.debug("Song information failed: %s - %s (%s)",artist,song,failures[-1])
        if failures:
            # Don't cache a temporary outage as a definitive 24-hour miss.
            raise ProviderUnavailable("; ".join(failures))
        return None

class FactCache:
    def __init__(self, path=CACHE_PATH, metadata=None, start_worker=True):
        self.path=Path(path)
        self.metadata=metadata or Metadata()
        self.lock=threading.Lock()
        self.pending={}
        self.inflight=set()
        self.sequence=itertools.count()
        self.jobs=queue.PriorityQueue(maxsize=60)
        self.entries={}
        try:
            data=json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data,dict):
                self.entries={k:v for k,v in data.items() if isinstance(v,dict) and
                              isinstance(v.get("retry",0),(int,float)) and
                              isinstance(v.get("text",""),str) and
                              (v.get("text") or v.get("lookup_version")==LOOKUP_VERSION)}
        except (OSError,ValueError):
            pass
        self.seed={}
        self.seed_aliases={}
        try:
            for row in json.loads(SEED.read_text(encoding="utf-8")):
                if not (isinstance(row.get("artist"),str) and row["artist"].strip()
                        and isinstance(row.get("song"),str) and row["song"].strip()
                        and isinstance(row.get("text"),str) and 0<len(row["text"])<=MAX_FACT
                        and isinstance(row.get("source"),str) and row["source"].startswith("https://")):
                    continue
                key=identity(row["artist"],row["song"])
                alias=editorial_identity(row["artist"],row["song"])
                self.seed[key]=row
                if alias not in self.seed_aliases:
                    self.seed_aliases[alias]=row
                elif self.seed_aliases[alias]!=row:
                    # An ambiguous alias cannot select a story at random.
                    self.seed_aliases[alias]=None
            log.info("Local editorial story bank: %d tracks",len(self.seed))
        except (OSError,ValueError,KeyError,TypeError):
            log.warning("Editorial fact bank unavailable")
        if start_worker:
            threading.Thread(target=self.worker,name="song-facts",daemon=True).start()

    def _local(self, artist, song):
        return self.seed.get(identity(artist,song)) or self.seed_aliases.get(editorial_identity(artist,song))

    def quality(self, artist, song):
        """Report provenance, not a subjective guarantee of story quality."""
        with self.lock:
            if self._local(artist,song):
                return "editorial"
            row=self.entries.get(identity(artist,song),{})
            if not row.get("text"):
                return "missing"
            host=urlsplit(row.get("source") or "").hostname or ""
            return "npo" if host=="www.nporadio2.nl" or host=="nporadio2.nl" else "metadata"

    def get(self, artist, song):
        key=identity(artist,song)
        with self.lock:
            row=self._local(artist,song) or self.entries.get(key,{})
            text=row.get("text","")
            return text if isinstance(text,str) and 0<len(text)<=MAX_FACT else ""

    def source(self, artist, song):
        key=identity(artist,song)
        with self.lock:
            return (self._local(artist,song) or self.entries.get(key,{ })).get("source","")

    def schedule(self, artist, song, priority=1, detail_url=None):
        if not artist or not song:
            return
        key=identity(artist,song)
        with self.lock:
            saved=self.entries.get(key,{})
            if self._local(artist,song) or key in self.inflight or saved.get("text") or saved.get("retry",0)>time.time():
                return
            pending=self.pending.get(key)
            if pending is not None and pending[0]<=priority:
                return
            ticket=(priority,next(self.sequence))
            try:
                self.jobs.put_nowait((*ticket,key,artist,song,detail_url))
                self.pending[key]=ticket
            except queue.Full:
                pass

    def save(self):
        try:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix(".tmp")
            temp.write_text(json.dumps(self.entries,ensure_ascii=False),encoding="utf-8")
            os.replace(temp,self.path)
        except OSError as exc:
            log.warning("Fact cache could not be saved (%s)",type(exc).__name__)

    def worker(self):
        while True:
            priority,sequence,key,artist,song,detail_url=self.jobs.get()
            try:
                with self.lock:
                    if self.pending.get(key)!=(priority,sequence):
                        continue
                    self.pending.pop(key)
                    self.inflight.add(key)
                try:
                    result=self.metadata.lookup(artist,song,detail_url=detail_url)
                    row={"text":result[0],"source":result[1]} if result else {"retry":time.time()+NEGATIVE_TTL,"lookup_version":LOOKUP_VERSION}
                    if result:
                        log.info("Song information cached: %s - %s (%s)",artist,song,result[1])
                    else:
                        log.info("No verified song information: %s - %s",artist,song)
                except Exception as exc:
                    row={"retry":time.time()+ERROR_TTL,"lookup_version":LOOKUP_VERSION}
                    reason=str(exc) if isinstance(exc,(ProviderUnavailable,CatalogUnavailable)) else type(exc).__name__
                    log.warning("Song information temporarily unavailable: %s - %s (%s)",artist,song,reason)
                with self.lock:
                    self.entries[key]=row
                    self.inflight.discard(key)
                # Disk IO is only done by the worker, not by the renderer.
                self.save()
            finally:
                self.jobs.task_done()
