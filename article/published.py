"""Read a published post back into ordered items: ``fetch_published(url)``.

Turning a published post into another medium (a narrated video, a podcast) needs its
text and *every image, in order, with its position in the text*, plus each paragraph's
links. :func:`fetch_published` fetches the page and :func:`parse_published` reads it
(offline, from saved HTML) into a :class:`PublishedPost`: ordered blocks, each a plain
``dict`` with a ``kind`` and an ``index``:

- ``heading``: ``level``, ``text``;
- ``paragraph``, ``quote``: ``text``, ``markdown`` (inline emphasis, links, code),
  ``links`` (``[{"text", "href"}]``), ``footnote_refs`` (the footnote ids it cites);
- ``list``: ``ordered``, ``items`` (each ``{"text", "markdown", "links"}``);
- ``image``: ``src`` (the original, with a CDN fetch wrapper removed), ``cdn_src``
  (what the page served), ``alt``, ``caption``, ``href`` (what the image links to),
  ``width``, ``height``, ``follows`` (the ``index`` of the block just above it, or
  ``None``), ``local_file`` (when ``assets_dir`` was given);
- ``footnote``: ``id``, ``text``, ``markdown``, ``links``;
- ``table``: ``rows`` (lists of cell texts); ``embed``: ``tag``, ``src`` (an iframe,
  video or audio, which a reader cannot turn into text);
- ``code``: ``text``; ``divider``.

:meth:`PublishedPost.to_markdown` renders the items as the Markdown that
``draft-substack`` consumes, so a round trip is possible.

Substack is read first (the post body is ``div.body.markup``; images are wrapped by
its CDN, ``/image/fetch/<options>/<url-encoded original>``); any page with an
``<article>`` or a ``<body>`` is read as plain HTML. The reader is the seam for other
platforms: the page fetch (``get_html=``), the image download (``download=``) and the
HTML-to-items step (``reader=``, a function ``(root, url) -> items``) are each one
replaceable argument.

Safety: the default fetchers read only ``http(s)`` URLs, refuse hosts that resolve to
a private, loopback or link-local address (also across redirects), cap what they read
(:data:`MAX_IMAGE_BYTES`) and accept images only. An image that fails to download gets
an ``error`` field and the rest carry on. Links with a scheme other than ``http``,
``https`` or ``mailto`` are kept as text only.

>>> html = '<div class="body markup"><h2>Hi</h2><p>A <a href="https://x.org">link</a>.</p></div>'
>>> post = parse_published(html, url="https://example.substack.com/p/hi")
>>> [(i["kind"], i["text"]) for i in post.items]
[('heading', 'Hi'), ('paragraph', 'A link.')]
>>> post.items[1]["links"]
[{'text': 'link', 'href': 'https://x.org'}]
"""

from __future__ import annotations

import ipaddress
import json
import re
import socket
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote, urljoin, urlparse

#: Elements with no end tag, and elements whose content is never part of a post.
_VOID = {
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
    "source",
    "wbr",
}
_SKIP = {
    "script",
    "style",
    "svg",
    "button",
    "form",
    "noscript",
    "template",
    "head",
    "nav",
    "header",
    "footer",
    "aside",
}
_EMBEDS = {"iframe", "video", "audio"}
#: Elements that end an open ``p`` when they start, and the list/table implied ends.
_CLOSES_P = {
    "p",
    "div",
    "ul",
    "ol",
    "blockquote",
    "pre",
    "table",
    "figure",
    "hr",
    "section",
    "article",
    *{f"h{n}" for n in range(1, 7)},
}
_BLOCK_TAGS = _CLOSES_P | {"li", "tr", "td", "th", "figcaption"}
_ALLOWED_SCHEMES = ("http", "https", "mailto")
MAX_DEPTH = 100
MAX_IMAGE_BYTES = 25 * 1024 * 1024
MAX_PAGE_BYTES = 10 * 1024 * 1024
MAX_REDIRECTS = 5
MAX_NAME_CHARS = 100
#: Class fragments of Substack's widgets (subscribe boxes, share buttons) inside a post body.
_WIDGET_CLASSES = (
    "subscription-widget",
    "button-wrapper",
    "subscribe-widget",
    "share-dialog",
)
_HEADINGS = {f"h{n}": n for n in range(1, 7)}
_INLINE_MARKS = {
    "strong": "**",
    "b": "**",
    "em": "*",
    "i": "*",
    "code": "`",
    "del": "~~",
    "s": "~~",
}
_BLOCKS = {"p", "ul", "ol", "blockquote", "pre", "hr", "figure", "img", *_HEADINGS}
#: ``https://substackcdn.com/image/fetch/<options>/<url-encoded original>``.
_CDN_FETCH = re.compile(
    r"/image/fetch/(?:[^/]*/)*?(https?(?:%3A|:)(?:%2F|/)(?:%2F|/).+)$", re.IGNORECASE
)
DFLT_TIMEOUT_S = 30
DFLT_USER_AGENT = "article-fetch-published (+https://github.com/thorwhalen/article)"


