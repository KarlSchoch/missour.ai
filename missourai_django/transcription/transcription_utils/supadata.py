"""Native captions only. Called in the time-limited source subprocess."""
import json
import os
import re
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


ERRORS = {
    "auth": "Supadata rejected the configured API key.",
    "quota": "Supadata's credit or request limit was reached.",
    "missing": "Supadata found no native English captions. You can upload authorized audio instead.",
    "pending": "Supadata has not finished retrieving captions. Please retry later.",
    "failed": "Supadata could not retrieve English captions.",
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def read_response(request, timeout, limit):
    with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
        if response.status != 200:
            raise ValueError({202: "pending", 206: "missing"}.get(response.status, "failed"))
        body = response.read(limit + 1)
        if len(body) > limit:
            raise ValueError("failed")
        return body


def native_captions(url, timeout):
    # Explicit lang=en can return 206 for English automatic tracks. Validate the
    # actual default track instead of requesting a translation.
    params = urlencode({"url": url, "mode": "native", "text": "false"})
    request = Request("https://api.supadata.ai/v1/transcript?" + params,
                      headers={"x-api-key": os.environ["SUPADATA_API"]})
    try:
        data = json.loads(read_response(request, timeout, 64 * 1024**2))
    except HTTPError as exc:
        code = {401: "auth", 403: "auth", 402: "quota", 429: "quota", 404: "missing"}
        raise ValueError(code.get(exc.code, "failed")) from None
    return caption_events(data)


def caption_events(data):
    # lang is a preference. Supadata can return another language.
    lang = data.get("lang")
    chunks = data.get("content")
    if not isinstance(lang, str) or not re.fullmatch(r"en(?:-[a-zA-Z]{2})?", lang, re.I):
        raise ValueError("missing")
    if not isinstance(chunks, list) or not chunks:
        raise ValueError("missing")
    events = []
    for chunk in chunks:
        if not isinstance(chunk, dict) or not isinstance(chunk.get("text"), str):
            raise ValueError("failed")
        if any(type(chunk.get(k)) not in (int, float) for k in ("offset", "duration")):
            raise ValueError("failed")
        events.append({"tStartMs": chunk["offset"], "dDurationMs": chunk["duration"],
                       "segs": [{"utf8": chunk["text"]}], "aAppend": True})
    return {"language": lang.lower(), "events": events}


def public_metadata(url, timeout):
    # The player API can challenge the server while the public page remains readable.
    from yt_dlp.utils import extract_attributes, parse_duration

    page = read_response(Request(url), timeout, 8 * 1024**2).decode("utf-8")
    tags = {}
    for tag in re.findall(r"<meta\s[^>]+>", page, re.I):
        attrs = extract_attributes(tag)
        key = attrs.get("itemprop") or attrs.get("property") or attrs.get("name")
        tags[key] = attrs.get("content") or ""
    if tags.get("og:url") != url or not tags.get("og:title"):
        raise ValueError("Unverified video")
    if ("noindex" in tags.get("robots", "").lower() or "BADGE_STYLE_TYPE_UNLISTED" in page
            or re.search(r'"(?:isUnlisted|isPrivate)"\s*:\s*true', page)):
        raise ValueError("Only publicly accessible videos are supported.")
    if tags.get("isFamilyFriendly", "").lower() != "true":
        raise ValueError("Unverified video rating")
    live = tags.get("isLiveBroadcast", "").lower() == "true"
    if live and not tags.get("endDate"):
        raise ValueError("Only completed videos are supported.")
    return {"id": url.split("=")[-1], "title": tags["og:title"],
            "duration": parse_duration(tags.get("duration")), "availability": "public",
            "live_status": "was_live" if live else "not_live"}
