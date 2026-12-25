import os
import requests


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
                "track": track,
                "format": "json"
            },
            timeout=10,
            allow_redirects=False
        )

        if response.status_code != 200:
            return None

        data = response.json()
        images = data.get("track", {}).get("album", {}).get("image", [])

        for image in reversed(images):
            url = image.get("#text", "")
            if url.startswith("https://"):
                return url

    except (requests.RequestException, ValueError, TypeError, AttributeError):
        print("Last.fm cover unavailable")

    return None