@dataclass
class _Node:
    tag: str
    attrs: dict = field(default_factory=dict)
    children: list = field(default_factory=list)  # _Node or str

    @property
    def classes(self) -> set:
        return set((self.attrs.get("class") or "").split())

    def find(self, pred) -> Optional["_Node"]:
        for node in self.walk():
            if pred(node):
                return node
        return None

    def walk(self) -> Iterator["_Node"]:
        pending = [iter(self.children)]
        while pending:
            for child in pending[-1]:
                if isinstance(child, _Node):
                    yield child
                    pending.append(iter(child.children))
                    break
            else:
                pending.pop()


class _TreeBuilder(HTMLParser):
    """A forgiving HTML tree: unclosed tags are closed by their parent's end tag."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = _Node("root")
        self._stack = [self.root]

    def _close_implied(self, tag):
        top = self._stack[-1].tag
        if tag in _CLOSES_P and top == "p":
            self._stack.pop()
        elif tag == "li":
            for depth in range(len(self._stack) - 1, 0, -1):
                if self._stack[depth].tag == "li":
                    del self._stack[depth:]
                    break
                if self._stack[depth].tag in ("ul", "ol"):
                    break
        elif tag in ("td", "th", "tr") and top in ("td", "th"):
            self._stack.pop()
            if tag == "tr" and self._stack[-1].tag == "tr":
                self._stack.pop()

    def handle_starttag(self, tag, attrs):
        self._close_implied(tag)
        node = _Node(tag, {k: v or "" for k, v in attrs})
        self._stack[-1].children.append(node)
        if tag not in _VOID and len(self._stack) < MAX_DEPTH:
            self._stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self._stack[-1].children.append(_Node(tag, {k: v or "" for k, v in attrs}))

    def handle_endtag(self, tag):
        for depth in range(len(self._stack) - 1, 0, -1):
            if self._stack[depth].tag == tag:
                del self._stack[depth:]
                return

    def handle_data(self, data):
        self._stack[-1].children.append(data)


def original_image_url(src: str) -> str:
    """The original image behind a Substack CDN fetch wrapper (others come back as they are).

    >>> original_image_url("https://substackcdn.com/image/fetch/w_1456,c_limit,f_auto/https%3A%2F%2Fbucket.s3.amazonaws.com%2Fpublic%2Fimages%2Fa.png")
    'https://bucket.s3.amazonaws.com/public/images/a.png'
    >>> original_image_url("https://example.org/a.png")
    'https://example.org/a.png'
    """
    m = _CDN_FETCH.search(src or "")
    return unquote(m.group(1)) if m else src


def _is_hidden(node: _Node) -> bool:
    return node.tag in _SKIP or any(
        w in cls for cls in node.classes for w in _WIDGET_CLASSES
    )


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>])")


def _escape(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text)


def _safe_href(href: str, base: str) -> Optional[str]:
    full = urljoin(base, href.strip())
    scheme = urlparse(full).scheme.lower()
    return full if scheme in _ALLOWED_SCHEMES or (not scheme and full) else None


def _md_href(href: str) -> str:
    return f"<{href}>" if re.search(r"[\s()<>]", href) else href


def _wrap(mark_open: str, inner: str, mark_close: str = "") -> str:
    """``inner`` inside marks, with its edge spaces kept outside them."""
    core = inner.strip()
    if not core:
        return inner
    lead, trail = (
        inner[: len(inner) - len(inner.lstrip())],
        inner[len(inner.rstrip()) :],
    )
    return f"{lead}{mark_open}{core}{mark_close or mark_open}{trail}"


def _inline(node: _Node, base: str, links: list, refs: list) -> tuple[str, str]:
    """``(plain text, inline markdown)`` of a node's content; collects links and footnote refs."""
    plain, md = [], []
    for child in node.children:
        if isinstance(child, str):
            text = re.sub(r"\s+", " ", child)
            plain.append(text)
            md.append(_escape(text))
            continue
        if _is_hidden(child):
            continue
        if child.tag == "br":
            plain.append("\n")
            md.append("\n")
        elif child.tag == "img":
            continue
        elif (
            child.tag in _BLOCK_TAGS
        ):  # a paragraph inside a quote, a footnote, an item
            inner_plain, inner_md = _inline(child, base, links, refs)
            plain.append("\n" + inner_plain + "\n")
            md.append("\n" + inner_md + "\n")
        elif child.tag == "a" and "footnote-anchor" in child.classes:
            number = _footnote_id(child)
            refs.append(number)
            md.append(f"[^{number}]")
        elif child.tag == "a" and child.attrs.get("href"):
            inner_plain, inner_md = _inline(child, base, links, refs)
            href = _safe_href(child.attrs["href"], base)
            plain.append(inner_plain)
            if href and inner_plain.strip():
                links.append({"text": inner_plain.strip(), "href": href})
                md.append(_wrap("[", inner_md, f"]({_md_href(href)})"))
            else:
                md.append(inner_md)
        else:
            inner_plain, inner_md = _inline(child, base, links, refs)
            mark = _INLINE_MARKS.get(child.tag, "")
            plain.append(inner_plain)
            if child.tag == "code":
                md.append(_wrap("`", inner_plain))
            else:
                md.append(_wrap(mark, inner_md) if mark else inner_md)
    return "".join(plain), "".join(md)


