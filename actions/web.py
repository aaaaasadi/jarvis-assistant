"""Website shortcuts, Google/YouTube search, YouTube play, and Wikipedia summaries."""

from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
import webbrowser
from typing import Any

from brain.fuzzy import best_fuzzy_match
from core.config import JarvisConfig
from core.registry import ActionResult, register_command


@register_command(
    name="open_website",
    category="Web",
    description="Open a website by shortcut name or domain.",
    triggers=["open youtube", "open gmail", "open github", "open maps"],
)
def handle_open_website(target: str, config: JarvisConfig, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("Which website should I open?")

    cleaned = target.strip().lower()
    shortcuts = config.website_shortcuts

    if cleaned in shortcuts:
        url = shortcuts[cleaned]
        webbrowser.open(url)
        return ActionResult(f"Opening {cleaned.title()}.", url=url)

    fuzzy_site, _ = best_fuzzy_match(cleaned, shortcuts.keys(), min_score=72.0)
    if fuzzy_site:
        url = shortcuts[fuzzy_site]
        webbrowser.open(url)
        return ActionResult(f"Opening {fuzzy_site.title()}.", url=url)

    if re.match(r"^(https?://)?[a-z0-9.-]+\.[a-z]{2,}", cleaned):
        url = cleaned if cleaned.startswith("http") else f"https://{cleaned}"
        webbrowser.open(url)
        return ActionResult(f"Opening {cleaned}.", url=url)

    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(target)}"
    webbrowser.open(url)
    return ActionResult(f"Searching Google for {target}.", url=url)


@register_command(
    name="web_search",
    category="Web",
    description="Search Google for a query.",
    triggers=["search python tutorials", "google weather forecast"],
)
def handle_web_search(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What should I search for?")
    url = f"https://www.google.com/search?q={urllib.parse.quote_plus(target)}"
    webbrowser.open(url)
    return ActionResult(f"Searching Google for {target}.", url=url)


@register_command(
    name="youtube_search",
    category="Web",
    description="Search YouTube for a query.",
    triggers=["search lo-fi beats on youtube"],
)
def handle_youtube_search(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What should I search on YouTube?")
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(target)}"
    webbrowser.open(url)
    return ActionResult(f"Searching YouTube for {target}.", url=url)


@register_command(
    name="youtube_play",
    category="Web",
    description="Open the top YouTube result for a song or video.",
    triggers=["play believer on youtube", "play relaxing music"],
)
def handle_youtube_play(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("What should I play on YouTube?")

    search_url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(target)}"
    video_url = search_url
    try:
        req = urllib.request.Request(search_url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            html = resp.read().decode("utf-8", errors="ignore")
        match = re.search(r'"videoId":"([a-zA-Z0-9_-]{11})"', html)
        if match:
            video_url = f"https://www.youtube.com/watch?v={match.group(1)}"
    except Exception:
        # Fall back cleanly to search results if YouTube HTML changes or offline.
        pass

    webbrowser.open(video_url)
    return ActionResult(f"Playing {target} on YouTube.", url=video_url)


@register_command(
    name="wikipedia_summary",
    category="Web",
    description="Read a short Wikipedia summary for a topic or person.",
    triggers=["who is alan turing", "what is quantum computing"],
)
def handle_wikipedia(target: str, **_kwargs: Any) -> ActionResult:
    if not target:
        return ActionResult("Who or what should I look up?")
    slug = urllib.parse.quote(target.strip().replace(" ", "_"))
    api_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{slug}"
    try:
        req = urllib.request.Request(api_url, headers={"User-Agent": "JarvisAssistant/1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        extract = str(data.get("extract", "")).strip()
        if not extract:
            return ActionResult(f"No Wikipedia summary found for {target}.")
        short = " ".join(re.split(r"(?<=[.!?])\s+", extract)[:2])
        page_url = data.get("content_urls", {}).get("desktop", {}).get("page")
        return ActionResult(short, url=page_url)
    except Exception:
        return ActionResult(f"Could not fetch Wikipedia summary for {target}.")
