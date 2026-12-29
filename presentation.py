"""Display state independent of networking and Samsung uploads."""
from dataclasses import dataclass
from datetime import timedelta
from now_playing import CET, active_edition, parse_time, normalize, base_title, artist_key

FACT_SECONDS = 90
MAX_NEWS_GAP = timedelta(minutes=12)

def track_key(track):
    return (artist_key(track.artist), normalize(base_title(track.song)))

def hour_start(now):
    return now.astimezone(CET).replace(minute=0, second=0, microsecond=0)

@dataclass(frozen=True)
class Presentation:
    news: bool
    rows: tuple
    heading: str
    fact: str
    key: tuple

class DisplayState:
    def __init__(self):
        self.current = None
        self.fact_shown_at = None
        self.observed = set()
        self.edition = None

    def _chart_hour(self, result, chart, now):
        start = hour_start(now)
        if not chart or active_edition(now) != chart.year:
            return start, []
        # At a delayed transition, use the actual matched song's scheduled hour.
        if result.rank is not None:
            match = next((row for row in chart.rows if row[1] == result.rank), None)
            if match:
                start = hour_start(match[0])
        return start, [row for row in chart.rows if hour_start(row[0]) == start]

    def _news_rows(self, result, chart, now):
        if not chart or active_edition(now) != chart.year:
            return []
        start = hour_start(now)
        rows = [r for r in chart.rows if hour_start(r[0]) == start]
        # Only show the news view during the scheduled gap at the start of
        # an hour. A live track with a still-valid end always takes priority.
        if not rows or not start <= now < rows[0][0] <= start + MAX_NEWS_GAP:
            return []
        if result.source == "unavailable":
            return rows
        if result.source == "live":
            try:
                if parse_time(result.until) <= now and parse_time(result.from_time) < start:
                    return rows
            except (TypeError, AttributeError, ValueError):
                pass
        return []

    def make(self, result, chart, now, clock, fact_lookup):
        edition = active_edition(now)
        if edition != self.edition:
            self.edition = edition
            self.observed.clear()
        news_rows = self._news_rows(result, chart, now)
        if news_rows:
            start = hour_start(now)
            rows = tuple((r[1], r[2], r[3], "upcoming") for r in news_rows)
            heading = f"Komend uur  {start:%H:%M} – {start+timedelta(hours=1):%H:%M}"
            self.current = None
            self.fact_shown_at = None
            return Presentation(True, rows, heading, "", ("news", start.isoformat(), rows))
        identity = track_key(result) if result.source != "unavailable" else None
        if identity != self.current:
            self.current, self.fact_shown_at = identity, None
        if result.source == "live" and result.rank is not None:
            try:
                if parse_time(result.from_time) <= now <= parse_time(result.until):
                    self.observed.add(result.rank)
            except (TypeError, AttributeError, ValueError):
                pass
        fact = ""
        if edition and identity and (self.fact_shown_at is None or clock - self.fact_shown_at < FACT_SECONDS):
            fact = fact_lookup(result.artist, result.song) or ""
        start, hour = self._chart_hour(result, chart, now)
        rows = []
        active_index = next((i for i, row in enumerate(hour) if row[1] == result.rank), -1)
        for i, row in enumerate(hour):
            rank, artist, song = row[1:4]
            status = "current" if rank == result.rank else (
                "played" if rank in self.observed and (active_index == -1 or i < active_index)
                else "past" if (active_index >= 0 and i < active_index) or row[0] < now and active_index == -1
                else "upcoming")
            rows.append((rank, artist, song, status))
        heading = f"Dit uur  {start:%H:%M} – {start+timedelta(hours=1):%H:%M}"
        if result.source != "live" or result.rank is None:
            heading += " · planning"
        rows = tuple(rows)
        return Presentation(False, rows, heading, fact,
                            ("music", result.display_key, rows, heading, fact))

    def confirm(self, view, clock):
        """Start the story timer only once the rendered image reached the TV."""
        if view.fact and not view.news and self.fact_shown_at is None:
            self.fact_shown_at = clock