def _footnote_id(anchor: _Node) -> str:
    href = anchor.attrs.get("href", "") or anchor.attrs.get("id", "")
    m = re.search(r"(\d+)\s*$", href) or re.search(r"(\d+)", _text_of(anchor))
    if m:
        return m.group(1)
    label = re.sub(r"\W+", "", _text_of(anchor))
    return label or "note"


def _text_of(node: _Node) -> str:
    return "".join(
        c if isinstance(c, str) else ("" if _is_hidden(c) else _text_of(c))
        for c in node.children
    )


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", "\n", text)).strip()


def _text_block(kind: str, node: _Node, base: str) -> Optional[dict]:
    links, refs = [], []
    plain, md = _inline(node, base, links, refs)
    plain, md = _clean(plain), _clean(md)
    if not plain:
        return None
    block = {"kind": kind, "text": plain, "markdown": md, "links": links}
    if refs:
        block["footnote_refs"] = refs
    return block


def _image(img: _Node, container: _Node, base: str) -> Optional[dict]:
    attrs = {}
    try:
        loaded = json.loads(img.attrs.get("data-attrs") or "{}")
        attrs = loaded if isinstance(loaded, dict) else {}
    except ValueError:
        pass
    cdn_src = img.attrs.get("src") or ""
    data_src = attrs.get("src")
    src = (
        data_src if isinstance(data_src, str) and data_src else ""
    ) or original_image_url(cdn_src)
    if not src:
        return None
    caption_node = container.find(lambda n: n.tag == "figcaption")
    link = container.find(
        lambda n: n.tag == "a" and "image-link" in n.classes and n.attrs.get("href")
    )
    link = link or container.find(
        lambda n: n.tag == "a" and n.attrs.get("href") and n.find(lambda m: m is img)
    )
    alt = attrs.get("alt") if isinstance(attrs.get("alt"), str) else ""
    return {
        "kind": "image",
        "src": urljoin(base, src),
        "cdn_src": cdn_src or None,
        "alt": (img.attrs.get("alt") or alt or "").strip(),
        "caption": _clean(_text_of(caption_node)) if caption_node else "",
        "href": _safe_href(link.attrs["href"], base) if link else None,
        "width": _number(attrs.get("width") or img.attrs.get("width")),
        "height": _number(attrs.get("height") or img.attrs.get("height")),
    }


def _number(value) -> Optional[int]:
    try:
        return int(float(value))
    except (TypeError, ValueError, OverflowError):
        return None


def _images_in(
    node: _Node, base: str, *, container: Optional[_Node] = None
) -> Iterator[dict]:
    for img in (n for n in node.walk() if n.tag == "img"):
        block = _image(img, container or node, base)
        if block:
            yield block


