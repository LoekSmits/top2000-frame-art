import os
import requests
from now_playing import same_track, base_title


def get_track_cover(artist, track):
    api_key = os.getenv("LASTFM_API_KEY", "").strip()

    if not api_key or api_key.lower() == "null":
        return None

    if not artist or not track:
        return None

    try:
        response = requests.get(
            "https://ws.audioscrobbler.com/2.0/",
            params={
                "method": "track.getInfo",
                "api_key": api_key,
                "artist": artist,
                "track": base_title(track),
                "autocorrect": 1,
                "format": "json"
            },
            timeout=(3,6),
            allow_redirects=False
        )

        if response.status_code != 200:
            return None

        data = response.json()
        item=data.get("track", {})
        performer=item.get("artist", {})
        name=performer.get("name",performer.get("#text","")) if isinstance(performer,dict) else performer
        if not same_track(artist,track,name or "",item.get("name","")):
            return None
        images = item.get("album", {}).get("image", [])

        for image in reversed(images):
            url = image.get("#text", "")
            if url.startswith("https://"):
                return url

    except (requests.RequestException, ValueError, TypeError, AttributeError):
        print("Last.fm cover unavailable")

    return None

