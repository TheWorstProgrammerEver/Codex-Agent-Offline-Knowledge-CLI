from __future__ import annotations

from dataclasses import dataclass
from html import unescape
from html.parser import HTMLParser
import re
from typing import Any


_BLOCK_TAGS = {
    "address",
    "article",
    "aside",
    "blockquote",
    "br",
    "dd",
    "div",
    "dl",
    "dt",
    "figcaption",
    "figure",
    "footer",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "header",
    "hr",
    "li",
    "main",
    "nav",
    "ol",
    "p",
    "pre",
    "section",
    "table",
    "td",
    "th",
    "tr",
    "ul",
}
_SKIP_TAGS = {"script", "style", "noscript", "svg", "form"}
_VOID_TAGS = {
    "area",
    "base",
    "br",
    "col",
    "embed",
    "hr",
    "img",
    "input",
    "link",
    "meta",
    "param",
    "source",
    "track",
    "wbr",
}


@dataclass(frozen=True)
class ArticleExtract:
    title: str | None
    canonical_url: str | None
    text: str | None


def clean_text(parts: list[str] | str | None) -> str | None:
    if parts is None:
        return None
    raw = "".join(parts) if isinstance(parts, list) else parts
    lines = [" ".join(line.split()) for line in unescape(raw).splitlines()]
    text = "\n".join(line for line in lines if line)
    return text or None


def html_fragment_text(fragment: str) -> str | None:
    parser = _FragmentTextParser()
    parser.feed(fragment)
    return clean_text(parser.parts)


def parse_result_window(header: str | None) -> dict[str, Any]:
    if not header:
        return {}
    window = re.search(r"(\d[\d,]*)\s*-\s*(\d[\d,]*)", header)
    total = re.search(r"\bof\s+(\d[\d,]*)\b", header)
    query = re.search(r'for\s+"([^"]+)"', header)
    return {
        "raw": header,
        "start": int(window.group(1).replace(",", "")) if window else None,
        "end": int(window.group(2).replace(",", "")) if window else None,
        "reported_total": int(total.group(1).replace(",", "")) if total else None,
        "reported_query": query.group(1) if query else None,
    }


def parse_words(text: str | None) -> int | None:
    if not text:
        return None
    match = re.search(r"([\d,]+)\s+words?", text)
    if match:
        return int(match.group(1).replace(",", ""))
    return None


def parse_search_results(body: bytes) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    parser = _SearchHTMLParser()
    parser.feed(body.decode("utf-8", errors="replace"))
    return parser.results, parse_result_window(clean_text(parser.header_parts))


def extract_article(body: bytes) -> ArticleExtract:
    parser = _ArticleHTMLParser()
    parser.feed(body.decode("utf-8", errors="replace"))
    text = clean_text(parser.main_parts) or clean_text(parser.body_parts)
    return ArticleExtract(
        title=clean_text(parser.title_parts),
        canonical_url=parser.canonical_url,
        text=text,
    )


def _attrs(attrs: list[tuple[str, str | None]]) -> dict[str, str]:
    return {key.lower(): value or "" for key, value in attrs}


def _classes(attrs: dict[str, str]) -> set[str]:
    return {item.strip() for item in attrs.get("class", "").split() if item.strip()}


class _FragmentTextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() in _BLOCK_TAGS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


