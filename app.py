import logging
import os
import time
from datetime import datetime, timezone, timedelta

from now_playing import get_now_playing, get_cached_chart, active_edition, parse_time, next_poll_interval
from catalog import Catalog
from cover_cache import CoverCache
from image_generator import create_now_playing_image
from samsung_frame_upload import upload_to_samsung_frame, check_artmode
from presentation import DisplayState, track_key
from song_facts import FactCache, Metadata

TV_IP = os.getenv("TV_IP")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "10"))
CHANNEL = "npo-radio-2"
RETRY_INTERVAL = 60

log = logging.getLogger(__name__)


def main():
    last_display = None
    attempted_key = None
    next_attempt = 0.0
    state = DisplayState()
    catalog = Catalog()
    facts = FactCache(metadata=Metadata(catalog))
    covers = CoverCache(catalog)
    last_track = None
    next_coverage = 0
    log.info("Starting Top 2000 Frame Art - Fotoveilig 1.2.11")
    log.info("Check interval: %ss", CHECK_INTERVAL)
    while True:
        started = time.monotonic()
        result = None
        try:
            result = get_now_playing(channel=CHANNEL)
            log.info("Checked: %s", result)
            now = datetime.now(timezone.utc)
            chart = get_cached_chart()
            if active_edition(now) and result.source != "unavailable":
                detail=chart.detail_urls.get(result.rank) if chart else None
                facts.schedule(result.artist,result.song,priority=0,detail_url=detail)
                covers.schedule(result.artist,result.song,result.cover_url,detail,priority=0)
            if chart and active_edition(now)==chart.year:
                upcoming = [row for row in chart.rows if now <= row[0] < now+timedelta(hours=2)][:28]
                for row in upcoming:
                    detail=chart.detail_urls.get(row[1])
                    facts.schedule(row[2],row[3],detail_url=detail)
                    covers.schedule(row[2],row[3],row[6],detail)
                if time.monotonic()>=next_coverage:
                    qualities=[facts.quality(r[2],r[3]) for r in upcoming]
                    log.info("Next two hours prepared: covers %d/%d; song information %d/%d (local stories %d; NPO %d; metadata %d)",
                             sum(bool(covers.get(r[2],r[3])) for r in upcoming),len(upcoming),
                             sum(bool(facts.get(r[2],r[3])) for r in upcoming),len(upcoming),
                             qualities.count("editorial"),qualities.count("npo"),qualities.count("metadata"))
                    next_coverage=time.monotonic()+300
            view = state.make(result,chart,now,time.monotonic(),facts.get)
            cover_path = covers.get(result.artist,result.song) if not view.news and result.source!="unavailable" else None
            key = (view.key,str(cover_path) if cover_path else None)
            if key != last_display:
                if key != attempted_key or time.monotonic() >= next_attempt:
                    attempted_key = key
                    next_attempt = time.monotonic() + RETRY_INTERVAL
                    if not check_artmode(TV_IP):
                        log.info("TV not in Art Mode; will retry current track")
                    else:
                        path = create_now_playing_image(
                            result.artist, result.song, None, prepared_cover=cover_path,
                            rank=result.rank, previous=result.previous,
                            movement=result.movement, source=result.source,
                            next_artist=result.next_artist, next_song=result.next_song,
                            rich_layout=True, fact=view.fact, hour_rows=view.rows,
                            hour_heading=view.heading, news=view.news)
                        # Avoid switching the artwork if the TV left Art Mode
                        # during a slow download or image generation.
                        if check_artmode(TV_IP):
                            content_id = upload_to_samsung_frame(TV_IP, path)
                            if content_id:
                                last_display = key
                                state.confirm(view, time.monotonic())
                                log.info("Display updated: %s (%s hour entries; story %s)",
                                         "upcoming hour" if view.news else "music",
                                         len(view.rows), "shown" if view.fact else "hidden")
                                if not view.news and result.source!="unavailable" and track_key(result)!=last_track:
                                    last_track=track_key(result)
                                    try:
                                        lag=(datetime.now(timezone.utc)-parse_time(result.from_time)).total_seconds()
                                        log.info("Track displayed %.1fs after %s start (%s)",lag,
                                                 "reported live" if result.source=="live" else "planned",
                                                 result.provider)
                                    except (ValueError,TypeError,AttributeError):
                                        pass
                                if view.fact:
                                    log.info("Song information source: %s (%s)",facts.source(result.artist,result.song),
                                             facts.quality(result.artist,result.song))
                            else:
                                log.warning("Upload not confirmed; will retry")
                        else:
                            log.info("Art Mode ended before upload; will retry")
        except KeyboardInterrupt:
            log.info("Stopping monitor")
            break
        except Exception as exc:
            log.error("Cycle failed (%s); will continue", type(exc).__name__)
        elapsed = time.monotonic() - started
        log.info("Cycle finished in %.1fs", elapsed)
        time.sleep(max(1, next_poll_interval(result,datetime.now(timezone.utc),CHECK_INTERVAL) - elapsed))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, force=True, format="%(asctime)s %(levelname)s %(message)s")
    main()
