import re
from typing import Any, BinaryIO, Optional
from urllib.parse import urlsplit

import bs4
from bs4 import BeautifulSoup

from .._base_converter import DocumentConverter, DocumentConverterResult
from .._stream_info import StreamInfo
from .._parser_limits import ParserLimits, read_stream_limited
from ._html_converter import (
    convert_soup_to_markdown,
    ensure_title_heading,
    extract_title,
    resolve_base_url,
    select_content_root,
    strip_noise,
)

ACCEPTED_MIME_TYPE_PREFIXES = [
    "text/html",
    "application/xhtml",
]

ACCEPTED_FILE_EXTENSIONS = [
    ".html",
    ".htm",
]

_EXTRA_NOISE_SELECTORS = [
    ".mw-editsection",
    ".navbox",
    ".vertical-navbox",
    ".navigation-not-searchable",
    ".mw-jump-link",
    ".printfooter",
    ".catlinks",
    ".mw-hidden-catlinks",
    ".mw-empty-elt",
]


def is_wikipedia_url(url: str) -> bool:
    """Return True for http(s) URLs on wikipedia.org or any subdomain."""
    if not url:
        return False
    try:
        parsed = urlsplit(url)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https"):
        return False
    hostname = (parsed.hostname or "").rstrip(".").lower()
    return hostname == "wikipedia.org" or hostname.endswith(".wikipedia.org")


class WikipediaConverter(DocumentConverter):
    """Handle Wikipedia pages separately, focusing only on the main document content."""

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> bool:
        """
        Make sure we're dealing with HTML content *from* Wikipedia.
        """
        url = stream_info.url or ""
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()

        if not is_wikipedia_url(url):
            # Not a Wikipedia URL
            return False

        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True

        for prefix in ACCEPTED_MIME_TYPE_PREFIXES:
            if mimetype.startswith(prefix):
                return True

        # Not HTML content
        return False

    @staticmethod
    def _find_title(soup: BeautifulSoup) -> Optional[str]:
        selectors = [
            ("span", {"class": "mw-page-title-main"}),
            ("h1", {"id": "firstHeading"}),
            ("h1", {"class": "firstHeading"}),
            ("h1", {}),
        ]
        for name, attrs in selectors:
            element = soup.find(name, attrs=attrs) if attrs else soup.find(name)
            if isinstance(element, bs4.Tag):
                text = re.sub(r"\s+", " ", element.get_text(" ", strip=True)).strip()
                if text:
                    return text
        title = extract_title(soup)
        if title:
            return re.sub(r"\s*[-–—]\s*Wikipedia\s*$", "", title).strip() or title
        return None

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> DocumentConverterResult:
        # Parse only a bounded HTML byte window.
        limits = kwargs.get("_parser_limits") or ParserLimits.from_env()
        content = read_stream_limited(file_stream, limits.max_html_bytes)
        soup = BeautifulSoup(
            content, "html.parser", from_encoding=stream_info.charset
        )

        main_title = self._find_title(soup)
        base_url = resolve_base_url(soup, stream_info.url)

        # Remove scripts/styles/navigation/ads and Wikipedia-specific chrome.
        strip_noise(soup)
        for selector in _EXTRA_NOISE_SELECTORS:
            for element in list(soup.select(selector)):
                if not getattr(element, "decomposed", False):
                    element.decompose()

        # Print only the main content
        body_elm = soup.find("div", {"id": "mw-content-text"})
        if body_elm is None:
            body_elm = soup.find("div", {"id": "bodyContent"}) or soup.find(
                "main", {"id": "content"}
            )

        webpage_text = ""
        if body_elm is not None:
            webpage_text = convert_soup_to_markdown(
                body_elm, base_url=base_url, **kwargs
            ).strip()

        if not webpage_text:
            # The specialized selector was missing or empty (portal pages,
            # layout changes, etc.). Fall back to the generic HTML extraction
            # path so the page can still be converted.
            body_tag = soup.find("body") or soup
            content_root = select_content_root(soup, body_tag)
            webpage_text = convert_soup_to_markdown(
                content_root, base_url=base_url, **kwargs
            ).strip()
            if (
                not webpage_text
                and content_root is not body_tag
            ):
                webpage_text = convert_soup_to_markdown(
                    body_tag, base_url=base_url, **kwargs
                ).strip()

        webpage_text = ensure_title_heading(webpage_text, main_title)

        return DocumentConverterResult(
            markdown=webpage_text,
            title=main_title,
        )
