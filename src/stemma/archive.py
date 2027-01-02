"""Find a saved copy of each source on the Wayback Machine, or ask it to make one.

A copy is only worth linking if it shows the text: some are of a login page or a bot
check. So a copy is confirmed by finding the source's quotes in it.

Meant for the `archive` job on GitHub, because web.archive.org is not reachable from
everywhere. It prints what it found, and somebody adds the links to the data.

The Wayback Machine refuses connections for a minute or more when it has had enough, so
asking in parallel would only make that worse. Time is saved by asking less instead:
what one run settles, the next one only repeats.
"""

import gzip
import json
import os
import tempfile
import time
from collections import Counter
from datetime import date, timedelta
from http.client import HTTPException
from itertools import batched
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import Request, urlopen

from .graph import Graph
from .quotes import match, page_text
from .schema import Source, date_bounds

WAYBACK = "https://web.archive.org"
AGENT = "stemma-archive"
SPACING = 4  # seconds between requests to it; users report being blocked above about 15 a minute
PAUSES = (30, 90)  # before asking again a host that did not answer
PATIENCE = 300  # seconds one run may lose to a host that does not answer
AT_ONCE = 10  # new copies in the making; archive.org allows an account 12
RETRY = timedelta(days=7)  # when to look again for a copy that was not there

asked: dict[str, float] = {}  # when each host was last asked
lost: Counter[str] = Counter()  # seconds lost to each host


class Unanswered(Exception):
    """The host did not answer, which says nothing about the copy."""


class KeyRefused(Exception):
    pass


def unpack(raw: bytes) -> bytes:
    """Some pages were saved still compressed."""
    try:
        if raw[:2] == b"\x1f\x8b":
            return gzip.decompress(raw)
        if raw[:4] == b"\x28\xb5\x2f\xfd":
            from compression import zstd
            return zstd.decompress(raw)
    except ImportError:
        raise ValueError("it is compressed with zstd, which needs Python 3.14") from None
    except Exception as error:  # each format has its own
        raise ValueError(f"it is compressed and damaged, {error}") from error
    return raw


def fetch(url: str, data: dict | None = None, headers: dict | None = None, retry: bool = True) -> bytes:
    """Ask for a page. An answer like 404 is raised as it is, and no answer as `Unanswered`."""
    host = urlsplit(url).hostname
    body = urlencode(data).encode() if data else None
    for pause in (*PAUSES, None) if retry else (None,):
        if lost[host] >= PATIENCE:
            raise Unanswered(f"{host} stopped answering")
        if url.startswith(WAYBACK) and host in asked:
            time.sleep(max(0, asked[host] + SPACING - time.monotonic()))
        asked[host] = start = time.monotonic()
        try:
            with urlopen(Request(url, body, {"User-Agent": AGENT, **(headers or {})}), timeout=30) as reply:
                return unpack(reply.read())
        except (URLError, OSError, HTTPException) as error:
            if isinstance(error, HTTPError) and error.code != 429 and error.code < 500:
                raise
            if pause:
                time.sleep(pause)
            lost[host] += time.monotonic() - start
            if not pause:
                raise Unanswered(str(error)) from error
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


def headers(key: str) -> dict:
    return {"Accept": "application/json", "Authorization": f"LOW {key}"}


def save(url: str, key: str) -> str:
    """Ask for a new copy. There is no callback, only the job to look up that this returns."""
    try:
        job = json.loads(fetch(f"{WAYBACK}/save", {"url": url}, headers(key), retry=False))
    except HTTPError as error:
        if error.code == 401:
            raise KeyRefused from error
        raise
    if "job_id" not in job:
        raise ValueError(job.get("message", "refused"))
    return job["job_id"]


def saved(job: str, key: str) -> str | None:
    """The copy a job made, or nothing while it is still at work."""
    state = json.loads(fetch(f"{WAYBACK}/save/status/{job}", headers=headers(key)))
    if state["status"] == "success":
        return f"{WAYBACK}/web/{state['timestamp']}/{state['original_url']}"
    if state["status"] == "error":
        raise ValueError(state.get("message", "failed"))
    return None


def read(graph: Graph, source: Source, copy: str) -> tuple[str, list[tuple[str, bool, str]]]:
    """What a copy shows: its start, and each quote with whether it is there and the text around it."""
    stamp, _, page = copy.removeprefix(f"{WAYBACK}/web/").partition("/")
    # "id_" asks for the page as it was, without the Wayback Machine's own banner.
    raw = fetch(f"{WAYBACK}/web/{stamp}id_/{quote(page, safe='/:?=&%+,;@~()!*')}")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page"
        path.write_bytes(raw)
        return page_text(path)[:100], match(graph, source.id, path, before=700, after=700)


class Memory:
    """What earlier runs settled, so that a push does not ask for all of it again.

    Each source has the lines that were printed about it and a state: "done" if a copy was
    found, "missing" if none was there, and "failed" if a new one could not be made either.
    """

    def __init__(self, path: Path | None):
        self.path = path
        self.past = json.loads(path.read_text(encoding="utf-8")) if path and path.exists() else {}

    def recall(self, source: Source, basis: list) -> tuple[str, list[str]] | None:
        past = self.past.get(source.id)
        if not past or past["basis"] != basis:
            return None
        if past["state"] != "done" and date.today() - date.fromisoformat(past["day"]) >= RETRY:
            return None
        return past["state"], past["lines"]

    def keep(self, source: Source, basis: list, state: str, lines: list[str]) -> None:
        self.past[source.id] = {"basis": basis, "day": str(date.today()), "state": state, "lines": lines}
        self.write()

    def forget(self, source: Source) -> None:
        self.past.pop(source.id, None)
        self.write()

    def write(self) -> None:
        if self.path:  # after each source, because a newer push can stop this run
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.past, ensure_ascii=False), encoding="utf-8")


