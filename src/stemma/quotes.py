"""Match recorded quotes against the text of the page they are said to be from.

Reading a page through a tool that summarises it can change a word or invent a
sentence. A quote is only evidence once it is found in the page's own text.
"""

import re
from difflib import SequenceMatcher
from html.parser import HTMLParser
from pathlib import Path

from .graph import Graph

# Typography that differs between a page and a copy of it without changing a word.
SAME = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "\u00a0": " ", "\u00ad": "",
                      "\u200b": "", "‐": "-", "‑": "-"})
BREAKS = {"p", "div", "br", "li", "td", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "blockquote"}


class _Text(HTMLParser):
    """The words of a page. A tag inside a sentence, like a link, leaves no gap."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.hidden = [], 0

    def handle_starttag(self, tag, attrs):
        self.hidden += tag in ("script", "style")
        if tag in BREAKS:
            self.out.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.hidden = max(0, self.hidden - 1)
        elif tag in BREAKS:
            self.out.append(" ")

    def handle_data(self, data):
        if not self.hidden:
            self.out.append(data)


def plain(text: str) -> str:
    """Text with only its spacing and quote marks evened out."""
    return re.sub(r"\s+", " ", text.translate(SAME)).strip()


def page_text(path: Path) -> str:
    """The text of a saved page. Anything that is not HTML is read as it is."""
    raw = path.read_text(encoding="utf-8", errors="replace")
    if re.search(r"<(html|body|p|div)\b", raw, re.IGNORECASE):
        parser = _Text()
        parser.feed(raw)
        raw = "".join(parser.out)
    # Books and scans split words at the end of a line.
    return plain(re.sub(r"(?<=[a-z])[-¬\u00ad][ \t]*\r?\n\s*(?=[a-z])", "", raw))


def closest(quote: str, text: str) -> str:
    """The passage of the text that shares the longest run of words with a quote."""
    run = SequenceMatcher(None, text, quote, autojunk=False).find_longest_match()
    start = max(0, run.a - run.b)
    return text[start:start + len(quote)]


def match(graph: Graph, source_id: str, path: Path, before: int = 150, after: int = 150) -> list[tuple[str, bool, str]]:
    """Each quote recorded from a source, whether the page has it, and the text around it.

    The words being there does not show who said them, so the reader still has to look.
    """
    text = page_text(path)
    quotes = dict.fromkeys(s.quote for w in graph.works.values() for c in w.claims
                           for s in c.support if s.source == source_id and s.quote)
    result = []
    for quote in quotes:
        at = text.find(plain(quote))
        near = text[max(0, at - before):at + len(quote) + after] if at >= 0 else closest(plain(quote), text)
        result.append((quote, at >= 0, near))
    return result
