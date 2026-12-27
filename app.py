import logging
import os
import time

from now_playing import get_now_playing
from track_cover import get_track_cover
from image_generator import create_now_playing_image
from samsung_frame_upload import upload_to_samsung_frame, check_artmode

TV_IP = os.getenv("TV_IP")
CHECK_INTERVAL = int(os.getenv("CHECK_INTERVAL", "10"))
CHANNEL = "npo-radio-2"
RETRY_INTERVAL = 60

log = logging.getLogger(__name__)


def main():
    last_display = None
    attempted_key = None
    next_attempt = 0.0
    log.info("Starting Top 2000 Frame Art - Fotoveilig 1.1.8")
    log.info("Check interval: %ss", CHECK_INTERVAL)
    while True:
        started = time.monotonic()
        try:
            result = get_now_playing(channel=CHANNEL)
            log.info("Checked: %s", result)
            key = result.display_key
            if key != last_display:
                if key != attempted_key or time.monotonic() >= next_attempt:
                    attempted_key = key
                    next_attempt = time.monotonic() + RETRY_INTERVAL
                    if not check_artmode(TV_IP):
                        log.info("TV not in Art Mode; will retry current track")
                    else:
                        cover_url = result.cover_url
                        if not cover_url and result.source != "unavailable":
                            cover_url = get_track_cover(result.artist, result.song)
                        path = create_now_playing_image(
                            result.artist, result.song, cover_url,
                            rank=result.rank, previous=result.previous,
                            movement=result.movement, source=result.source,
                            next_artist=result.next_artist, next_song=result.next_song)
                        # Avoid switching the artwork if the TV left Art Mode
                        # during a slow download or image generation.
                        if check_artmode(TV_IP):
                            content_id = upload_to_samsung_frame(TV_IP, path)
                            if content_id:
                                last_display = key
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
