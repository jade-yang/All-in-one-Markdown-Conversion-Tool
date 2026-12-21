import io

import pytest

from markitdown import StreamInfo
from markitdown.converters import HtmlConverter
from markitdown.converters._wikipedia_converter import (
    WikipediaConverter,
    is_wikipedia_url,
)


def test_html_conversion_preserves_structure_and_resolves_links():
    html = """
    <html>
      <head>
        <title>Sample Article</title>
        <base href="https://example.org/docs/">
        <style>.hidden { display: none; }</style>
        <script>window.analytics = 1;</script>
      </head>
      <body>
        <nav><a href="/home">Home</a></nav>
        <div class="cookie-banner">Accept cookies</div>
        <main>
          <article>
            <h1>Sample Article</h1>
            <p>Intro with <a href="guide.html">a relative link</a> and
               <a href="https://external.example/x">an external link</a>.</p>
            <h2>Details</h2>
            <h3>Nested heading</h3>
            <ul>
              <li>First item</li>
              <li>Second item</li>
            </ul>
            <ol>
              <li>Step one</li>
              <li>Step two</li>
            </ol>
            <table>
              <thead><tr><th>Name</th><th>Value</th></tr></thead>
              <tbody><tr><td>Alpha</td><td>1</td></tr></tbody>
            </table>
            <pre><code>print("hello")</code></pre>
            <blockquote>Quoted text</blockquote>
            <img src="../images/pic.png" alt="Diagram">
          </article>
        </main>
        <aside>Related links</aside>
        <footer>Copyright notice</footer>
      </body>
    </html>
    """
    result = HtmlConverter().convert_string(
        html, url="https://example.org/docs/page.html"
    )
    md = result.markdown

    assert result.title == "Sample Article"
    assert md.startswith("# Sample Article")
    assert "## Details" in md
    assert "### Nested heading" in md
    assert "[a relative link](https://example.org/docs/guide.html)" in md
    assert "[an external link](https://external.example/x)" in md
    assert "First item" in md and "Second item" in md
    assert "Step one" in md and "Step two" in md
    assert "| Name" in md and "Alpha" in md
    assert 'print("hello")' in md
    assert "> Quoted text" in md
    assert "![Diagram](https://example.org/images/pic.png)" in md
    assert "Accept cookies" not in md
    assert "Copyright notice" not in md
    assert "Related links" not in md
    assert "window.analytics" not in md


def test_html_conversion_respects_response_charset():
    html = "<html><head><title>中文标题</title></head><body><h1>中文标题</h1><p>你好，世界</p></body></html>"
    data = html.encode("gbk")
    result = HtmlConverter().convert(
        io.BytesIO(data),
        StreamInfo(
            extension=".html",
            mimetype="text/html; charset=gbk",
            charset="gbk",
            url="https://example.com/zh",
        ),
    )
    assert "中文标题" in result.markdown
    assert "你好，世界" in result.markdown


def test_html_conversion_detects_meta_charset_without_header():
    html = '<html><head><meta charset="gbk"><title>编码</title></head><body><p>自动检测</p></body></html>'
    result = HtmlConverter().convert(
        io.BytesIO(html.encode("gbk")),
        StreamInfo(extension=".html", mimetype="text/html"),
    )
    assert "编码" in result.markdown
    assert "自动检测" in result.markdown


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://en.wikipedia.org/wiki/Markdown", True),
        ("https://wikipedia.org/", True),
        ("http://zh.wikipedia.org/wiki/测试", True),
        ("https://en.wikipedia.org.evil.com/wiki/Markdown", False),
        ("https://evilwikipedia.org/wiki/Markdown", False),
        ("ftp://en.wikipedia.org/wiki/Markdown", False),
        ("https://example.com/wiki/Markdown", False),
        ("", False),
    ],
)
def test_is_wikipedia_url_matches_backend_detection_rules(url, expected):
    assert is_wikipedia_url(url) is expected


def test_wikipedia_converter_requires_wikipedia_html():
    converter = WikipediaConverter()
    info = StreamInfo(
        extension=".html",
        mimetype="text/html",
        url="https://en.wikipedia.org/wiki/Markdown",
    )
    assert converter.accepts(io.BytesIO(b""), info)
    assert not converter.accepts(
        io.BytesIO(b""),
        StreamInfo(
            extension=".html", mimetype="text/html", url="https://example.com/a"
        ),
    )
    assert not converter.accepts(
        io.BytesIO(b""),
        StreamInfo(
            extension=".pdf",
            mimetype="application/pdf",
            url="https://en.wikipedia.org/wiki/A",
        ),
    )


def test_wikipedia_converter_extracts_content_and_falls_back():
    html = """
    <html><head><title>Markdown - Wikipedia</title></head>
    <body>
      <nav>Main menu</nav>
      <h1 id="firstHeading">Markdown</h1>
      <div id="mw-content-text">
        <div class="mw-parser-output">
          <p><b>Markdown</b> is a <a href="/wiki/Lightweight_markup_language">lightweight markup language</a>.</p>
          <h2>History</h2>
          <ul><li>Created in 2004</li></ul>
          <table><tr><th>Year</th><th>Event</th></tr><tr><td>2004</td><td>Released</td></tr></table>
          <pre><code># Heading</code></pre>
          <blockquote>Example quote</blockquote>
          <img src="/static/images/logo.svg" alt="Logo">
          <div class="navbox">Navigation box noise</div>
          <span class="mw-editsection">[edit]</span>
        </div>
      </div>
      <div class="printfooter">Retrieved from Wikipedia</div>
    </body></html>
    """
    info = StreamInfo(
        extension=".html",
        mimetype="text/html",
        url="https://en.wikipedia.org/wiki/Markdown",
    )
    result = WikipediaConverter().convert(io.BytesIO(html.encode("utf-8")), info)
    md = result.markdown

    assert result.title == "Markdown"
    assert md.startswith("# Markdown")
    assert "**Markdown**" in md
    assert "(https://en.wikipedia.org/wiki/Lightweight_markup_language)" in md
    assert "## History" in md
    assert "Created in 2004" in md
    assert "| Year" in md and "Released" in md
    assert "# Heading" in md
    assert "> Example quote" in md
    assert "![Logo](https://en.wikipedia.org/static/images/logo.svg)" in md
    assert "Navigation box noise" not in md
    assert "[edit]" not in md
    assert "Main menu" not in md
    assert "Retrieved from Wikipedia" not in md


def test_wikipedia_converter_falls_back_to_generic_body_when_container_missing():
    html = """
    <html><head><title>Portal</title></head>
    <body>
      <nav>Site navigation</nav>
      <main><h1>Portal Home</h1><p>Welcome to the portal with useful content.</p></main>
      <footer>Footer links</footer>
    </body></html>
    """
    info = StreamInfo(
        extension=".html",
        mimetype="text/html",
        url="https://en.wikipedia.org/wiki/Portal",
    )
    result = WikipediaConverter().convert(io.BytesIO(html.encode("utf-8")), info)
    assert "Portal Home" in result.markdown
    assert "Welcome to the portal" in result.markdown
    assert "Site navigation" not in result.markdown
    assert "Footer links" not in result.markdown