class _SearchHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.header_depth: int | None = None
        self.results_depth: int | None = None
        self.item_depth: int | None = None
        self.capture_stack: list[tuple[str, int]] = []
        self.header_parts: list[str] = []
        self.current: dict[str, Any] | None = None
        self.results: list[dict[str, Any]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.depth += 1
        tag = tag.lower()
        is_void = tag in _VOID_TAGS
        attr_map = _attrs(attrs)
        classes = _classes(attr_map)

        if tag == "div" and "header" in classes:
            self.header_depth = self.depth
        if tag == "div" and "results" in classes:
            self.results_depth = self.depth
        if self.results_depth is not None and tag == "li" and self.current is None:
            self.item_depth = self.depth
            self.current = {
                "href": None,
                "title_parts": [],
                "snippet_parts": [],
                "book_title_parts": [],
                "info_parts": [],
            }

        if self.current is None:
            if is_void:
                self.depth = max(0, self.depth - 1)
            return
        if tag == "a" and self.current["href"] is None and attr_map.get("href"):
            self.current["href"] = attr_map["href"]
            self.capture_stack.append(("title_parts", self.depth))
        elif tag == "cite":
            self.capture_stack.append(("snippet_parts", self.depth))
        elif tag == "div" and "book-title" in classes:
            self.capture_stack.append(("book_title_parts", self.depth))
        elif tag == "div" and "informations" in classes:
            self.capture_stack.append(("info_parts", self.depth))
        if is_void:
            self.depth = max(0, self.depth - 1)

    def handle_endtag(self, tag: str) -> None:
        if self.current is not None and self.item_depth == self.depth:
            self._finish_current()
        while self.capture_stack and self.capture_stack[-1][1] == self.depth:
            self.capture_stack.pop()
        if self.header_depth == self.depth:
            self.header_depth = None
        if self.results_depth == self.depth:
            self.results_depth = None
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data: str) -> None:
        if self.header_depth is not None:
            self.header_parts.append(data)
        if self.current is not None and self.capture_stack:
            self.current[self.capture_stack[-1][0]].append(data)

    def _finish_current(self) -> None:
        assert self.current is not None
        href = self.current.get("href")
        if href:
            info_text = clean_text(self.current["info_parts"])
            self.results.append(
                {
                    "title": clean_text(self.current["title_parts"]),
                    "url_path": href,
                    "snippet": clean_text(self.current["snippet_parts"]),
                    "book_title": clean_text(self.current["book_title_parts"]),
                    "word_count": parse_words(info_text),
                }
            )
        self.current = None
        self.item_depth = None


class _ArticleHTMLParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.skip_depths: list[int] = []
        self.title_depth: int | None = None
        self.body_depth: int | None = None
        self.main_depth: int | None = None
        self.title_parts: list[str] = []
        self.body_parts: list[str] = []
        self.main_parts: list[str] = []
        self.canonical_url: str | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.depth += 1
        tag = tag.lower()
        is_void = tag in _VOID_TAGS
        attr_map = _attrs(attrs)
        classes = _classes(attr_map)
        if tag == "link" and self._is_canonical(attr_map):
            self.canonical_url = attr_map.get("href") or self.canonical_url

        if tag in _SKIP_TAGS or "kiwix" in classes or attr_map.get("id") == "kiwixtoolbar":
            self.skip_depths.append(self.depth)
            if is_void:
                self.skip_depths.pop()
                self.depth = max(0, self.depth - 1)
            return

        if tag == "title":
            self.title_depth = self.depth
        elif tag == "body":
            self.body_depth = self.depth
        elif tag in {"main", "article"} and self.main_depth is None:
            self.main_depth = self.depth

        if tag in _BLOCK_TAGS:
            self._append_text("\n")
        if is_void:
            self.depth = max(0, self.depth - 1)

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if not self.skip_depths and tag in _BLOCK_TAGS:
            self._append_text("\n")
        if self.title_depth == self.depth:
            self.title_depth = None
        if self.main_depth == self.depth:
            self.main_depth = None
        if self.body_depth == self.depth:
            self.body_depth = None
        if self.skip_depths and self.skip_depths[-1] == self.depth:
            self.skip_depths.pop()
        self.depth = max(0, self.depth - 1)

    def handle_data(self, data: str) -> None:
        if self.skip_depths:
            return
        if self.title_depth is not None:
            self.title_parts.append(data)
        self._append_text(data)

    def _append_text(self, value: str) -> None:
        if self.skip_depths:
            return
        if self.main_depth is not None:
            self.main_parts.append(value)
        elif self.body_depth is not None:
            self.body_parts.append(value)

    def _is_canonical(self, attrs: dict[str, str]) -> bool:
        rel = {item.strip().lower() for item in attrs.get("rel", "").split()}
        return "canonical" in rel
