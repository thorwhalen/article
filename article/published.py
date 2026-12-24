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
  video or audio, which a reader cannot turn into text; or a Substack component such
  as a tweet or a linked post, with its ``text``, ``author`` and ``name``, its
  ``photos`` (``[{"src", "alt"}]``) and a quoted post's ``quote`` (the same fields));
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

import codecs
import ipaddress
import html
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
META_SCAN_BYTES = 4096  # where a page's <meta charset> is looked for
#: Codec names (as ``codecs.lookup`` gives them) of the encodings the web uses.
_WEB_CODECS = re.compile(
    r"utf-8|utf-16(-le|-be)?|cp125[0-8]|cp874|cp866|iso8859-([2-9]|1[0-6])|koi8-[ru]"
    r"|mac-(roman|cyrillic)|gbk|gb2312|gb18030|big5(hkscs)?|euc_jp|iso2022_jp|shift_jis"
    r"|cp932|euc_kr|cp949"
)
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


def _visible(node: _Node) -> Iterator[_Node]:
    """``node``'s descendants, skipping hidden subtrees (``noscript`` copies, buttons, widgets)."""
    for child in node.children:
        if isinstance(child, _Node) and not _is_hidden(child):
            yield child
            yield from _visible(child)


def _visible_images(root: _Node) -> Iterator[tuple]:
    """``(img, path)`` for each visible image under ``root``, ``path`` running from
    ``root`` (included) to the image's parent; one shared walk, so a container with
    many images costs one pass."""
    path = [root]

    def walk(node):
        for child in node.children:
            if isinstance(child, _Node) and not _is_hidden(child):
                if child.tag == "img":
                    yield child, list(path)
                path.append(child)
                yield from walk(child)
                path.pop()

    yield from walk(root)


#: Substack components that are not prose (tweets, linked posts, players, polls): one
#: embed each. Named, not matched by suffix: prose also comes in components.
_COMPONENT_EMBED = re.compile(
    r"^(Twitter|Tweet|Bluesky|Instagram|TikTok|Threads|Youtube|Vimeo|Spotify|Soundcloud"
    r"|Poll)|Embed$"
)


def _component_embed(node: _Node, base: str) -> Optional[dict]:
    """A Substack component (``data-component-name``) that is not prose, as one embed.

    The name may sit on an outer ``a`` (its ``href`` the link) with the ``data-attrs``
    on an inner element, so both are looked for in the subtree."""
    name = node.attrs.get("data-component-name") or ""
    if not _COMPONENT_EMBED.search(name):
        return None
    holder = (
        node
        if node.attrs.get("data-attrs")
        else node.find(lambda n: n.attrs.get("data-attrs"))
    )
    try:
        attrs = json.loads((holder.attrs.get("data-attrs") if holder else None) or "{}")
    except ValueError:
        attrs = {}
    attrs = attrs if isinstance(attrs, dict) else {}
    media = node.find(lambda n: n.tag in (*_EMBEDS, "source") and n.attrs.get("src"))
    anchors = [n for n in node.walk() if n.tag == "a" and n.attrs.get("href")]
    # a post's own link before a profile link (a tweet's author)
    anchor = next((a for a in anchors if "/status/" in a.attrs["href"]), None) or next(
        iter(anchors), None
    )
    candidates = [
        *(attrs.get(k) for k in ("url", "canonical_url", "href")),
        node.attrs.get("href"),
        node.attrs.get("src"),
        media.attrs.get("src") if media else None,
        anchor.attrs.get("href") if anchor else None,
    ]
    src = next(
        (
            safe
            for c in candidates
            if isinstance(c, str) and c.strip()
            for safe in [_safe_href(c, base)]
            if safe
        ),
        None,
    )
    if not attrs:  # a linked-post card: its visible title, byline and cover
        embed = {
            "kind": "embed",
            "tag": name,
            "src": src,
            "text": _paragraphs(
                "\n\n".join(
                    line
                    for line in _block_lines(node).splitlines()
                    if line.strip() not in _CARD_CHROME
                )
            ),
        }
        covers = [
            {"src": safe, "alt": (img.attrs.get("alt") or "").strip()}
            for img, _ in _visible_images(node)
            for safe in [_photo_src(_image_source(img, {}), base)]
            if safe
        ]
        if covers:
            embed["photos"] = covers
        return embed
    embed = {"kind": "embed", "tag": name, "src": src, **_post_fields(attrs, base)}
    quoted = attrs.get("quoted_tweet")
    if isinstance(quoted, dict) and isinstance(quoted.get("full_text"), str):
        embed["quote"] = _post_fields(quoted, base)
    return embed


