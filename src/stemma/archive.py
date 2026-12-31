"""Find a saved copy of each source on the Wayback Machine, or ask it to make one.

A copy is only worth linking if it shows the text: some are of a login page or a bot
check. So a copy is confirmed by finding the source's quotes in it.

Meant for the `archive` job on GitHub, because web.archive.org is not reachable from
everywhere. It prints what it found, and somebody adds the links to the data.
"""

import gzip
import json
import os
import tempfile
import time
from pathlib import Path
from urllib.error import URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from .graph import Graph
from .quotes import match, page_text
from .schema import Source, date_bounds

WAYBACK = "https://web.archive.org"
AGENT = "stemma-archive"


def fetch(url: str, data: dict | None = None, headers: dict | None = None, tries: int = 3) -> bytes:
    body = urlencode(data).encode() if data else None
    for attempt in range(tries):
        try:
            with urlopen(Request(url, body, {"User-Agent": AGENT, **(headers or {})}), timeout=60) as reply:
                raw = reply.read()
            return gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw
        except (URLError, OSError):
            if attempt == tries - 1:
                raise
            time.sleep(10 * (attempt + 1))
    raise AssertionError("unreachable")


def existing(source: Source) -> list[str]:
    """Copies it may already have: one from when it came out, and the latest."""
    found = []
    stamps = [str(date_bounds(source.published)[1])] if source.published else []
    for stamp in [*stamps, ""]:
        query = urlencode({"url": source.url, "timestamp": stamp})
        reply = json.loads(fetch(f"https://archive.org/wayback/available?{query}"))
        copy = reply["archived_snapshots"].get("closest")
        if copy and copy["status"] == "200":
            found.append(copy["url"].replace("http://", "https://", 1))
    return list(dict.fromkeys(found))


def save(url: str, key: str) -> str:
    """Ask for a new copy and wait for it. There is no callback, only a job to look up."""
    headers = {"Accept": "application/json", "Authorization": f"LOW {key}"}
    job = json.loads(fetch(f"{WAYBACK}/save", {"url": url}, headers, tries=1))
    if "job_id" not in job:
        raise ValueError(job.get("message", "refused"))
    for _ in range(30):
        time.sleep(6)
        state = json.loads(fetch(f"{WAYBACK}/save/status/{job['job_id']}", headers=headers))
        if state["status"] == "success":
            return f"{WAYBACK}/web/{state['timestamp']}/{state['original_url']}"
        if state["status"] == "error":
            raise ValueError(state.get("message", "failed"))
    raise ValueError("took too long")


def read(graph: Graph, source: Source, copy: str) -> tuple[str, list[tuple[str, bool, str]]]:
    """What a copy shows: its start, and each quote with whether it is there and the text around it."""
    stamp, _, page = copy.removeprefix(f"{WAYBACK}/web/").partition("/")
    # "id_" asks for the page as it was, without the Wayback Machine's own banner.
    raw = fetch(f"{WAYBACK}/web/{stamp}id_/{quote(page, safe='/:?=&%+,;@~()!*')}")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page"
        path.write_bytes(raw)
        return page_text(path)[:100], match(graph, source.id, path, before=700)


def copies(source: Source, key: str | None):
    """Copies to try, cheapest first. A new one is only made if none before it will do."""
    if source.archived:
        yield source.archived
    yield from (c for c in existing(source) if c != source.archived)
    if key:
        yield save(source.url, key)


def run(graph: Graph) -> None:
    key = os.environ.get("WAYBACK_KEY")  # "access:secret", from archive.org/account/s3.php
    unread = {(s.source, s.quote) for w in graph.works.values() for c in w.claims for s in c.support
              if s.quote and not s.checked}

    def say(source: Source, text: str) -> None:
        print(f"{source.id}: {text}", flush=True)

    def settle(source: Source) -> str:
        for copy in copies(source, key):
            try:
                start, quotes = read(graph, source, copy)
            except (URLError, OSError) as error:
                say(source, f"could not open {copy}, {error}")
                continue
            for text, found, near in quotes:
                if not found:
                    say(source, f"lacks “{text}” {copy}\n    nearest: {near}")
                elif (source.id, text) in unread:
                    say(source, f"has “{text}”, so read who says it\n    within: {near}")
            if not quotes:
                return f"no quote to confirm it by {copy}\n    starts: {start}"
            if all(found for _, found, _ in quotes):
                return f"confirmed {copy}"
        return "no copy that will do"

    waiting = {source for source, _ in unread}
    for source in graph.sources.values():
        if source.archived and source.id not in waiting:
            continue  # settled already
        if urlsplit(source.url).hostname == "archive.org":
            say(source, "already kept by archive.org")
            continue
        try:
            say(source, settle(source))
        except (URLError, OSError, ValueError) as error:
            say(source, f"gave up, {error}")
