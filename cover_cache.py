"""Prepare and store small, verified picture files locally, never on the TV."""
import hashlib
import itertools
import logging
import os
import queue
import threading
import time
from io import BytesIO
from pathlib import Path
import requests
from PIL import Image
from catalog import image_url
from now_playing import artist_key, base_title, normalize
from track_cover import get_track_cover

log=logging.getLogger(__name__)
MAX_BYTES=8*1024*1024
MAX_FILES=128

def cover_key(artist,song):
    key=artist_key(artist)+"|"+normalize(base_title(song))
    return hashlib.sha256(key.encode()).hexdigest()

def download(url):
    url=image_url(url)
    if not url:
        return None
    with requests.get(url, timeout=(3,7), stream=True, allow_redirects=False) as response:
        if response.status_code!=200 or not response.headers.get("Content-Type","").lower().startswith("image/"):
            return None
        data=bytearray()
        for block in response.iter_content(65536):
            data.extend(block)
            if len(data)>MAX_BYTES:
                return None
        with Image.open(BytesIO(data)) as original:
            if min(original.size)<50 or original.width*original.height>16_000_000:
                return None
            cover=original.convert("RGB")
            cover.thumbnail((1600,1600),Image.Resampling.LANCZOS)
            buffer=BytesIO()
            cover.save(buffer,"JPEG",quality=92)
            return buffer.getvalue()

class CoverCache:
    def __init__(self,catalog,directory="/data/top2000_covers_v1",start_worker=True):
        self.catalog=catalog
        self.directory=Path(directory)
        self.lock=threading.Lock()
        self.pending={}
        self.inflight=set()
        self.retry={}
        self.sequence=itertools.count()
        self.jobs=queue.PriorityQueue(maxsize=60)
        if start_worker:
            threading.Thread(target=self.worker,name="cover-prefetch",daemon=True).start()

    def get(self,artist,song):
        if not artist or not song:
            return None
        path=self.directory/(cover_key(artist,song)+".jpg")
        return path if path.is_file() else None

    def schedule(self,artist,song,cover_url=None,detail_url=None,priority=1):
        if not artist or not song or self.get(artist,song):
            return
        key=cover_key(artist,song)
        with self.lock:
            retry_at,previous_url=self.retry.get(key,(0,None))
            if key in self.inflight or (retry_at>time.monotonic() and (not cover_url or cover_url==previous_url)):
                return
            previous=self.pending.get(key)
            if previous is not None and previous[0]<=priority:
                return
            ticket=(priority,next(self.sequence))
            try:
                self.jobs.put_nowait((*ticket,key,artist,song,cover_url,detail_url))
                self.pending[key]=ticket
            except queue.Full:
                pass

    def resolve(self,artist,song,url,detail):
        def attempt(candidate):
            try:
                return download(candidate)
            except Exception as exc:
                log.debug("Cover retrieval failed (%s)",type(exc).__name__)
                return None
        data=attempt(url)
        if data:
            return data,"NPO feed/chart"
        try:
            record=self.catalog.get(artist,song,detail)
            if record and record.cover!=url:
                data=attempt(record.cover)
                if data:
                    return data,"NPO catalog"
        except Exception as exc:
            log.debug("Cover catalog unavailable (%s)",type(exc).__name__)
        data=attempt(get_track_cover(artist,song))
        return (data,"Last.fm") if data else (None,None)

    def store(self,key,data):
        self.directory.mkdir(parents=True,exist_ok=True)
        path=self.directory/(key+".jpg")
        tmp=path.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp,path)
        # Only prune our own 64-hex-named cache files, never user photos.
        files=[p for p in self.directory.glob("*.jpg") if len(p.stem)==64 and all(c in "0123456789abcdef" for c in p.stem)]
        files.sort(key=lambda p:p.stat().st_mtime,reverse=True)
        for old in files[MAX_FILES:]:
            old.unlink(missing_ok=True)

    def worker(self):
        while True:
            priority,seq,key,artist,song,url,detail=self.jobs.get()
            try:
                with self.lock:
                    if self.pending.get(key)!=(priority,seq):
                        continue
                    self.pending.pop(key)
                    self.inflight.add(key)
                try:
                    if not self.get(artist,song):
                        data,source=self.resolve(artist,song,url,detail)
                        if data:
                            self.store(key,data)
                            log.info("Cover cached: %s - %s (%s)",artist,song,source)
                        else:
                            log.warning("Cover unavailable: %s - %s; will retry",artist,song)
                except Exception as exc:
                    log.warning("Cover preparation failed: %s - %s (%s)",artist,song,type(exc).__name__)
                finally:
                    with self.lock:
                        self.inflight.discard(key)
                        self.retry[key]=(time.monotonic()+120,url)
                        if len(self.retry)>500:
                            self.retry.pop(next(iter(self.retry)))
            finally:
                self.jobs.task_done()
                time.sleep(.5)