def _has_block(node: _Node) -> bool:
    return any(
        n.tag in _BLOCK_TAGS
        or n.tag in _HEADINGS
        or n.tag in ("img", "table", *_EMBEDS)
        for n in node.walk()
    )


def _paragraph_parts(node: _Node, base: str) -> Iterator[dict]:
    """A paragraph's text and images, in the order they sit in it."""
    buffer: list = []

    def flush():
        if buffer:
            block = _text_block("paragraph", _Node("p", children=list(buffer)), base)
            buffer.clear()
            return [block] if block else []
        return []

    for child in node.children:
        if isinstance(child, _Node) and (
            child.tag == "img" or any(n.tag == "img" for n in child.walk())
        ):
            yield from flush()
            if child.tag != "img":
                bare = _Node(
                    child.tag,
                    child.attrs,
                    [
                        c
                        for c in child.children
                        if not (isinstance(c, _Node) and c.tag == "img")
                    ],
                )
                block = _text_block("paragraph", _Node("p", children=[bare]), base)
                if block:
                    yield block
            yield from _images_in(
                child if child.tag != "img" else _Node("x", children=[child]),
                base,
                container=child,
            )
        else:
            buffer.append(child)
    yield from flush()


def _table(node: _Node) -> Optional[dict]:
    rows = [
        [
            _clean(_text_of(c))
            for c in tr.children
            if isinstance(c, _Node) and c.tag in ("td", "th")
        ]
        for tr in node.walk()
        if tr.tag == "tr"
    ]
    rows = [r for r in rows if any(r)]
    return {"kind": "table", "rows": rows} if rows else None


def _blocks(node: _Node, base: str) -> Iterator[dict]:
    loose: list = []

    def flush():
        parts = (
            list(_paragraph_parts(_Node("p", children=list(loose)), base))
            if any(not isinstance(c, str) or c.strip() for c in loose)
            else []
        )
        loose.clear()
        return parts

    for child in node.children:
        if isinstance(child, str) or (
            isinstance(child, _Node)
            and not _is_hidden(child)
            and child.tag not in _BLOCK_TAGS
            and child.tag not in _HEADINGS
            and child.tag not in ("img", "table", "pre", *_EMBEDS)
            and not _has_block(child)
            and not child.classes & {"captioned-image-container", "footnote"}
        ):
            loose.append(child)
            continue
        yield from flush()
        if not isinstance(child, _Node) or _is_hidden(child):
            continue
        tag = child.tag
        if tag in _HEADINGS:
            block = _text_block("heading", child, base)
            if block:
                yield {**block, "level": _HEADINGS[tag]}
            yield from _images_in(child, base)
        elif tag == "p":
            yield from _paragraph_parts(child, base)
        elif tag in ("ul", "ol"):
            entries = [
                e
                for li in child.walk()
                if li.tag == "li"
                for e in [_text_block("item", li, base)]
                if e
            ]
            if entries:
                yield {
                    "kind": "list",
                    "ordered": tag == "ol",
                    "items": [
                        {
                            k: e[k]
                            for k in ("text", "markdown", "links", "footnote_refs")
                            if k in e
                        }
                        for e in entries
                    ],
                }
            yield from _images_in(child, base)
        elif tag == "blockquote":
            block = _text_block("quote", child, base)
            if block:
                yield block
            yield from _images_in(child, base)
        elif tag == "pre":
            yield {"kind": "code", "text": _text_of(child).strip("\n")}
        elif tag == "hr":
            yield {"kind": "divider"}
        elif tag == "table":
            block = _table(child)
            if block:
                yield block
        elif tag in _EMBEDS:
            src = child.attrs.get("src") or next(
                (
                    n.attrs.get("src")
                    for n in child.walk()
                    if n.tag == "source" and n.attrs.get("src")
                ),
                None,
            )
            if src:
                yield {"kind": "embed", "tag": tag, "src": urljoin(base, src)}
        elif tag == "img":
            block = _image(child, child, base)
            if block:
                yield block
        elif tag == "figure" or "captioned-image-container" in child.classes:
            yield from _images_in(child, base)
        elif "footnote" in child.classes and tag == "div":
            number = child.find(lambda n: "footnote-number" in n.classes)
            content = child.find(lambda n: "footnote-content" in n.classes) or child
            block = _text_block("footnote", content, base)
            if block:
                yield {**block, "id": _footnote_id(number) if number else "note"}
        else:
            yield from _blocks(child, base)
    yield from flush()


