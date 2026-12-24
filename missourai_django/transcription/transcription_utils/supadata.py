"""Supadata transcripts and credit evidence. Called in the time-limited source subprocess."""
import json
import os
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener


ERRORS = {
    "auth": "Supadata rejected the configured API key.",
    "quota": "Supadata's credit or request limit was reached.",
    "missing": "Supadata returned no usable English transcript. You can upload authorized audio instead.",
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


def _transcript_request(path, timeout):
    request = Request("https://api.supadata.ai/v1/transcript" + path,
                      headers={"x-api-key": os.environ["SUPADATA_API"]})
    try:
        with build_opener(NoRedirect()).open(request, timeout=timeout) as response:
            if response.status not in (200, 202, 206):
                raise ValueError("failed")
            header = response.headers.get("x-billable-requests", "")
            credits = int(header) if re.fullmatch(r"[1-9][0-9]{0,8}", header) else None
            body = response.read(64 * 1024**2 + 1)
            if len(body) > 64 * 1024**2:
                raise ValueError("failed")
            return response.status, json.loads(body), credits
    except HTTPError as exc:
        code = {401: "auth", 403: "auth", 402: "quota", 429: "quota", 404: "missing"}
        raise ValueError(code.get(exc.code, "failed")) from None


def youtube_transcript(url, timeout):
    """Submit once. Polling never resubmits a potentially billable request."""
    params = urlencode({"url": url, "mode": "auto", "text": "false"})
    status, data, credits = _transcript_request("?" + params, max(timeout, 120))
    evidence = {"credits": credits, "source": ("native" if credits == 1 else "generated") if credits else None}
    if status == 202:
        job_id = data.get("jobId")
        if not isinstance(job_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{1,255}", job_id):
            raise ValueError("failed")
        evidence = {"estimate": credits, "job_id": job_id, "source": "native" if credits == 1 else "generated"}
        for _ in range(300):
            time.sleep(5)
            _, data, _ = _transcript_request("/" + job_id, timeout)
            if data.get("status") == "completed":
                break
            if data.get("status") not in ("queued", "active"):
                raise ValueError("failed")
        else:
            raise ValueError("pending")
    if data.get("source") in ("native", "generated"):
        evidence["source"] = data["source"]
    try:
        return {**evidence, **caption_events(data)}
    except (ValueError, TypeError, AttributeError):
        return {**evidence, "unusable": True}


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