def _block_lines(node: _Node) -> str:
    """``node``'s visible text with a line break after each block element."""
    out = []
    for child in node.children:
        if isinstance(child, str):
            out.append(child)
        elif not _is_hidden(child):
            out.append(_block_lines(child))
            if child.tag in _BLOCK_TAGS or child.tag in _HEADINGS or child.tag == "div":
                out.append("\n")
    return "".join(out)


#: Lines of a linked-post card that are its chrome, not its content.
_CARD_CHROME = {"Read full story", "·", ""}


def _post_fields(attrs: dict, base: str) -> dict:
    """A tweet's (or quoted tweet's) text, author, name and photos from its
    ``data-attrs``; the text is HTML-unescaped (Twitter escapes ``&``, ``<``, ``>``)."""

    def string(key):
        value = attrs.get(key)
        return html.unescape(value) if isinstance(value, str) else ""

    text = next((string(k) for k in ("full_text", "text", "title") if string(k)), "")
    photos = attrs.get("photos")
    fields = {
        "text": _paragraphs(text),
        "author": string("username") or None,
        "name": string("name") or None,
        "photos": [
            {
                "src": safe,
                "alt": html.unescape(p.get("alt_text") or "")
                if isinstance(p.get("alt_text"), str)
                else "",
            }
            for p in (photos if isinstance(photos, list) else [])
            if isinstance(p, dict)
            for url in [p.get("img_url") or p.get("url") or p.get("src")]
            if isinstance(url, str)
            for safe in [_photo_src(url, base)]
            if safe
        ],
    }
    return {k: v for k, v in fields.items() if v}


_SRCSET = re.compile(r"(\S+)(?:\s+(\d+(?:\.\d+)?)[wx])?\s*(?:,|$)")


def _image_source(img: _Node, attrs: dict) -> str:
    """Where an image really is: Substack's ``data-attrs``, a lazy-load attribute, a
    ``src`` that is not a ``data:`` placeholder, then the widest ``srcset`` candidate."""
    for value in (
        attrs.get("src"),
        img.attrs.get("data-src"),
        img.attrs.get("data-original"),
        img.attrs.get("src"),
    ):
        if isinstance(value, str) and value.strip() and not value.startswith("data:"):
            return value.strip()
    srcset = img.attrs.get("srcset") or img.attrs.get("data-srcset") or ""
    candidates = [  # a URL may hold commas (CDN options): only ", " or "<size>," ends one
        (float(size or 0), url)
        for url, size in _SRCSET.findall(srcset)
        if not url.startswith("data:")
    ]
    return max(candidates)[1] if candidates else ""


_MD_SPECIAL = re.compile(r"([\\`*_\[\]<>])")


def _escape(text: str) -> str:
    return _MD_SPECIAL.sub(r"\\\1", text)


def _safe_href(href: str, base: str) -> Optional[str]:
    full = urljoin(base, href.strip())
    scheme = urlparse(full).scheme.lower()
    return full if scheme in _ALLOWED_SCHEMES or (not scheme and full) else None


def _photo_src(src: str, base: str) -> Optional[str]:
    """A card cover's or tweet photo's address; ``None`` for no source (which would
    otherwise resolve to the page's own URL)."""
    src = original_image_url(src.strip()).strip()
    safe = _safe_href(src, base) if src else None
    if safe and safe.rstrip("#?") == base.split("#")[0].rstrip("#?"):
        return None
    return safe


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
        c
        if isinstance(c, str)
        else ("" if _is_hidden(c) else "\n" if c.tag == "br" else _text_of(c))
        for c in node.children
    )


