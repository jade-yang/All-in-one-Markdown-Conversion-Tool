import io
import re
import warnings
from typing import Any, BinaryIO, Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from .._base_converter import DocumentConverter, DocumentConverterResult
from .._stream_info import StreamInfo
from .._parser_limits import ParserLimits, read_stream_limited
from ._markdownify import _CustomMarkdownify

ACCEPTED_MIME_TYPE_PREFIXES = [
    "text/html",
    "application/xhtml",
]

ACCEPTED_FILE_EXTENSIONS = [
    ".html",
    ".htm",
]

# Elements that almost never contain the main document content. They are
# removed before conversion so navigation, ads and footers do not leak into the
# generated Markdown.
_NOISE_TAG_NAMES = {
    "script",
    "style",
    "noscript",
    "template",
    "svg",
    "canvas",
    "iframe",
    "nav",
    "footer",
    "aside",
    "form",
    "button",
    "dialog",
    "menu",
}

_NOISE_ROLES = {
    "navigation",
    "banner",
    "contentinfo",
    "complementary",
    "search",
    "dialog",
    "alertdialog",
    "menubar",
    "toolbar",
}

_NOISE_ATTR_RE = re.compile(
    r"(?:^|[\s_-])(?:"
    r"ad|ads|advert\w*|adsense|sponsor\w*|promo\w*|cookie\w*|consent|"
    r"newsletter|popup|modal|share|sharing|social|sidebar|breadcrumb\w*|"
    r"related|recommend\w*|navbar|nav|footer|masthead|site-header|"
    r"site-footer|skip-link|banner"
    r")(?:$|[\s_-])",
    re.IGNORECASE,
)


def extract_title(soup: BeautifulSoup) -> Optional[str]:
    """Return a cleaned page title from <title> or common metadata tags."""
    title = ""
    title_tag = soup.find("title")
    if title_tag is not None:
        title = title_tag.get_text(" ", strip=True)
    if not title:
        meta = soup.find("meta", attrs={"property": "og:title"}) or soup.find(
            "meta", attrs={"name": "title"}
        )
        if meta is not None:
            title = str(meta.get("content") or "").strip()
    title = re.sub(r"\s+", " ", title).strip()
    return title or None


def ensure_title_heading(markdown: str, title: Optional[str]) -> str:
    """Prepend the document title as an H1 when it is not already present."""
    markdown = (markdown or "").strip()
    if not title:
        return markdown
    normalized_title = re.sub(r"\s+", " ", title).strip()
    if not normalized_title:
        return markdown
    first_line = markdown.splitlines()[0].strip() if markdown else ""
    match = re.match(r"^#\s+(.*?)\s*#*$", first_line)
    if match:
        existing = re.sub(r"\s+", " ", match.group(1)).strip()
        if existing.casefold() == normalized_title.casefold() or (
            existing and normalized_title.casefold().startswith(existing.casefold())
        ):
            return markdown
    if markdown:
        return f"# {normalized_title}\n\n{markdown}"
    return f"# {normalized_title}"


def resolve_base_url(soup: BeautifulSoup, page_url: Optional[str]) -> str:
    base_url = (page_url or "").strip()
    base_tag = soup.find("base", href=True)
    if base_tag is not None:
        href = str(base_tag.get("href") or "").strip()
        if href:
            base_url = urljoin(base_url, href) if base_url else href
    return base_url


def strip_noise(soup: BeautifulSoup) -> None:
    """Remove non-content elements in place while preserving article structure."""
    for element in list(soup.find_all(list(_NOISE_TAG_NAMES))):
        if getattr(element, "decomposed", False):
            continue
        element.decompose()

    for element in list(soup.find_all(True)):
        if getattr(element, "decomposed", False) or element.parent is None:
            continue
        role = str(element.get("role") or "").strip().lower()
        if role in _NOISE_ROLES:
            element.decompose()
            continue
        marker = " ".join(
            [
                str(element.get("id") or ""),
                " ".join(str(name) for name in (element.get("class") or [])),
            ]
        ).strip()
        if marker and _NOISE_ATTR_RE.search(marker):
            element.decompose()
            continue
        if element.name == "header":
            # Page-level headers usually hold logos/search/navigation. Keep
            # headers that belong to an article/main block.
            if (
                element.find_parent(["article", "main"]) is None
                and element.find("h1") is None
            ):
                element.decompose()


