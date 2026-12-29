"""NPO live metadata with the official Top 2000 chart as a labelled fallback."""
import logging
import re
import time
import unicodedata
from bisect import bisect_right
from datetime import datetime, timedelta, timezone

import requests

log = logging.getLogger(__name__)
# The Top 2000 is broadcast in December, when the Netherlands has CET.
CET = timezone(timedelta(hours=1))
HTTP_TIMEOUT = (4, 10)
LIVE_GRACE = timedelta(seconds=0)
CHART_REFRESH = 1800
CHART_RETRY = 120
API_BASE = "https://www.nporadio2.nl/api/charts/npo-radio-2-top-2000-van-"
REST_API = "https://www.nporadio2.nl/api/tracks"
REST_INTERVAL = 15
NO_CACHE = {"Cache-Control": "no-cache", "Pragma": "no-cache"}


class NowPlaying:
    def __init__(self, id, song, artist, from_time, until, cover_url=None,
                 source="live", rank=None, previous=None, movement=None,
                 next_artist=None, next_song=None):
        self.id = id
        self.song = song
        self.artist = artist
        self.from_time = from_time
        self.until = until
        self.cover_url = cover_url
        self.source = source
        self.rank = rank
        self.previous = previous
        self.movement = movement
        self.next_artist = next_artist
        self.next_song = next_song
        self.provider = "graphql" if source == "live" else source

    def __str__(self):
        rank = f" #{self.rank}" if self.rank else ""
        return f"[{self.source}]{rank} {self.artist} - {self.song} ({self.from_time} to {self.until})"

    @property
    def display_key(self):
        # Re-render if we switch from scheduled to verified live, but do not
        # upload a new image simply because a provider changed its identifier.
        return (self.source, self.rank, self.artist, self.song, self.previous, self.movement,
                self.next_artist, self.next_song)