def _clean(text: str) -> str:
    return re.sub(r"[ \t]+", " ", re.sub(r"\s*\n\s*", "\n", text)).strip()


def _one_line(text: str) -> str:
    """``text`` with every run of whitespace, source line breaks included, as one space."""
    return " ".join(text.split())


def _paragraphs(text: str) -> str:
    """Like :func:`_clean`, but a blank line between paragraphs is kept."""
    return "\n\n".join(p for p in (_clean(b) for b in re.split(r"\n\s*\n", text)) if p)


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


def _image(
    img: _Node,
    container: _Node,
    base: str,
    *,
    path: Optional[list] = None,
    alone: bool = True,
    found: Optional[dict] = None,
) -> Optional[dict]:
    """An image item. ``path``: the nodes from ``container`` to the image's parent;
    ``alone``: whether it is the container's only image (so the container's caption is its)."""
    attrs = {}
    try:
        loaded = json.loads(img.attrs.get("data-attrs") or "{}")
        attrs = loaded if isinstance(loaded, dict) else {}
    except ValueError:
        pass
    served = img.attrs.get("src") or ""
    cdn_src = "" if served.startswith("data:") else served
    src = original_image_url(_image_source(img, attrs))
    if not src:
        return None
    path = path or [container]
    # its own figure (a gallery or a list holds several), else the container if it is alone there
    own = next(
        (
            n
            for n in reversed(path)
            if n.tag == "figure" or "captioned-image-container" in n.classes
        ),
        None,
    )
    scope = own or (container if alone else None)
    found = (
        {} if found is None else found
    )  # a scope's caption and image link, looked up once
    if scope is not None and id(scope) not in found:
        found[id(scope)] = (
            scope.find(lambda n: n.tag == "figcaption"),
            scope.find(
                lambda n: (
                    n.tag == "a" and "image-link" in n.classes and n.attrs.get("href")
                )
            ),
        )
    caption_node, image_link = found[id(scope)] if scope is not None else (None, None)
    link = next(
        (n for n in reversed(path) if n.tag == "a" and n.attrs.get("href")), None
    )
    link = link or image_link
    alt = attrs.get("alt") if isinstance(attrs.get("alt"), str) else ""
    return {
        "kind": "image",
        "src": urljoin(base, src),
        "cdn_src": cdn_src or None,
        "alt": (img.attrs.get("alt") or alt or "").strip(),
        "caption": _one_line(_text_of(caption_node)) if caption_node else "",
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
    container = container or node
    images = list(_visible_images(node))
    scopes: dict = {}
    for img, path in images:
        if container is not node:  # the path starts at the container
            path = path[path.index(container) :] if container in path else [container]
        block = _image(
            img, container, base, path=path, alone=len(images) <= 1, found=scopes
        )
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
            child.tag == "img" or any(n.tag == "img" for n in _visible(child))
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


def _list_items(lst: _Node) -> Iterator[_Node]:
    """A list's own ``li``, through wrappers (``div``, ``span``, a stray inner list);
    an ``li``'s own sub-list stays in that item."""
    for child in lst.children:
        if isinstance(child, _Node) and not _is_hidden(child):
            if child.tag == "li":
                yield child
            else:  # a wrapper, or a list put straight into a list (pasted HTML)
                yield from _list_items(child)


def _table(node: _Node) -> Optional[dict]:
    rows = [
        [
            _one_line(_text_of(c))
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
            and not _component_embed(child, base)
        ):
            loose.append(child)
            continue
        yield from flush()
        if not isinstance(child, _Node) or _is_hidden(child):
            continue
        tag = child.tag
        embed = _component_embed(child, base)
        if embed:
            if embed["src"] or embed.get("text") or embed.get("photos"):  # else chrome
                yield embed
        elif tag in _HEADINGS:
            block = _text_block("heading", child, base)
            if block:
                yield {**block, "level": _HEADINGS[tag]}
            yield from _images_in(child, base)
        elif tag == "p":
            yield from _paragraph_parts(child, base)
        elif tag in ("ul", "ol"):
            entries = [  # its own items: a nested list stays inside its parent item
                e
                for li in _list_items(child)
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
                out.append(f"![{_md_alt(item['alt'])}](<{target}>{title})")
            elif kind == "embed":
                out.append(_embed_markdown(item))
            elif kind == "footnote":
                out.append(f"[^{item['id']}]: {item['markdown'].replace(chr(10), ' ')}")
        return "\n\n".join(out) + "\n"


def _embed_markdown(item: dict) -> str:
    """An embed as Markdown: its post as a quote (``**Name** @user:`` first), a quoted
    post as a nested quote, photos as images, then its link."""

    def quote(post: dict, depth: int) -> list:
        mark = "> " * depth
        who = " ".join(
            w
            for w in (
                f"**{_escape(post['name'])}**" if post.get("name") else "",
                f"@{_escape(post['author'])}" if post.get("author") else "",
            )
            if w
        )
        body = [
            f"{mark}{_line_start_safe(_escape(line))}" if line else mark.rstrip()
            for line in (post.get("text") or "").splitlines()
        ]
        head = [f"{mark}{who}:" if body else f"{mark}{who}"] if who else []
        block = ["\n".join(head + body)] if head or body else []
        return block + [
            f"{mark}![{_md_alt(p['alt'])}](<{p['src']}>)"
            for p in post.get("photos") or []
        ]

    parts = quote(item, 1)
    if item.get("quote"):
        parts += quote(item["quote"], 2)
    if item.get("src"):
        parts.append(f"<{item['src']}>")
    return "\n\n".join(parts)


def _md_alt(alt: str) -> str:
    """An image's alt text for ``![alt](...)``: one line, brackets and backslashes escaped."""
    return re.sub(r"([\\\[\]])", r"\\\1", " ".join(alt.split()))


def _line_start_safe(markdown: str) -> str:
    """Escape a paragraph's line starts that Markdown would read as a list, heading or
    quote, or as a heading underline (a line of only ``-`` or ``=``)."""
    markdown = re.sub(r"(?m)^(\s*)([-=])(?=[-=\s]*$)", r"\1\\\2", markdown)
    return re.sub(
        r"(?m)^(\s*)(\d+)([.)])(?=\s)",
        r"\1\2\\\3",
        re.sub(r"(?m)^(\s*)([#>+\-])(?=\s|#)", r"\1\\\2", markdown),
    )


class _Page(str):
    """A fetched page's text that remembers where it really came from (after redirects)."""

    def __new__(cls, text: str, final_url: str):
        page = super().__new__(cls, text)
        page.final_url = final_url
        return page


def _base_url(root: _Node, page: str, url: str) -> str:
    """What the page's relative addresses resolve against: its ``<base href>``, on the
    address it was served from (``page.final_url``), else on the one asked for."""
    served = getattr(page, "final_url", url)
    hidden = _SKIP - {"head"}
    tag = next(
        (
            n
            for n in _outside(root, hidden)
            if n.tag == "base" and n.attrs.get("href", "").strip()
        ),
        None,
    )
    if tag is None:
        return served
    try:
        base = urljoin(served, tag.attrs["href"].strip())
        parts = urlparse(base)
    except ValueError:  # an address no URL can be, such as "http://["
        return served
    return base if parts.scheme in ("http", "https") and parts.netloc else served


def _outside(node: _Node, tags: set) -> Iterator[_Node]:
    """``node``'s descendants, skipping the subtrees of ``tags``."""
    for child in node.children:
        if isinstance(child, _Node) and child.tag not in tags:
            yield child
            yield from _outside(child, tags)


def parse_published(
    html: str,
    *,
    url: str = "",
    assets_dir: Optional[str | Path] = None,
    download: Optional[Callable[[str], bytes]] = None,
    reader: Callable[[_Node, str], list] = None,
) -> PublishedPost:
    """Read a published post's HTML into a :class:`PublishedPost` (no network unless asked).

    ``reader(root, base_url) -> items`` replaces the HTML-to-items step (the default reads
    Substack's markup, or any ``<article>``/``<body>``).

    With ``assets_dir``, each image's original is downloaded there (``download(url) ->
    bytes``, by default an HTTP GET) and the item gets ``local_file``.
    """
    builder = _TreeBuilder()
    builder.feed(html)
    builder.close()
    root = builder.root
    items = list((reader or _read_items)(root, _base_url(root, html, url)))
    for index, item in enumerate(items):
        item["index"] = index
        if item["kind"] == "image":
            item["follows"] = index - 1 if index else None
    # the post's own title, then the page metadata, and only then any h1 (on Substack
    # the only h1 can be the publication's name)
    post_title = root.find(lambda n: n.tag == "h1" and "post-title" in n.classes)
    any_h1 = root.find(lambda n: n.tag == "h1")
    title = (
        (_clean(_text_of(post_title)) if post_title else None)
        or _meta(root, "og:title", "twitter:title")
        or (_clean(_text_of(any_h1)) if any_h1 else None)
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
            return bytes(body), reply.charset_encoding, url
    raise ValueError("too many redirects")


def _http_bytes(url: str) -> bytes:
    return _http_get(url, max_bytes=MAX_IMAGE_BYTES, image_only=True)[0]


class _CharsetFinder(HTMLParser):
    """The first charset a ``<meta>`` declares (comments and scripts are not tags)."""

    def __init__(self):
        super().__init__()
        self.charset = None

    def handle_starttag(self, tag, attrs):
        if tag != "meta" or self.charset:
            return
        attrs = {k: v or "" for k, v in attrs}
        declared = attrs.get("charset", "")
        if not declared and attrs.get("http-equiv", "").lower() == "content-type":
            found = re.search(
                r"charset\s*=\s*[\"']?([^\s\"';]+)", attrs.get("content", ""), re.I
            )
            declared = found.group(1) if found else ""
        self.charset = declared.strip() or None


def _meta_charset(head: bytes) -> Optional[str]:
    finder = _CharsetFinder()
    finder.feed(head.decode("latin-1"))
    return finder.charset


def _web_codec(name: Optional[str]) -> Optional[str]:
    """The codec for a charset label a page or server gives, ``None`` unless it is one
    the web uses: Python also has codecs (``punycode``, ``idna``, ``unicode_escape``)
    that no page is written in and that untrusted text must not choose."""
    try:
        codec = codecs.lookup((name or "").strip()).name
    except (LookupError, ValueError):
        return None
    if codec in ("iso8859-1", "ascii"):
        return "cp1252"  # what browsers read under these labels
    return codec if _WEB_CODECS.fullmatch(codec) else None


def _decode_page(body: bytes, header_charset: Optional[str]) -> str:
    """The page's text: by its byte order mark, else the header's charset, else the one
    its ``<meta>`` declares, else UTF-8.

    >>> _decode_page(b'<meta charset=iso-8859-1>\\xe9', None)[-1] == chr(0xE9)
    True
    """
    if body.startswith(codecs.BOM_UTF8):
        return body.decode("utf-8-sig", errors="replace")
    if body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return body.decode("utf-16", errors="replace")
    codec = _web_codec(header_charset)
    if codec is None:
        codec = _web_codec(_meta_charset(body[:META_SCAN_BYTES]))
        if codec and codec.startswith("utf-16"):
            codec = None  # a meta readable as bytes cannot be UTF-16
    return body.decode(codec or "utf-8", errors="replace")


def _http_html(url: str) -> str:
    body, charset, final_url = _http_get(url, max_bytes=MAX_PAGE_BYTES)
    return _Page(_decode_page(body, charset), final_url)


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