def select_content_root(soup: BeautifulSoup, body_elm: Any) -> Any:
    """Choose the most likely main-content container, or fall back to body."""
    root = body_elm if body_elm is not None else soup
    if root is soup:
        return root

    main_elm = root.find("main") or root.find(attrs={"role": "main"})
    if main_elm is not None and len(main_elm.get_text(" ", strip=True)) >= 10:
        return main_elm

    articles = []
    for article in root.find_all("article"):
        text_len = len(article.get_text(" ", strip=True))
        if text_len >= 50:
            articles.append((text_len, article))
    if articles:
        best_len, best_article = max(articles, key=lambda item: item[0])
        body_len = len(root.get_text(" ", strip=True)) or 1
        if best_len >= 0.3 * body_len or best_len >= 200:
            return best_article

    return root


def convert_soup_to_markdown(
    root: Any,
    *,
    base_url: str = "",
    strict: bool = False,
    **kwargs: Any,
) -> str:
    """Convert a BeautifulSoup node to Markdown with recursion-safe fallback."""
    options = dict(kwargs)
    if base_url:
        options["base_url"] = base_url
    try:
        return _CustomMarkdownify(**options).convert_soup(root)
    except RecursionError:
        if strict:
            raise
        # Large or deeply-nested HTML can exceed Python's recursion limit
        # during markdownify's recursive DOM traversal.  Fall back to
        # BeautifulSoup's iterative get_text() so the caller still gets
        # usable plain-text content instead of raw HTML.
        warnings.warn(
            "HTML document is too deeply nested for markdown conversion "
            "(RecursionError). Falling back to plain-text extraction.",
            stacklevel=2,
        )
        return root.get_text("\n", strip=True)


class HtmlConverter(DocumentConverter):
    """Anything with content type text/html"""

    def accepts(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> bool:
        mimetype = (stream_info.mimetype or "").lower()
        extension = (stream_info.extension or "").lower()

        if extension in ACCEPTED_FILE_EXTENSIONS:
            return True

        for prefix in ACCEPTED_MIME_TYPE_PREFIXES:
            if mimetype.startswith(prefix):
                return True

        return False

    def convert(
        self,
        file_stream: BinaryIO,
        stream_info: StreamInfo,
        **kwargs: Any,  # Options to pass to the converter
    ) -> DocumentConverterResult:
        # Pop our own keyword before forwarding the rest to markdownify.
        # strict=True raises RecursionError instead of falling back to plain text.
        strict: bool = kwargs.pop("strict", False)

        # Parse only a bounded byte window; HTML DOM construction can amplify
        # the input size substantially.
        limits = kwargs.get("_parser_limits") or ParserLimits.from_env()
        content = read_stream_limited(file_stream, limits.max_html_bytes)
        # Let BeautifulSoup detect <meta charset>/BOM when no header charset was
        # supplied; passing None keeps its encoding sniffing enabled.
        soup = BeautifulSoup(content, "html.parser", from_encoding=stream_info.charset)

        title = extract_title(soup)
        base_url = resolve_base_url(soup, stream_info.url)

        # Remove javascript, styles, nav, ads, footers and similar noise.
        strip_noise(soup)

        body_elm = soup.find("body")
        if body_elm is None:
            head_elm = soup.find("head")
            if head_elm is not None:
                head_elm.decompose()

        content_root = select_content_root(soup, body_elm)

        webpage_text = convert_soup_to_markdown(
            content_root, base_url=base_url, strict=strict, **kwargs
        )
        if (
            not webpage_text.strip()
            and body_elm is not None
            and content_root is not body_elm
        ):
            # The heuristic container was empty (e.g. an empty <main> shell);
            # fall back to the cleaned body rather than returning nothing.
            webpage_text = convert_soup_to_markdown(
                body_elm, base_url=base_url, strict=strict, **kwargs
            )

        assert isinstance(webpage_text, str)

        # remove leading and trailing \n
        webpage_text = webpage_text.strip()
        webpage_text = ensure_title_heading(webpage_text, title)

        return DocumentConverterResult(
            markdown=webpage_text,
            title=title,
        )

    def convert_string(
        self, html_content: str, *, url: Optional[str] = None, **kwargs
    ) -> DocumentConverterResult:
        """
        Non-standard convenience method to convert a string to markdown.
        Given that many converters produce HTML as intermediate output, this
        allows for easy conversion of HTML to markdown.
        """
        return self.convert(
            file_stream=io.BytesIO(html_content.encode("utf-8")),
            stream_info=StreamInfo(
                mimetype="text/html",
                extension=".html",
                charset="utf-8",
                url=url,
            ),
            **kwargs,
        )