def _content_root(root: _Node) -> _Node:
    return (
        root.find(lambda n: {"body", "markup"} <= n.classes)
        or root.find(lambda n: n.tag == "article")
        or root.find(lambda n: n.tag == "body")
        or root
    )


def _read_items(root: _Node, url: str) -> list[dict]:
    return list(_blocks(_content_root(root), url))


def _meta(root: _Node, *names) -> Optional[str]:
    for n in root.walk():
        if n.tag == "meta" and (
            n.attrs.get("property") in names or n.attrs.get("name") in names
        ):
            return (n.attrs.get("content") or "").strip() or None
    return None


@dataclass
class PublishedPost:
    """A published post: its ``title``, ``url`` and the ordered ``items``."""

    url: str
    title: Optional[str]
    items: list[dict]
    author: Optional[str] = None
    published: Optional[str] = None
    subtitle: Optional[str] = None
    truncated: bool = False  # a paywall cuts the post: only its free part is here

    def of_kind(self, kind: str) -> list[dict]:
        """The items of one kind, in order."""
        return [i for i in self.items if i["kind"] == kind]

    @property
    def images(self) -> list[dict]:
        return self.of_kind("image")

    def to_markdown(self) -> str:
        """The post as Markdown, the form ``draft-substack`` reads.

        >>> post = PublishedPost("u", "T", [{"kind": "heading", "level": 2, "text": "H", "markdown": "H", "index": 0}])
        >>> post.to_markdown()
        '## H\\n'
        """
        out = []
        for item in self.items:
            kind = item["kind"]
            if kind == "heading":
                out.append(
                    "#" * item["level"] + " " + item["markdown"].replace("\n", " ")
                )
            elif kind == "paragraph":
                out.append(_line_start_safe(item["markdown"]))
            elif kind == "quote":
                out.append("\n".join("> " + ln for ln in item["markdown"].splitlines()))
            elif kind == "list":
                out.append(
                    "\n".join(
                        (f"{n}. " if item["ordered"] else "- ")
                        + e["markdown"].replace("\n", " ")
                        for n, e in enumerate(item["items"], 1)
                    )
                )
            elif kind == "code":
                fence = "`" * max(
                    3,
                    1
                    + max((len(r) for r in re.findall(r"`+", item["text"])), default=0),
                )
                out.append(f"{fence}\n{item['text']}\n{fence}")
            elif kind == "divider":
                out.append("---")
            elif kind == "table":
                rows = item["rows"]
                width = max(len(r) for r in rows)
                cells = [
                    [_escape(c).replace("|", "\\|") for c in r]
                    + [""] * (width - len(r))
                    for r in rows
                ]
                out.append(
                    "\n".join(
                        ["| " + " | ".join(cells[0]) + " |", "|" + " --- |" * width]
                        + ["| " + " | ".join(r) + " |" for r in cells[1:]]
                    )
                )
            elif kind == "image":
                target = item.get("local_file") or item["src"]
                title = (
                    f' "{item["caption"].replace(chr(34), chr(92) + chr(34))}"'
                    if item["caption"]
                    else ""
                )
                out.append(
                    f"![{item['alt'].replace(']', chr(92) + ']')}](<{target}>{title})"
                )
            elif kind == "embed":
                out.append(f"<{item['src']}>")
            elif kind == "footnote":
                out.append(f"[^{item['id']}]: {item['markdown'].replace(chr(10), ' ')}")
        return "\n\n".join(out) + "\n"


def _line_start_safe(markdown: str) -> str:
    """Escape a paragraph's line starts that Markdown would read as a list, heading or quote."""
    return re.sub(
        r"(?m)^(\s*)(\d+)([.)])(?=\s)",
        r"\1\2\\\3",
        re.sub(r"(?m)^(\s*)([#>+\-])(?=\s|#)", r"\1\\\2", markdown),
    )