def run(graph: Graph, memory: Path | None = None) -> None:
    asked.clear()
    lost.clear()
    known = Memory(memory)
    quotes_of: dict[str, set[tuple[str, bool]]] = {}
    for work in graph.works.values():
        for claim in work.claims:
            for s in claim.support:
                if s.quote:
                    quotes_of.setdefault(s.source, set()).add((s.quote, bool(s.checked)))
    unread = {(id, text) for id, quotes in quotes_of.items() for text, checked in quotes if not checked}

    def basis(source: Source) -> list:
        """What an answer depends on. If it changes, the source is looked at again."""
        return [source.url, source.published, source.archived, sorted(map(list, quotes_of.get(source.id, ())))]

    def say(source: Source, lines: list[str]) -> None:
        for line in lines:
            print(f"{source.id}: {line}", flush=True)

    def try_copy(source: Source, copy: str, lines: list[str], new: bool = False) -> bool:
        """Whether a copy will do. What it shows is added to the lines."""
        try:
            start, quotes = read(graph, source, copy)
        except (HTTPError, ValueError) as error:
            if new and isinstance(error, HTTPError) and error.code == 404:
                raise Unanswered("the new copy cannot be opened yet") from error
            lines.append(f"could not open {copy}, {error}")
            return False
        for text, found, near in quotes:
            if not found:
                lines.append(f"lacks “{text}” {copy}\n    nearest: {near}")
            elif (source.id, text) in unread:
                lines.append(f"has “{text}”, so read who says it\n    within: {near}")
        if not quotes:
            lines.append(f"no quote to confirm it by {copy}\n    starts: {start}")
        elif all(found for _, found, _ in quotes):
            lines.append(f"confirmed {copy}")
        else:
            return False
        return True

    def look(source: Source, lines: list[str]) -> bool:
        """Whether a copy that is already there will do."""
        def copies():
            if source.archived:
                yield source.archived
            yield from (c for c in existing(source) if c != source.archived)

        unanswered = None
        for copy in copies():
            try:
                if try_copy(source, copy, lines):
                    return True
            except Unanswered as error:  # the other copy may still open
                unanswered = error
        if unanswered:
            raise unanswered
        return False

    missing: list[tuple[Source, list[str]]] = []
    later: list[str] = []
    waiting = {source for source, _ in unread}
    for source in graph.sources.values():
        if source.archived and source.id not in waiting:
            continue  # settled already
        if urlsplit(source.url).hostname == "archive.org":
            say(source, ["already kept by archive.org"])
            continue
        if past := known.recall(source, basis(source)):
            state, lines = past
        else:
            lines = []
            try:
                state = "done" if look(source, lines) else "missing"
            except Unanswered as error:
                say(source, [*lines, f"not settled, {error}"])
                later.append(source.id)
                continue
            except (HTTPError, ValueError) as error:
                say(source, [*lines, f"gave up, {error}"])
                continue
            if state == "missing":
                lines.append("no copy that will do")
            known.keep(source, basis(source), state, lines)
        say(source, lines)
        if state == "missing":
            missing.append((source, lines))

    def make(wanted: tuple[tuple[Source, list[str]], ...], key: str) -> None:
        """Ask for new copies together, then wait for all of them."""
        def settle(source: Source, before: list[str], state: str, lines: list[str]) -> None:
            say(source, lines)
            known.keep(source, basis(source), state, before + lines)

        def postpone(source: Source, error: object) -> None:
            say(source, [f"not settled, {error}"])
            later.append(source.id)
            known.forget(source)  # the copy may still get made, so the next run looks for it first

        jobs = []
        for source, before in wanted:
            try:
                jobs.append((source, before, save(source.url, key)))
            except Unanswered as error:
                postpone(source, error)
            except (HTTPError, ValueError) as error:
                settle(source, before, "failed", [f"no new copy, {error}"])
        end = time.monotonic() + 180
        while jobs:
            source, before, job = jobs.pop(0)
            lines: list[str] = []
            try:
                copy = saved(job, key)
                if copy:
                    settle(source, before, "done" if try_copy(source, copy, lines, new=True) else "failed", lines)
                elif time.monotonic() > end:
                    postpone(source, "the new copy is taking too long")
                else:
                    jobs.append((source, before, job))
            except Unanswered as error:
                postpone(source, error)
            except (HTTPError, ValueError) as error:
                settle(source, before, "failed", [f"no new copy, {error}"])

    key = os.environ.get("WAYBACK_KEY", "").strip()  # "access:secret", from archive.org/account/s3.php
    if key and missing:
        wrong = ("it has a space in it" if len(key.split()) > 1 else
                 "it has no colon" if ":" not in key else
                 "it has more than one colon" if key.count(":") > 1 else
                 "one half is empty" if "" in key.split(":") else None)
        if wrong:
            print(f"WAYBACK_KEY is not in the form access:secret ({wrong}), so no new copies were made")
        else:
            try:
                for wanted in batched(missing, AT_ONCE):
                    make(wanted, key)
            except KeyRefused:
                print("WAYBACK_KEY was refused by archive.org (401), so no new copies were made")
    if later:
        print(f"{len(later)} left for the next run, because there was no answer: {', '.join(later)}")
