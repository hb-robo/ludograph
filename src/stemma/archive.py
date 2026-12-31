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
from .quotes import match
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
    """Copies it may already have: the recorded one, one from when it came out, the latest."""
    found = [source.archived] if source.archived else []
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


def missing(graph: Graph, source: Source, copy: str) -> list[str]:
    """The quotes that a copy does not show."""
    stamp, _, page = copy.removeprefix(f"{WAYBACK}/web/").partition("/")
    # "id_" asks for the page as it was, without the Wayback Machine's own banner.
    raw = fetch(f"{WAYBACK}/web/{stamp}id_/{quote(page, safe='/:?=&%+,;@~()!*')}")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page"
        path.write_bytes(raw)
        return [text for text, found, _ in match(graph, source.id, path) if not found]


def run(graph: Graph) -> None:
    key = os.environ.get("WAYBACK_KEY")  # "access:secret", from archive.org/account/s3.php
    quoted = {s.source for w in graph.works.values() for c in w.claims for s in c.support if s.quote}
    for source in graph.sources.values():
        if urlsplit(source.url).hostname == "archive.org":
            print(f"{source.id}: already kept by archive.org", flush=True)
            continue
        try:
            copies = existing(source)
        except (URLError, OSError, ValueError) as error:
            copies = []
            print(f"{source.id}: lookup failed, {error}", flush=True)
        tried = []
        while True:
            if not copies:
                if not key or "new" in tried:
                    break
                tried.append("new")
                try:
                    copies.append(save(source.url, key))
                except (URLError, OSError, ValueError) as error:
                    print(f"{source.id}: not saved, {error}", flush=True)
                    break
            copy = copies.pop(0)
            if source.id not in quoted:
                print(f"{source.id}: no quote to confirm it by {copy}", flush=True)
                break
            try:
                gaps = missing(graph, source, copy)
            except (URLError, OSError) as error:
                print(f"{source.id}: could not open {copy}, {error}", flush=True)
                continue
            if not gaps:
                print(f"{source.id}: confirmed {copy}", flush=True)
                break
            for text in gaps:
                print(f"{source.id}: lacks “{text}” {copy}", flush=True)