def parse_published(
    html: str,
    *,
    url: str = "",
    assets_dir: Optional[str | Path] = None,
    download: Optional[Callable[[str], bytes]] = None,
    reader: Callable[[_Node, str], list] = None,
) -> PublishedPost:
    """Read a published post's HTML into a :class:`PublishedPost` (no network unless asked).

    ``reader(root, url) -> items`` replaces the HTML-to-items step (the default reads
    Substack's markup, or any ``<article>``/``<body>``).

    With ``assets_dir``, each image's original is downloaded there (``download(url) ->
    bytes``, by default an HTTP GET) and the item gets ``local_file``.
    """
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    root = builder.root
    items = list((reader or _read_items)(root, url))
    for index, item in enumerate(items):
        item["index"] = index
        if item["kind"] == "image":
            item["follows"] = index - 1 if index else None
    title_node = root.find(
        lambda n: n.tag == "h1" and "post-title" in n.classes
    ) or root.find(lambda n: n.tag == "h1")
    title = (_clean(_text_of(title_node)) if title_node else None) or _meta(
        root, "og:title", "twitter:title"
    )
    sub = root.find(lambda n: n.tag == "h3" and "subtitle" in n.classes)
    post = PublishedPost(
        url=url,
        title=title,
        items=items,
        author=_meta(root, "author", "article:author"),
        published=_meta(root, "article:published_time"),
        subtitle=_clean(_text_of(sub)) if sub else None,
        truncated=bool(
            root.find(lambda n: "paywall" in n.classes or "paywall-jump" in n.classes)
        ),
    )
    if assets_dir is not None:
        _download_images(post, Path(assets_dir), download or _http_bytes)
    return post


def _check_public_http(url: str) -> None:
    """Refuse anything but http(s) to a public address (private, loopback, link-local)."""
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError(f"only http(s) URLs are fetched, got {url!r}")
    for info in socket.getaddrinfo(
        parts.hostname, parts.port or 80, proto=socket.IPPROTO_TCP
    ):
        address = ipaddress.ip_address(info[4][0])
        if not address.is_global:
            raise ValueError(
                f"{parts.hostname} resolves to a non-public address; not fetched"
            )


def _http_get(url: str, *, max_bytes: int, image_only: bool = False):
    """GET with the safety rules: public hosts only (each redirect checked), a byte cap."""
    import httpx

    headers = {"User-Agent": DFLT_USER_AGENT}
    for _ in range(MAX_REDIRECTS + 1):
        _check_public_http(url)
        with httpx.stream("GET", url, timeout=DFLT_TIMEOUT_S, headers=headers) as reply:
            if reply.is_redirect:
                url = urljoin(url, reply.headers["location"])
                continue
            reply.raise_for_status()
            if image_only and not reply.headers.get("content-type", "").startswith(
                "image/"
            ):
                raise ValueError(f"not an image: {reply.headers.get('content-type')!r}")
            body = bytearray()
            for chunk in reply.iter_bytes():
                body += chunk
                if len(body) > max_bytes:
                    raise ValueError(f"more than {max_bytes} bytes; not read further")
            return bytes(body), reply.encoding or "utf-8"
    raise ValueError("too many redirects")


def _http_bytes(url: str) -> bytes:
    return _http_get(url, max_bytes=MAX_IMAGE_BYTES, image_only=True)[0]


def _http_html(url: str) -> str:
    body, encoding = _http_get(url, max_bytes=MAX_PAGE_BYTES)
    return body.decode(encoding, errors="replace")


def _download_images(post: PublishedPost, assets_dir: Path, download) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    for number, image in enumerate(post.images, 1):
        name = (Path(urlparse(image["src"]).path).name or f"image-{number}")[
            -MAX_NAME_CHARS:
        ]
        target = assets_dir / f"{number:03d}-{name}"
        try:
            target.write_bytes(download(image["src"]))
            image["local_file"] = str(target)
        except Exception as error:  # one bad image must not lose the post
            image["error"] = f"{type(error).__name__}: {error}"


def fetch_published(
    url: str,
    *,
    assets_dir: Optional[str | Path] = None,
    get_html: Callable[[str], str] = _http_html,
    download: Optional[Callable[[str], bytes]] = None,
) -> PublishedPost:
    """Fetch a published post and read it into ordered items.

    ``assets_dir`` downloads the images there. ``get_html(url) -> str`` and
    ``download(url) -> bytes`` are the network seams (tests and other callers pass their own).

    >>> post = fetch_published("https://x.substack.com/p/p", get_html=lambda u: "<article><p>Hello</p></article>")
    >>> post.items[0]["text"]
    'Hello'
    """
    return parse_published(
        get_html(url), url=url, assets_dir=assets_dir, download=download
    )