def parse_time(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("Timestamp has no timezone")
    return dt


def is_fresh(track, now):
    if not track or not track.artist or not track.song:
        return False
    try:
        start, end = parse_time(track.from_time), parse_time(track.until)
        return start < end and start <= now < end + LIVE_GRACE
    except (TypeError, ValueError, AttributeError):
        return False


def fetch_live(channel="npo-radio-2"):
    url = f"https://ios-luister.api.nporadio.nl/graphql?_={int(time.time() * 1000)}"
    body = {
        "extensions": {"clientLibrary": {"name": "apollo-ios", "version": "1.23.0"}},
        "operationName": "GetNowPlaying",
        "query": "query GetNowPlaying($channel: String!) { result: radio_track_plays( channel: $channel order_by: \"from\" order_direction: \"desc\" limit: 1 ) { __typename playingTrack: data { __typename id from until song artist track: radio_tracks { __typename cover_url(size: MEDIUM) } } } }",
        "variables": {"channel": channel},
    }
    response = requests.post(url, headers={"Content-Type": "application/json", **NO_CACHE},
                             json=body, timeout=(3,5))
    response.raise_for_status()
    payload = response.json()
    track = payload["data"]["result"]["playingTrack"][0]
    cover = (track.get("track") or {}).get("cover_url")
    if cover:
        cover = cover.replace("&width=250&height=250", "")
    return NowPlaying(track["id"], track["song"], track["artist"],
                      track["from"], track["until"], cover)


def normalize(text):
    text = unicodedata.normalize("NFKD", text.casefold())
    return "".join(ch for ch in text if ch.isalnum())


def artist_key(text):
    # Preserve all words; only normalize explicit conjunction spellings.
    text = re.sub(r"\s*&\s*", " en ", text.casefold())
    text = re.sub(r"\band\b", "en", text)
    return normalize(text)


def same_track(artist, song, other_artist, other_song):
    return artist_key(artist) == artist_key(other_artist) and normalize(base_title(song)) == normalize(base_title(other_song))


def base_title(text):
    # Only remove unambiguous version suffixes, not arbitrary title words.
    return re.sub(r"\s*\((?:albumversie|singleversie|radio edit|album version|single version)\)\s*$",
                  "", text, flags=re.IGNORECASE)


def active_edition(now):
    local = now.astimezone(CET)
    return local.year if local.month == 12 and 25 <= local.day <= 31 else None


class Chart:
    def __init__(self, year, payload):
        if not str(payload.get("chartDate", "")).startswith(f"{year}-12-25"):
            raise ValueError("Wrong chart edition")
        self.year = year
        rows = []
        detail_urls = {}
        for entry in payload["positions"]:
            pos, track = entry["position"], entry["track"]
            start = parse_time(entry["broadcastTime"]).astimezone(CET)
            if active_edition(start) != year:
                raise ValueError("Chart contains a time outside its edition")
            rank = pos["current"]
            if type(rank) != int or not 1 <= rank <= 2000:
                raise ValueError("Invalid rank")
            artist, song = track["artist"], track["title"]
            if not isinstance(artist, str) or not isinstance(song, str) or not artist.strip() or not song.strip():
                raise ValueError("Invalid artist or title")
            previous = pos.get("previous")
            previous = previous if type(previous) == int and previous > 0 else None
            cover = track.get("coverUrl")
            detail = track.get("detailUrl")
            if isinstance(detail, str) and re.fullmatch(r"/muziek/nummers/[0-9a-fA-F-]{36}/[a-zA-Z0-9_-]+", detail):
                detail_urls[rank] = detail
            rows.append((start, rank, artist, song, previous, pos.get("type"), cover))
        rows.sort(key=lambda row: row[0])
        if len(rows) != 2000 or {row[1] for row in rows} != set(range(1, 2001)):
            raise ValueError("Incomplete or duplicate chart")
        if any(a[0] >= b[0] for a, b in zip(rows, rows[1:])):
            raise ValueError("Ambiguous broadcast times")
        self.rows = rows
        self.detail_urls = detail_urls
        self.starts = [row[0] for row in rows]

    def _track(self, index):
        start, rank, artist, song, previous, movement, cover = self.rows[index]
        # The next planned start is an estimate, not the actual song end.
        end = self.starts[index + 1] if index + 1 < len(self.starts) else datetime(self.year + 1, 1, 1, tzinfo=CET)
        following = self.rows[index + 1] if index + 1 < len(self.rows) else None
        return NowPlaying(f"chart-{self.year}-{rank}", song, artist,
                          start.isoformat(), end.isoformat(), cover,
                          "planning", rank, previous, movement,
                          next_artist=following[2] if following else None,
                          next_song=following[3] if following else None)

    def next_after(self, now):
        """First still-scheduled song, including during an hourly news gap."""
        if active_edition(now) != self.year:
            return None, None
        index = bisect_right(self.starts, now)
        if index >= len(self.rows):
            return None, None
        return self.rows[index][2], self.rows[index][3]

    def at(self, now):
        if active_edition(now) != self.year:
            return None
        index = bisect_right(self.starts, now) - 1
        if index < 0:
            return None
        start = self.starts[index]
        # The hourly news and other breaks are not music. When a planned
        # interval crosses an hour boundary, do not claim the old track is
        # still playing during that gap; wait for the next planned start.
        local = now.astimezone(CET)
        if start.replace(minute=0, second=0, microsecond=0) != local.replace(minute=0, second=0, microsecond=0):
            return None
        # Never stretch a scheduled song indefinitely when the data has a gap.
        if now - start > timedelta(minutes=20):
            return None
        return self._track(index)

    def match(self, live, now):
        # Prefer exact normalized artist/title. A conservative match allows
        # the chart to say "(Albumversie)" while the live feed omits it.
        artist, title = artist_key(live.artist), normalize(live.song)
        hits = [i for i, row in enumerate(self.rows)
                if artist_key(row[2]) == artist and normalize(row[3]) == title]
        if not hits:
            title = normalize(base_title(live.song))
            hits = [i for i, row in enumerate(self.rows)
                    if artist_key(row[2]) == artist and normalize(base_title(row[3])) == title]
        # Avoid ambiguous artist/title combinations and irrelevant repeats.
        hits = [i for i in hits if abs(self.starts[i] - now) <= timedelta(minutes=30)]
        return self._track(hits[0]) if len(hits) == 1 else None


def parse_rest(payload, now, chart):
    # The NPO website API reports local (timezone-less) timestamps. In
    # December the Dutch Top 2000 runs in CET. Do not interpret it as UTC.
    if not chart or active_edition(now) != chart.year:
        return None
    valid = []
    ranks = {row[1]: row for row in chart.rows}
    for item in payload.get("data", []):
        try:
            title = item["title"]
            m = re.fullmatch(r"#(\d{1,4}):\s*(.+)", title)
            if not m:
                continue
            rank, song = int(m[1]), m[2]
            row = ranks.get(rank)
            artist = item["artist"]
            if not row or not same_track(artist, song, row[2], row[3]):
                continue
            def timestamp(value):
                parsed = datetime.fromisoformat(value.replace("Z","+00:00"))
                return parsed if parsed.tzinfo else parsed.replace(tzinfo=CET)
            start, end = timestamp(item["startdatetime"]), timestamp(item["enddatetime"])
            if not start <= now < end or end-start > timedelta(minutes=25) or abs(start-row[0])>timedelta(minutes=30):
                continue
            live = NowPlaying(f"rest-{rank}-{start.isoformat()}", row[3], row[2], start.isoformat(), end.isoformat(),
                              item.get("image_url_400x400") or item.get("image_url_200x200"))
            live.provider = "npo-tracks"
            valid.append(live)
        except (TypeError, ValueError, KeyError, AttributeError):
            continue
    return max(valid, key=lambda x:parse_time(x.from_time), default=None)


def fetch_rest(now, chart):
    # Only public metadata, never play or access a stream or preview URL.
    response = requests.get(REST_API, headers=NO_CACHE, timeout=(3,5))
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload,dict) or not isinstance(payload.get("data"),list):
        raise ValueError("Invalid NPO tracks payload")
    return parse_rest(payload, now, chart)


