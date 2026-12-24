# article.published

Read a published post back into ordered items: `fetch_published(url)`.

Turning a published post into another medium (a narrated video, a podcast) needs its
text and *every image, in order, with its position in the text*, plus each paragraph’s
links. [`fetch_published()`](#article.published.fetch_published) fetches the page and [`parse_published()`](#article.published.parse_published) reads it
(offline, from saved HTML) into a [`PublishedPost`](#article.published.PublishedPost): ordered blocks, each a plain
`dict` with a `kind` and an `index`:

- `heading`: `level`, `text`;
- `paragraph`, `quote`: `text`, `markdown` (inline emphasis, links, code),
  `links` (`[{"text", "href"}]`), `footnote_refs` (the footnote ids it cites);
- `list`: `ordered`, `items` (each `{"text", "markdown", "links"}`);
- `image`: `src` (the original, with a CDN fetch wrapper removed), `cdn_src`
  (what the page served), `alt`, `caption`, `href` (what the image links to),
  `width`, `height`, `follows` (the `index` of the block just above it, or
  `None`), `local_file` (when `assets_dir` was given);
- `footnote`: `id`, `text`, `markdown`, `links`;
- `table`: `rows` (lists of cell texts); `embed`: `tag`, `src` (an iframe,
  video or audio, which a reader cannot turn into text; or a Substack component such
  as a tweet or a linked post, with its `text`, `author` and `name`, its
  `photos` (`[{"src", "alt"}]`) and a quoted post’s `quote` (the same fields));
- `code`: `text`; `divider`.

[`PublishedPost.to_markdown()`](#article.published.PublishedPost.to_markdown) renders the items as the Markdown that
`draft-substack` consumes, so a round trip is possible.

Substack is read first (the post body is `div.body.markup`; images are wrapped by
its CDN, `/image/fetch/<options>/<url-encoded original>`); any page with an
`<article>` or a `<body>` is read as plain HTML. The reader is the seam for other
platforms: the page fetch (`get_html=`), the image download (`download=`) and the
HTML-to-items step (`reader=`, a function `(root, url) -> items`) are each one
replaceable argument.

Safety: the default fetchers read only `http(s)` URLs, refuse hosts that resolve to
a private, loopback or link-local address (also across redirects), cap what they read
(`MAX_IMAGE_BYTES`) and accept images only. An image that fails to download gets
an `error` field and the rest carry on. Links with a scheme other than `http`,
`https` or `mailto` are kept as text only.

```pycon
>>> html = '<div class="body markup"><h2>Hi</h2><p>A <a href="https://x.org">link</a>.</p></div>'
>>> post = parse_published(html, url="https://example.substack.com/p/hi")
>>> [(i["kind"], i["text"]) for i in post.items]
[('heading', 'Hi'), ('paragraph', 'A link.')]
>>> post.items[1]["links"]
[{'text': 'link', 'href': 'https://x.org'}]
```

### Functions

| [`fetch_published`](#article.published.fetch_published)(url, \*[, assets_dir, ...])       | Fetch a published post and read it into ordered items.                                                                        |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`original_image_url`](#article.published.original_image_url)(src)                           | The original image behind a Substack CDN fetch wrapper (others come back as they are).                                        |
| [`parse_published`](#article.published.parse_published)(html, \*[, url, assets_dir, ...]) | Read a published post's HTML into a [`PublishedPost`](#article.published.PublishedPost) (no network unless asked). |

### Classes

| [`PublishedPost`](#article.published.PublishedPost)(url, title, items[, author, ...])   | A published post: its `title`, `url` and the ordered `items`.   |
|----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------|

### *class* article.published.PublishedPost(url, title, items, author=None, published=None, subtitle=None, truncated=False)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A published post: its `title`, `url` and the ordered `items`.

#### of_kind(kind)

The items of one kind, in order.

* **Return type:**
  [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)]

#### to_markdown()

The post as Markdown, the form `draft-substack` reads.

```pycon
>>> post = PublishedPost("u", "T", [{"kind": "heading", "level": 2, "text": "H", "markdown": "H", "index": 0}])
>>> post.to_markdown()
'## H\n'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### article.published.fetch_published(url, \*, assets_dir=None, get_html=<function \_http_html>, download=None)

Fetch a published post and read it into ordered items.

`assets_dir` downloads the images there. `get_html(url) -> str` and
`download(url) -> bytes` are the network seams (tests and other callers pass their own).

```pycon
>>> post = fetch_published("https://x.substack.com/p/p", get_html=lambda u: "<article><p>Hello</p></article>")
>>> post.items[0]["text"]
'Hello'
```

* **Return type:**
  [`PublishedPost`](#article.published.PublishedPost)

### article.published.original_image_url(src)

The original image behind a Substack CDN fetch wrapper (others come back as they are).

```pycon
>>> original_image_url("https://substackcdn.com/image/fetch/w_1456,c_limit,f_auto/https%3A%2F%2Fbucket.s3.amazonaws.com%2Fpublic%2Fimages%2Fa.png")
'https://bucket.s3.amazonaws.com/public/images/a.png'
>>> original_image_url("https://example.org/a.png")
'https://example.org/a.png'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### article.published.parse_published(html, `*`, url='', assets_dir=None, download=None, reader=None)

Read a published post’s HTML into a [`PublishedPost`](#article.published.PublishedPost) (no network unless asked).

`reader(root, base_url) -> items` replaces the HTML-to-items step (the default reads
Substack’s markup, or any `<article>`/`<body>`).

With `assets_dir`, each image’s original is downloaded there (`download(url) ->
bytes`, by default an HTTP GET) and the item gets `local_file`.

* **Return type:**
  [`PublishedPost`](#article.published.PublishedPost)
