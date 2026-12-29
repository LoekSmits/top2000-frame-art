import logging
import os
import time
from datetime import datetime, timezone, timedelta

from now_playing import get_now_playing, get_cached_chart, active_edition
from track_cover import get_track_cover
from image_generator import create_now_playing_image
from samsung_frame_upload import upload_to_samsung_frame, check_artmode
from presentation import DisplayState, track_key
from song_facts import FactCache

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
    facts = FactCache()
    cover_key, cover_url_cached = None, None
    log.info("Starting Top 2000 Frame Art - Fotoveilig 1.2.2")
    log.info("Check interval: %ss", CHECK_INTERVAL)
    while True:
        started = time.monotonic()
        try:
            result = get_now_playing(channel=CHANNEL)
            log.info("Checked: %s", result)
            now = datetime.now(timezone.utc)
            chart = get_cached_chart()
            if active_edition(now) and result.source != "unavailable":
                facts.schedule(result.artist,result.song,priority=0,
                               detail_url=chart.detail_urls.get(result.rank) if chart else None)
            if chart and active_edition(now)==chart.year:
                # Prepare current and upcoming songs asynchronously. Only
                # queue a bounded lookahead and keep completed data on disk.
                upcoming = [row for row in chart.rows if now <= row[0] < now+timedelta(hours=2)]
                for row in upcoming[:28]:
                    facts.schedule(row[2],row[3],detail_url=chart.detail_urls.get(row[1]))
            view = state.make(result,chart,now,time.monotonic(),facts.get)
            key = view.key
            if key != last_display:
                if key != attempted_key or time.monotonic() >= next_attempt:
                    attempted_key = key
                    next_attempt = time.monotonic() + RETRY_INTERVAL
                    if not check_artmode(TV_IP):
                        log.info("TV not in Art Mode; will retry current track")
                    else:
                        cover_url = None
                        if not view.news and result.source != "unavailable":
                            current_key = track_key(result)
                            if current_key != cover_key:
                                cover_key, cover_url_cached = current_key, None
                            cover_url = result.cover_url or cover_url_cached
                            if not cover_url:
                                cover_url = get_track_cover(result.artist,result.song)
                            cover_url_cached = cover_url
                        path = create_now_playing_image(
                            result.artist, result.song, cover_url,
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
                                if view.fact:
                                    log.info("Song information source: %s",facts.source(result.artist,result.song))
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
        time.sleep(max(1, CHECK_INTERVAL - elapsed))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, force=True, format="%(asctime)s %(levelname)s %(message)s")
    main()