def next_poll_interval(result, now, interval):
    # Faster only near a reported/predicted transition, not all day.
    if result and result.source != "unavailable":
        try:
            start, end = parse_time(result.from_time), parse_time(result.until)
            if 0 <= (now-start).total_seconds() <= 15 or -5 <= (end-now).total_seconds() <= 20:
                return min(interval,5)
            if 0 < (end-now).total_seconds() < interval:
                return max(1,min(interval,(end-now).total_seconds()))
        except (TypeError, ValueError, AttributeError):
            pass
    return interval


class SourceSelector:
    """Cache the chart in memory; keep checking live even during fallback."""
    def __init__(self):
        self.chart = None
        self.next_refresh = 0.0
        self.year = None
        self.last_source = None
        self.last_rest_request = float("-inf")
        self.rest_track = None
        self.last_live_identity = None

    def refresh_chart(self, now):
        year = active_edition(now)
        if year != self.year:
            self.year, self.chart, self.next_refresh = year, None, 0.0
            self.last_rest_request, self.rest_track = float("-inf"), None
        if year is None or time.monotonic() < self.next_refresh:
            return
        self.next_refresh = time.monotonic() + CHART_RETRY
        try:
            response = requests.get(f"{API_BASE}{year}-12-25", timeout=HTTP_TIMEOUT,
                                    headers=NO_CACHE)
            response.raise_for_status()
            chart = Chart(year, response.json())
            self.chart = chart
            self.next_refresh = time.monotonic() + CHART_REFRESH
            log.info("Official Top 2000 chart loaded: %s tracks (%s)", len(chart.rows), year)
        except Exception as exc:
            # Keep the last successfully verified chart for this same edition.
            log.warning("Chart refresh failed (%s); retry in %ss", type(exc).__name__, CHART_RETRY)

    def select(self, now, live):
        if is_fresh(live, now):
            # If both feeds know the same interval, never prefer an earlier
            # overlapping track over a later, actually-started one.
            if is_fresh(self.rest_track,now) and parse_time(self.rest_track.from_time)>parse_time(live.from_time):
                live=self.rest_track
            if self.chart:
                match = self.chart.match(live, now)
                if match:
                    live.rank, live.previous, live.movement = match.rank, match.previous, match.movement
                    live.cover_url = live.cover_url or match.cover_url
                    live.next_artist, live.next_song = match.next_artist, match.next_song
                    ident=(live.rank,live.from_time)
                    if ident != self.last_live_identity:
                        delta=(parse_time(live.from_time)-parse_time(match.from_time)).total_seconds()
                        log.info("Actual start: #%s via %s; schedule difference %+.0fs; end %s",
                                 live.rank,live.provider,delta,live.until)
                        self.last_live_identity=ident
                else:
                    live.next_artist, live.next_song = self.chart.next_after(now)
            return live
        if is_fresh(self.rest_track, now):
            rest=self.rest_track
            return self.select(now,rest)
        planned = self.chart.at(now) if self.chart else None
        if planned:
            return planned
        next_artist, next_song = self.chart.next_after(now) if self.chart else (None, None)
        return NowPlaying("no-current-track", "Muziekinformatie tijdelijk niet beschikbaar",
                          "Top 2000", None, None, source="unavailable",
                          next_artist=next_artist, next_song=next_song)

    def get(self, channel="npo-radio-2"):
        live = None
        try:
            live = fetch_live(channel)
        except Exception as exc:
            log.warning("Live request failed (%s)", type(exc).__name__)
        self.refresh_chart(datetime.now(timezone.utc))
        now = datetime.now(timezone.utc)
        # Alternative public website metadata route; it may share an upstream
        # service. Check near the boundary even when GraphQL is still current.
        candidate=live if is_fresh(live,now) else self.rest_track if is_fresh(self.rest_track,now) else self.chart.at(now) if self.chart else None
        near=next_poll_interval(candidate,now,REST_INTERVAL)<=5
        rest_interval=5 if near else REST_INTERVAL
        if self.chart and active_edition(now)==self.chart.year and (near or not is_fresh(live,now)) and time.monotonic()-self.last_rest_request>=rest_interval:
            self.last_rest_request=time.monotonic()
            try:
                self.rest_track=fetch_rest(now,self.chart)
                if self.rest_track is None:
                    log.info("NPO website tracks: no current verified interval")
            except Exception as exc:
                log.warning("NPO website tracks unavailable (%s)",type(exc).__name__)
        now=datetime.now(timezone.utc)
        selected = self.select(now, live)
        if selected.source != self.last_source:
            if selected.source != "live":
                log.warning("Live source stale/unavailable. Display source: %s", selected.source)
            else:
                log.info("Live source current again")
            self.last_source = selected.source
        return selected


_selector = SourceSelector()

def get_now_playing(channel="npo-radio-2"):
    return _selector.get(channel)


def get_cached_chart():
    """The already validated in-memory schedule; never performs a request."""
    return _selector.chart
