"""Public video metadata for workers unable to use the YouTube watch page."""
import json
import os
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request

from yt_dlp.utils import parse_duration

if __package__:
    from .supadata import read_response
else:  # Standalone retrieval subprocess
    from supadata import read_response


ERRORS = {
    "access": "YouTube Data API access failed. Check the API key, restrictions and quota.",
    "quota": "The YouTube Data API request limit was reached.",
    "missing": "The YouTube Data API could not find a publicly accessible video.",
    "incomplete": "The YouTube Data API returned incomplete video details.",
    "unfinished": "Only completed videos and available livestream archives are supported.",
}


def video_metadata(video_id, timeout):
    query = urlencode({"part": "snippet,status,contentDetails,liveStreamingDetails", "id": video_id})
    request = Request("https://www.googleapis.com/youtube/v3/videos?" + query,
                      headers={"X-Goog-Api-Key": os.environ["YOUTUBE_DATA_API_KEY"]})
    try:
        data = json.loads(read_response(request, timeout, 1024**2))
    except HTTPError as exc:
        if exc.code in (400, 401, 403, 429):
            raise ValueError("quota" if exc.code == 429 else "access") from None
        raise
    items = data.get("items")
    if not items or len(items) != 1 or items[0].get("id") != video_id:
        raise ValueError("missing")
    item = items[0]
    snippet = item.get("snippet", {})
    details = item.get("contentDetails", {})
    visibility = item.get("status", {}).get("privacyStatus")
    if not visibility or not snippet.get("title"):
        raise ValueError("incomplete")
    stream = item.get("liveStreamingDetails")
    live = snippet.get("liveBroadcastContent")
    if live != "none" or (stream is not None and not stream.get("actualEndTime")):
        raise ValueError("unfinished")
    return {
        "id": video_id, "title": snippet["title"], "availability": visibility,
        "duration": parse_duration(details.get("duration")),
        "live_status": "was_live" if stream else "not_live",
        "age_limit": 18 if details.get("contentRating", {}).get("ytRating") == "ytAgeRestricted" else 0,
    }
