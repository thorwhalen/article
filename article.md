> built 2026-12-29 21:01 UTC from cbffae5 (main) · article 0.1.11. Details: build_info.json

# index.html.md

# article

Tools to semi-automate the publication of articles.

Write an article **once** as a JSON file. Publish it to a **primary** platform
(Substack), then **syndicate** it to secondary platforms (Medium, Dev.to,
Hashnode) — each pointing its canonical URL back to the primary, so you get
cross-platform reach without an SEO duplicate-content penalty.

```bash
pip install 'article[substack]'
article draft-substack essay.md            # an UNPUBLISHED Substack draft
```

`draft-substack` turns a Markdown file into a Substack draft: `[^n]` footnotes, `![alt](src "caption")` captions, `$...$` LaTeX and local images (uploaded to Substack) all survive. **It never publishes**: you review the draft in the Substack editor and press Publish there. Add `--dry-run` to check and convert without credentials or network.

## Markdown to a Substack draft

The essay is a plain `.md` file. The title is a `title:` in front matter, or else the `# Heading` (removed from the body, since Substack shows the title itself) when there is exactly one, or when the first of several opens the file; the slug is derived from the title unless front matter sets `slug:`. Front matter can also set `subtitle`, `tags` and `description`:

```markdown
---
subtitle: Why everyone agrees and nobody agrees
tags: [agile, ai]
---
# The Agile Religion

A claim.[^1]

![The tower of Babel](img/babel.jpg "Bruegel, The Tower of Babel (1563)")

[^1]: The footnote text.
```

Image paths resolve against the Markdown file’s directory. Before anything is uploaded, the command refuses (listing every case, with the line) whatever Substack would silently lose:

| Construct                                                                                          | Why                                   | What to do                                                                                                                                                                                                |
|----------------------------------------------------------------------------------------------------|---------------------------------------|-----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| A table                                                                                            | Substack has no table node            | `--tables code` keeps it as a monospace code block; `--tables image` renders it to a PNG (needs `pip install 'article[images]'`); in Python, `tables=` also takes a function returning the image Markdown |
| An image in a paragraph with text                                                                  | the converter keeps only the alt text | give the image its own paragraph; caption goes in the title slot                                                                                                                                          |
| A missing local image                                                                              | nothing to upload                     | fix the path                                                                                                                                                                                              |
| A raw HTML block                                                                                   | the converter drops it                | rewrite it in Markdown; the one exception is a paragraph holding only one `<img src alt title width>` (the one form GitHub also sizes), read as `![alt](src "title")`                                     |
| A `data:` image                                                                                    | cannot be uploaded                    | save it as a file                                                                                                                                                                                         |
| A footnote that is never referenced, a `[^x]` with no definition, or a reference inside a footnote | dropped, left as text, or misnumbered | fix the reference                                                                                                                                                                                         |

**Image size.** `<img src="img/x.png" alt="..." title="caption" width="480">` on its own paragraph sets the displayed width (pixels, or a percentage of the 728 px column; never more than the column). Only the display size changes: the uploaded file stays at full resolution. `platforms: {substack: {image_width: 600}}` in the front matter sets the default for images without their own width. Updating a draft in place (`--update`) does not apply widths (a warning says so); create a new draft to size them.

```bash
article draft-substack essay.md --dry-run          # what survives, no credentials needed
article draft-substack essay.md                    # create the draft; prints its edit link
article draft-substack essay.md --tables code      # keep tables as code blocks
article draft-substack essay.md --update           # rewrite the draft the last run created (refuses if you edited it in Substack; --overwrite-edits to replace those edits)
article syndicate-secondary essay.md               # refused until the Substack post is live (--allow-unpublished to override)
```

The draft’s future public URL (`<publication>/p/<slug>`) is recorded as the canonical URL, so `syndicate-secondary` can point the other platforms at it.

### Substack credentials

Substack has no official write API; this uses the unofficial [python-substack](https://github.com/ma2za/python-substack) client, which talks to undocumented endpoints that can change. Put one of these in `.env` (never commit it):

- `SUBSTACK_COOKIES`: the cookie header from a logged-in browser session (developer tools, Network tab, any `substack.com` request, the `cookie` request header). The most reliable route, since sign-in by email link or captcha cannot be scripted.
- `SUBSTACK_COOKIES_PATH`: a JSON file of cookies (`{"substack.sid": "...", ...}`).
- `SUBSTACK_EMAIL` and `SUBSTACK_PASSWORD`, for accounts with a password.

Set `SUBSTACK_PUBLICATION_URL` (e.g. `https://you.substack.com`) if your account has more than one publication. The live smoke test (`tests/test_substack_live.py`) runs only when these are set; it creates one draft and deletes it.

## The single source of truth

The Substack public URL captured in phase 1 is the SSOT. It is stored
(keyed by article slug) and injected as `canonical_url` into every secondary
platform in phase 2, so each emits `<link rel="canonical" href="…">` pointing
back at the original.

```default
author.json ──► publish-primary ──► Substack ──► live URL ─┐
                                                           │ stored as canonical_url
                                                           ▼  (pipeline_state.json, by slug)
                          syndicate-secondary ──► Medium / Dev.to / Hashnode
                                                  each canonical → Substack URL
```

The two phases are deliberately separate commands so you can syndicate later
(e.g. `+3 days`) on your own schedule. Phase 1 creates a Substack **draft**;
publish it in the Substack editor before syndicating.

## Two-command flow

```bash
# 1. Author once, then publish to the primary (records the canonical URL):
python -m article publish-primary article.json

# 2. Later — syndicate everywhere, injecting the canonical URL for SEO:
python -m article syndicate-secondary article.json

# Subset / machine-readable output:
python -m article syndicate-secondary article.json --platforms medium,dev_to --json-out
```

After `pip install`, the `article` console script is equivalent
(`article publish-primary article.json`).

## The article JSON

Instead of a Markdown file, an article can be one JSON file. One standardized file is the single source of truth for content **and** which
platforms to publish to — a platform is published only if it appears under
`platforms` (see [`examples/article.example.json`](examples/article.example.json)):

```json
{
  "title": "Designing an SSOT Publishing Pipeline",
  "slug": "ssot-publishing-pipeline",
  "content_markdown": "# Designing an SSOT Publishing Pipeline\n\n…",
  "tags": ["python", "automation", "seo"],
  "platforms": {
    "substack": { "tables": "error" },
    "medium":   { "publish_as_draft": true },
    "dev_to":   { "publish_as_draft": true },
    "hashnode": { "publish_as_draft": true }
  }
}
```

## Configuration

Secrets and settings load from `.env` (see
[`.env.example`](.env.example)) — copy it and fill in what you use:

```bash
cp .env.example .env
```

Every platform is optional; omit a platform’s secrets (or its `platforms`
entry) to skip it.

## Using it from Python

The CLI is a thin wrapper over the same functions, so everything is callable
programmatically:

```python
import asyncio
from article import load_article, publish_primary, syndicate_secondary

art = load_article("article.json")
asyncio.run(publish_primary(art))  # phase 1 → records canonical_url
asyncio.run(syndicate_secondary(art))  # phase 2 → canonical SEO everywhere
```

## Adding a platform

Adapters are registered in an open-closed registry. To add a platform, write
one async function satisfying the `PublishAdapter` protocol and register it —
no core changes:

```python
from article import register_adapter, PublishResult
from article.util import require_canonical_url


@register_adapter("my_platform")
async def publish(article, *, canonical_url, config, secrets):
    require_canonical_url("my_platform", canonical_url)  # SSOT is never optional
    # … call the platform's API, injecting canonical_url …
    return PublishResult.success("my_platform", url="…", canonical_url=canonical_url)
```

## Architecture

| Layer           | Module                | Responsibility                                                                |
|-----------------|-----------------------|-------------------------------------------------------------------------------|
| Schema + config | `article/config.py`   | Pydantic `Article` model, `.env` `Settings`, `load_article` (friendly errors) |
| Vocabulary      | `article/base.py`     | `PublishResult`, `RunSummary`, platform names, exceptions                     |
| State store     | `article/state.py`    | `MutableMapping` facade over JSON, keyed by slug (the SSOT)                   |
| Registry        | `article/registry.py` | `PublishAdapter` protocol + open-closed registry                              |
| Engine          | `article/engine.py`   | Orchestrates phase 1 → phase 2; canonical handoff; graceful errors            |
| Adapters        | `article/adapters/*`  | One module per platform (config + secrets injected)                           |
| CLI             | `article/__main__.py` | `cw` dispatch of the two commands                                             |
> **Status, per platform:**

> - **Substack**: real. Creates unpublished drafts through python-substack; never publishes.
> - **Medium**: honest manual step. Its API is closed to new integrations, so the adapter sends nothing and reports a `[todo]` result: open Medium’s *Import a story* page (https://medium.com/p/import) and paste the published Substack URL, which sets the canonical link.
> - **Dev.to, Hashnode**: still stubs; they build the payload (with the canonical field), send nothing, and report a `[todo]` result with what to do by hand.


# api.html.md

# API reference

| [`article`](_autosummary/article.html.md#module-article)   | article — semi-automate single-source-of-truth article publishing.   |
|---------------------------------------------------------------------------|----------------------------------------------------------------------|


# _autosummary/article.html.md

# article

article — semi-automate single-source-of-truth article publishing.

Author an article once as a JSON file, publish it to a **primary** platform
(Substack), then **syndicate** it to secondaries (Medium, Dev.to, Hashnode)
with correct canonical-URL SEO. The Substack public URL captured in phase 1 is
the single source of truth (SSOT) injected as `canonical_url` into every
secondary in phase 2.

Quick start (Python):

```default
import asyncio
from article import load_article, publish_primary, syndicate_secondary

art = load_article("article.json")
asyncio.run(publish_primary(art))        # phase 1 -> records canonical_url
asyncio.run(syndicate_secondary(art))    # phase 2 -> canonical SEO everywhere
```

Or via the CLI:

```default
python -m article publish-primary     article.json
python -m article syndicate-secondary article.json
```

The public surface below is curated; everything else is an implementation
detail. Importing this package registers the built-in platform adapters.

```pycon
>>> from article import load_article, available_adapters
>>> load_article({"title": "T", "slug": "t", "content_markdown": "x"}).slug
't'
>>> available_adapters()
('dev_to', 'hashnode', 'medium', 'substack')
```

### Functions

| [`load_article`](_autosummary/article.html.md#article.load_article)(source)                              | Load and validate an [`Article`](_autosummary/article.html.md#article.Article) from a file, a JSON string, or a mapping.       |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`load_settings`](_autosummary/article.html.md#article.load_settings)(\*[, env_file])                     | Load [`Settings`](_autosummary/article.html.md#article.Settings) from `.env` / environment, with optional overrides.            |
| [`default_state_store`](_autosummary/article.html.md#article.default_state_store)(state_path)                   | Construct the default (JSON-file) state store at `state_path`.                                                                |
| [`register_adapter`](_autosummary/article.html.md#article.register_adapter)(name)                            | Decorator registering an adapter callable under `name`.                                                                       |
| [`get_adapter`](_autosummary/article.html.md#article.get_adapter)(name)                                 | Resolve the adapter registered under `name`.                                                                                  |
| [`available_adapters`](_autosummary/article.html.md#article.available_adapters)()                              | The platform names with a registered adapter (sorted).                                                                        |
| [`is_registered`](_autosummary/article.html.md#article.is_registered)(name)                               | Whether an adapter is registered under `name`.                                                                                |
| [`build_engine`](_autosummary/article.html.md#article.build_engine)(\*[, settings, store])               | Construct a [`PipelineEngine`](_autosummary/article.html.md#article.PipelineEngine) with sensible defaults.                           |
| [`publish_primary`](_autosummary/article.html.md#article.publish_primary)(article, \*[, settings, store])   | Phase 1 facade: publish to the primary platform and record canonical_url.                                                     |
| [`syndicate_secondary`](_autosummary/article.html.md#article.syndicate_secondary)(article, \*[, settings, ...]) | Phase 2 facade: syndicate to secondaries with the canonical_url injected.                                                     |
| [`fetch_published`](_autosummary/article.html.md#article.fetch_published)(url, \*[, assets_dir, ...])       | Fetch a published post and read it into ordered items.                                                                        |
| [`parse_published`](_autosummary/article.html.md#article.parse_published)(html, \*[, url, assets_dir, ...]) | Read a published post's HTML into a [`PublishedPost`](_autosummary/article.html.md#article.PublishedPost) (no network unless asked). |

### Classes

| [`Article`](_autosummary/article.html.md#article.Article)(\*, title[, subtitle, tags, ...])          | A single-source-of-truth article authored once and published everywhere.           |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`PlatformConfigs`](_autosummary/article.html.md#article.PlatformConfigs)(\*[, substack, medium, ...])       | Per-platform map.                                                                  |
| [`SubstackConfig`](_autosummary/article.html.md#article.SubstackConfig)(\*[, publish_as_draft, title, ...]) | Primary platform: creates an **unpublished draft** (it defines the canonical URL). |
| [`MediumConfig`](_autosummary/article.html.md#article.MediumConfig)(\*[, publish_as_draft, title, ...])   | Medium syndication options.                                                        |
| [`DevToConfig`](_autosummary/article.html.md#article.DevToConfig)(\*[, publish_as_draft, title, ...])    | Dev.to / Forem syndication options (`canonical_url` carries SEO).                  |
| [`HashnodeConfig`](_autosummary/article.html.md#article.HashnodeConfig)(\*[, publish_as_draft, title, ...]) | Hashnode syndication options (`originalArticleURL` carries SEO).                   |
| [`Settings`](_autosummary/article.html.md#article.Settings)([_case_sensitive, ...])                   | Secrets and runtime config, loaded from environment / `.env`.                      |
| [`PublishResult`](_autosummary/article.html.md#article.PublishResult)(platform, state[, url, ...])         | Immutable outcome of one platform publish attempt.                                 |
| [`PublishState`](_autosummary/article.html.md#article.PublishState)(\*values)                             | Outcome state of a single platform publish attempt.                                |
| [`RunSummary`](_autosummary/article.html.md#article.RunSummary)(phase, results[, canonical_url])        | Structured result of one pipeline phase across all targeted platforms.             |
| [`Phase`](_autosummary/article.html.md#article.Phase)(\*values)                                    | The two pipeline phases, named exactly as their CLI commands.                      |
| [`JsonStateStore`](_autosummary/article.html.md#article.JsonStateStore)(path)                               | A whole-file JSON `MutableMapping` keyed by article slug.                          |
| [`PublishAdapter`](_autosummary/article.html.md#article.PublishAdapter)(\*args, \*\*kwargs)                 | The contract every platform adapter satisfies.                                     |
| [`PipelineEngine`](_autosummary/article.html.md#article.PipelineEngine)(settings, store[, ...])             | Coordinates the publishing phases over an injected store + settings.               |
| [`PublishedPost`](_autosummary/article.html.md#article.PublishedPost)(url, title, items[, author, ...])    | A published post: its `title`, `url` and the ordered `items`.                      |

### Exceptions

| [`ArticleError`](_autosummary/article.html.md#article.ArticleError)           | Base class for every error this package raises deliberately.                |
|-------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`ArticleValidationError`](_autosummary/article.html.md#article.ArticleValidationError) | An article JSON file failed schema validation (with a friendly message).    |
| [`ConfigError`](_autosummary/article.html.md#article.ConfigError)            | Required configuration or secret is missing/invalid.                        |
| [`AdapterError`](_autosummary/article.html.md#article.AdapterError)           | A platform adapter could not complete its publish attempt.                  |
| [`UnknownPlatformError`](_autosummary/article.html.md#article.UnknownPlatformError)   | No adapter is registered under the requested platform name.                 |
| [`CanonicalUrlMissing`](_autosummary/article.html.md#article.CanonicalUrlMissing)    | Phase 2 was requested before phase 1 recorded a canonical_url.              |
| [`CanonicalUrlNotLive`](_autosummary/article.html.md#article.CanonicalUrlNotLive)    | Phase 2 was requested while the primary post is still an unpublished draft. |

### *exception* article.AdapterError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

A platform adapter could not complete its publish attempt.

### *class* article.Article(\*, title, subtitle=None, slug, content_markdown, tags=<factory>, keywords=<factory>, cover_image_url=None, description=None, assets_dir=None, platforms=<factory>)

Bases: `BaseModel`

A single-source-of-truth article authored once and published everywhere.

```pycon
>>> art = Article(
...     title="Hello World",
...     slug="hello-world",
...     content_markdown="# Hi\n\nBody text.",
...     tags=["python", "automation"],
...     platforms=PlatformConfigs(medium=MediumConfig(), dev_to=DevToConfig()),
... )
>>> art.slug
'hello-world'
>>> sorted(art.platforms.configured())
['dev_to', 'medium']
```

#### assets_dir *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

Directory that relative image paths in `content_markdown` resolve
against. [`load_article()`](_autosummary/article.html.md#article.load_article) sets it to the source file’s directory.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid', 'str_strip_whitespace': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *exception* article.ArticleError

Bases: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base class for every error this package raises deliberately.

### *exception* article.ArticleValidationError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

An article JSON file failed schema validation (with a friendly message).

### *exception* article.CanonicalUrlMissing

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Phase 2 was requested before phase 1 recorded a canonical_url.

### *exception* article.CanonicalUrlNotLive

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Phase 2 was requested while the primary post is still an unpublished draft.

The recorded canonical URL is the post’s *future* address, so syndicating now
would point other platforms at a 404.

### *exception* article.ConfigError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Required configuration or secret is missing/invalid.

### *class* article.DevToConfig(`*`, publish_as_draft=True, title=None, tags=None, organization_id=None, series=None)

Bases: `_PlatformConfig`

Dev.to / Forem syndication options (`canonical_url` carries SEO).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* article.HashnodeConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_id=None, series_id=None, subtitle=None)

Bases: `_PlatformConfig`

Hashnode syndication options (`originalArticleURL` carries SEO).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### publication_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

ObjectId of the target publication; else taken from settings.

### *class* article.JsonStateStore(path)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

A whole-file JSON `MutableMapping` keyed by article slug.

Reads parse the file fresh and writes replace it atomically, so the file on
disk is always the source of truth (no in-memory drift) and never left
half-written.

```pycon
>>> import tempfile, os
>>> path = os.path.join(tempfile.mkdtemp(), "pipeline_state.json")
>>> store = JsonStateStore(path)
>>> store["hello-world"] = {"canonical_url": "https://me.substack.com/p/hello-world"}
>>> # A fresh instance over the same file sees the persisted record:
>>> JsonStateStore(path)["hello-world"]["canonical_url"]
'https://me.substack.com/p/hello-world'
>>> list(store)
['hello-world']
>>> len(store)
1
>>> del store["hello-world"]
>>> list(store)
[]
```

#### get_canonical_url(slug)

The recorded canonical URL for `slug`, or `None` if not yet set.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### set_canonical_url(slug, canonical_url)

Record `canonical_url` for `slug` (the phase-1 → phase-2 SSOT handoff).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### update_record(slug, \*\*fields)

Merge `fields` into the record for `slug` (read-modify-write).

Creates the record if absent and stamps `updated_at`. Returns the
merged record.

```pycon
>>> import tempfile, os
>>> store = JsonStateStore(os.path.join(tempfile.mkdtemp(), "s.json"))
>>> _ = store.update_record("x", title="T")
>>> rec = store.update_record("x", canonical_url="c")
>>> rec["title"], rec["canonical_url"]
('T', 'c')
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### *class* article.MediumConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_id=None, notify_followers=False, license='all-rights-reserved')

Bases: `_PlatformConfig`

Medium syndication options.

Medium’s API is closed to new integrations, so the adapter does not post:
it returns the *Import a story* steps (which set the canonical link). The
fields below are kept so existing article files still validate.

#### license *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

One of Medium’s license enum values.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### publication_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

Publish under a Medium publication instead of the user profile.

### *class* article.Phase(\*values)

Bases: [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Enum`](https://docs.python.org/3/library/enum.html#enum.Enum)

The two pipeline phases, named exactly as their CLI commands.

### *class* article.PipelineEngine(settings, store, resolve_adapter=<function get_adapter>, is_live=<function url_is_live>)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Coordinates the publishing phases over an injected store + settings.

* **Parameters:**
  * **settings** ([`Settings`](_autosummary/article.config.html.md#article.config.Settings)) – secrets/runtime config facade.
  * **store** ([`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)) – the state store (any `MutableMapping` keyed by slug).
  * **resolve_adapter** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)]) – registry lookup (injected for testing / overrides).

#### is_live(`*`, timeout=10.0)

`url -> bool`: is the canonical URL live? Asked in phase 2 unless the
primary post is recorded as published. Defaults to one HTTP GET (`url_is_live()`).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### *async* publish_primary(article)

Publish to the primary platform and record its URL as `canonical_url`.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

#### resolve_adapter()

Resolve the adapter registered under `name`.

```pycon
>>> get_adapter("nope")
Traceback (most recent call last):
...
article.base.UnknownPlatformError: ...no adapter registered for 'nope'...
```

* **Return type:**
  [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)

#### *async* syndicate_secondary(article, `*`, platforms=None, allow_unpublished=False)

Syndicate to each configured secondary, injecting the canonical URL.

Raises [`CanonicalUrlMissing`](_autosummary/article.base.html.md#article.base.CanonicalUrlMissing) if phase 1 hasn’t
recorded a canonical URL for this slug yet, and
[`CanonicalUrlNotLive`](_autosummary/article.base.html.md#article.base.CanonicalUrlNotLive) if the primary post is not recorded
as published and its URL does not resolve (`allow_unpublished=True` skips the check).

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### *class* article.PlatformConfigs(`*`, substack=None, medium=None, dev_to=None, hashnode=None)

Bases: `BaseModel`

Per-platform map. A `None` (absent) entry means *skip that platform*.

#### configured()

The subset of platforms that are present (non-`None`), keyed by name.

```pycon
>>> PlatformConfigs(medium=MediumConfig()).configured().keys()
dict_keys(['medium'])
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'substack'`, `'medium'`, `'dev_to'`, `'hashnode'`], `_PlatformConfig`]

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* article.PublishAdapter(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

The contract every platform adapter satisfies.

An adapter is an `async` callable. The engine injects:

- `article`: the validated [`Article`](_autosummary/article.config.html.md#article.config.Article).
- `canonical_url`: the SSOT URL (`None` only for the primary, which
  *defines* it; secondaries must receive and honour it).
- `config`: the platform’s config model (overrides + options).
- `secrets`: the minimal credentials/identity for this platform.

and receives a [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult) back.

### *class* article.PublishResult(platform, state, url=None, status=None, canonical_url=None, error=None, detail=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Immutable outcome of one platform publish attempt.

Construct via the classmethods rather than the raw initializer so intent is
explicit at the call site:

```pycon
>>> PublishResult.success("medium", url="https://medium.com/p/x", status="draft").ok
True
>>> r = PublishResult.failure("hashnode", error="HTTP 401")
>>> r.ok, r.state.value, r.error
(False, 'failed', 'HTTP 401')
>>> PublishResult.skipped("dev_to", reason="not configured").state.value
'skipped'
>>> PublishResult.manual("medium", next_step="import it").ok
False
```

#### as_record()

A JSON-serializable summary, suitable for the state store.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *classmethod* failure(platform, `*`, error, detail=None)

A failed attempt on `platform` — the run continues past it.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *classmethod* manual(platform, `*`, next_step, canonical_url=None, detail=None)

Nothing was sent to `platform`; `next_step` says what a person must do.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *property* ok *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True iff the attempt succeeded.

#### *classmethod* skipped(platform, `*`, reason, detail=None)

`platform` was not attempted (e.g. absent from the article config).

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *classmethod* success(platform, `*`, url=None, status=None, canonical_url=None, detail=None)

A successful publish/draft to `platform`.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

### *class* article.PublishState(\*values)

Bases: [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Enum`](https://docs.python.org/3/library/enum.html#enum.Enum)

Outcome state of a single platform publish attempt.

#### MANUAL *= 'manual'*

the result carries
the steps for a person to do by hand (`detail["next_step"]`).

* **Type:**
  Nothing was sent (no usable API, or no adapter for it yet)

### *class* article.PublishedPost(url, title, items, author=None, published=None, subtitle=None, truncated=False)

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

### *class* article.RunSummary(phase, results, canonical_url=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Structured result of one pipeline phase across all targeted platforms.

```pycon
>>> results = (
...     PublishResult.success("medium", url="m"),
...     PublishResult.failure("dev_to", error="boom"),
... )
>>> summary = RunSummary(phase="syndicate-secondary", results=results, canonical_url="c")
>>> summary.ok
False
>>> [r.platform for r in summary.failures]
['dev_to']
>>> summary.by_platform["medium"].url
'm'
```

#### as_record()

A JSON-serializable summary, suitable for the state store.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *property* by_platform *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [PublishResult](_autosummary/article.base.html.md#article.base.PublishResult)]*

Results keyed by platform name.

#### *property* failures *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that failed.

#### *property* manual_steps *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that need a person to finish them by hand.

#### *property* ok *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True iff no targeted platform failed (skipped platforms don’t count).

#### render()

A compact human-readable, multi-line summary.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* successes *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that succeeded.

### *class* article.Settings(\_case_sensitive=None, \_nested_model_default_partial_update=None, \_env_prefix=None, \_env_prefix_target=None, \_env_file=PosixPath('.'), \_env_file_encoding=None, \_env_file_depth=None, \_env_ignore_empty=None, \_env_nested_delimiter=None, \_env_nested_max_split=None, \_env_parse_none_str=None, \_env_parse_enums=None, \_cli_prog_name=None, \_cli_parse_args=None, \_cli_settings_source=None, \_cli_parse_none_str=None, \_cli_hide_none_type=None, \_cli_avoid_json=None, \_cli_enforce_required=None, \_cli_use_class_docs_for_groups=None, \_cli_show_env_vars=None, \_cli_exit_on_error=None, \_cli_prefix=None, \_cli_flag_prefix_char=None, \_cli_implicit_flags=None, \_cli_ignore_unknown_args=None, \_cli_kebab_case=None, \_cli_shortcuts=None, \_secrets_dir=None, \_build_sources=None, `*`, substack_cookies=None, substack_cookies_path=None, substack_email=None, substack_password=None, substack_publication_url=None, medium_token=None, medium_user_id=None, devto_api_key=None, hashnode_token=None, hashnode_publication_id=None, state_path='pipeline_state.json')

Bases: `BaseSettings`

Secrets and runtime config, loaded from environment / `.env`.

Env var names are the field names upper-cased (e.g. `MEDIUM_TOKEN`,
`DEVTO_API_KEY`, `SUBSTACK_EMAIL`). Use [`load_settings()`](_autosummary/article.html.md#article.load_settings) rather
than constructing this directly.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[SettingsConfigDict]* *= {'arbitrary_types_allowed': True, 'case_sensitive': False, 'cli_avoid_json': False, 'cli_enforce_required': False, 'cli_exit_on_error': True, 'cli_flag_prefix_char': '-', 'cli_hide_none_type': False, 'cli_ignore_unknown_args': False, 'cli_implicit_flags': False, 'cli_kebab_case': False, 'cli_parse_args': None, 'cli_parse_none_str': None, 'cli_prefix': '', 'cli_prog_name': None, 'cli_shortcuts': None, 'cli_show_env_vars': False, 'cli_use_class_docs_for_groups': False, 'enable_decoding': True, 'env_file': '.env', 'env_file_depth': 0, 'env_file_encoding': 'utf-8', 'env_ignore_empty': False, 'env_nested_delimiter': None, 'env_nested_max_split': None, 'env_parse_enums': None, 'env_parse_none_str': None, 'env_prefix': '', 'env_prefix_target': 'variable', 'extra': 'ignore', 'json_file': None, 'json_file_encoding': None, 'nested_model_default_partial_update': False, 'protected_namespaces': ('model_validate', 'model_dump', 'settings_cached', 'settings_clear_cache', 'settings_customise_sources'), 'secrets_case_sensitive': None, 'secrets_dir': None, 'secrets_dir_max_size': None, 'secrets_dir_missing': None, 'secrets_nested_delimiter': None, 'secrets_nested_subdir': None, 'secrets_prefix': None, 'toml_file': None, 'validate_default': True, 'yaml_config_section': None, 'yaml_file': None, 'yaml_file_encoding': None}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### secrets_for(platform)

The minimal secrets/identity an adapter needs — injected, not global.

Returning only the relevant subset keeps adapters from reaching into a
global `Settings` (dependency injection + least privilege).

```pycon
>>> s = Settings(medium_token="t", medium_user_id="u", _env_file=None)
>>> s.secrets_for("medium") == {"token": "t", "user_id": "u"}
True
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### state_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

JSON state store path (the canonical_url SSOT lives here, keyed by slug).

### *class* article.SubstackConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_url=None, section_id=None, send_email=False, audience='everyone', tables='error', draft_id=None, expected_revision=None, overwrite_edits=False, image_width=None)

Bases: `_PlatformConfig`

Primary platform: creates an **unpublished draft** (it defines the canonical URL).

This tool never publishes to Substack: `publish_as_draft=False` is refused
by the adapter. Review the draft and press *Publish* in the Substack editor.

#### audience *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

everyone / only_paid / founding / only_free.

* **Type:**
  Audience visibility

#### draft_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Update this existing draft in place instead of creating a new one (the CLI’s
`--update` fills it, and `expected_revision`, from the state store).

#### expected_revision *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)]*

The draft’s revision as last recorded; a draft edited since is refused.

#### image_width *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Default display width (pixels, at most the 728 px column) of images that have no
width of their own; `<img width="...">` sets one per image. Display only.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### overwrite_edits *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Overwrite edits made in the Substack editor since `expected_revision`.

#### publication_url *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`https://<sub>.substack.com` (or custom domain); else taken from settings.

#### publish_as_draft *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Default to a draft for visual QA before going public. Overridden per platform.

#### section_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Optional Substack section id to file the post under.

#### send_email *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Kept for article-file compatibility; unused, since this tool never publishes.

#### tables *: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['error', 'code', 'image']*

What to do with a Markdown table, which Substack cannot represent:
`"error"` (refuse, naming every table) or `"code"` (keep it as a
monospace code block). Never dropped silently.

### *exception* article.UnknownPlatformError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError), [`KeyError`](https://docs.python.org/3/builtins/exceptions.html#KeyError)

No adapter is registered under the requested platform name.

### article.available_adapters()

The platform names with a registered adapter (sorted).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### article.build_engine(`*`, settings=None, store=None)

Construct a [`PipelineEngine`](_autosummary/article.html.md#article.PipelineEngine) with sensible defaults.

Defaults: settings from `.env`/environment, and a JSON state store at
`settings.state_path`. Pass either explicitly to override (tests, alt backends).

* **Return type:**
  [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine)

### article.default_state_store(state_path)

Construct the default (JSON-file) state store at `state_path`.

A single seam to swap the backend implementation package-wide.

* **Return type:**
  [`JsonStateStore`](_autosummary/article.state.html.md#article.state.JsonStateStore)

### article.fetch_published(url, \*, assets_dir=None, get_html=<function \_http_html>, download=None)

Fetch a published post and read it into ordered items.

`assets_dir` downloads the images there. `get_html(url) -> str` and
`download(url) -> bytes` are the network seams (tests and other callers pass their own).

```pycon
>>> post = fetch_published("https://x.substack.com/p/p", get_html=lambda u: "<article><p>Hello</p></article>")
>>> post.items[0]["text"]
'Hello'
```

* **Return type:**
  [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost)

### article.get_adapter(name)

Resolve the adapter registered under `name`.

```pycon
>>> get_adapter("nope")
Traceback (most recent call last):
...
article.base.UnknownPlatformError: ...no adapter registered for 'nope'...
```

* **Return type:**
  [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)

### article.is_registered(name)

Whether an adapter is registered under `name`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### article.load_article(source)

Load and validate an [`Article`](_autosummary/article.html.md#article.Article) from a file, a JSON string, or a mapping.

A file is either an article JSON file or a plain Markdown file (`.md` /
`.markdown`; see [`article.md_source`](_autosummary/article.md_source.html.md#module-article.md_source) for how its title, slug and
front matter are read). Relative image paths in either resolve against the
file’s directory (`assets_dir`) unless the article sets its own.

Validation failures are re-raised as [`ArticleValidationError`](_autosummary/article.base.html.md#article.base.ArticleValidationError)
with a single message naming each offending field — not a raw traceback.

```pycon
>>> load_article({
...     "title": "Hello",
...     "slug": "hello-world",
...     "content_markdown": "x",
...     "platforms": {"dev_to": {}},
... }).slug
'hello-world'
```

```pycon
>>> load_article({"title": "x"})
Traceback (most recent call last):
...
article.base.ArticleValidationError: Invalid article ...slug... content_markdown...
```

```pycon
>>> load_article({"title": "x", "slug": "Bad Slug", "content_markdown": "y"})
Traceback (most recent call last):
...
article.base.ArticleValidationError: Invalid article ...slug: String should match pattern...
```

* **Return type:**
  [`Article`](_autosummary/article.config.html.md#article.config.Article)

### article.load_settings(`*`, env_file=None, \*\*overrides)

Load [`Settings`](_autosummary/article.html.md#article.Settings) from `.env` / environment, with optional overrides.

The single configuration facade. `env_file=None` uses the default lookup
(`.env` in the working directory); pass an explicit path to point
elsewhere; pass keyword `overrides` to set fields directly (tests, CLI).

* **Return type:**
  [`Settings`](_autosummary/article.config.html.md#article.config.Settings)

### article.parse_published(html, `*`, url='', assets_dir=None, download=None, reader=None)

Read a published post’s HTML into a [`PublishedPost`](_autosummary/article.html.md#article.PublishedPost) (no network unless asked).

`reader(root, base_url) -> items` replaces the HTML-to-items step (the default reads
Substack’s markup, or any `<article>`/`<body>`).

With `assets_dir`, each image’s original is downloaded there (`download(url) ->
bytes`, by default an HTTP GET) and the item gets `local_file`.

* **Return type:**
  [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost)

### *async* article.publish_primary(article, `*`, settings=None, store=None)

Phase 1 facade: publish to the primary platform and record canonical_url.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### article.register_adapter(name)

Decorator registering an adapter callable under `name`.

```pycon
>>> @register_adapter("demo")
... async def publish(article, *, canonical_url, config, secrets):
...     ...
```

### *async* article.syndicate_secondary(article, `*`, settings=None, store=None, platforms=None, allow_unpublished=False)

Phase 2 facade: syndicate to secondaries with the canonical_url injected.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### Modules

| [`adapters`](_autosummary/article.adapters.html.md#module-article.adapters)   | Built-in platform adapters.                                            |
|-------------------------------------------------------------------------------------|------------------------------------------------------------------------|
| [`base`](_autosummary/article.base.html.md#module-article.base)           | Core vocabulary for the `article` publishing pipeline.                 |
| [`config`](_autosummary/article.config.html.md#module-article.config)       | Domain schema + configuration facade.                                  |
| [`engine`](_autosummary/article.engine.html.md#module-article.engine)       | Orchestration engine — the two-phase, canonical-URL SSOT pipeline.     |
| [`md_source`](_autosummary/article.md_source.html.md#module-article.md_source) | Read an article from a plain Markdown file (no JSON envelope needed).  |
| [`published`](_autosummary/article.published.html.md#module-article.published) | Read a published post back into ordered items: `fetch_published(url)`. |
| [`registry`](_autosummary/article.registry.html.md#module-article.registry)   | Adapter `Protocol` + an open-closed registry keyed by platform name.   |
| [`state`](_autosummary/article.state.html.md#module-article.state)         | Pipeline state store — a `MutableMapping` facade over a JSON backend.  |
| [`util`](_autosummary/article.util.html.md#module-article.util)           | Thin, dependency-light utilities shared across the package.            |


# _autosummary/article.adapters.html.md

# article.adapters

Built-in platform adapters.

Importing this package has the side effect of registering every built-in
adapter in [`article.registry`](_autosummary/article.registry.html.md#module-article.registry). The top-level [`article`](_autosummary/article.html.md#module-article) package
imports it, so the registry is populated as soon as `article` is imported.

To add a platform: drop a new module here that decorates an async function with
`@register_adapter("<name>")`, then import it below. No core code changes.

### Modules

| [`dev_to`](_autosummary/article.adapters.dev_to.html.md#module-article.adapters.dev_to)     | Dev.to adapter — Phase 2 syndication via the Forem API V1 (`httpx`).               |
|--------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`hashnode`](_autosummary/article.adapters.hashnode.html.md#module-article.adapters.hashnode) | Hashnode adapter — Phase 2 syndication via the Hashnode GraphQL API (`httpx`).     |
| [`medium`](_autosummary/article.adapters.medium.html.md#module-article.adapters.medium)     | Medium adapter — Phase 2, as an honest manual step ("Import a story").             |
| [`substack`](_autosummary/article.adapters.substack.html.md#module-article.adapters.substack) | Substack adapter — Phase 1 primary: an **unpublished draft**, via python-substack. |


# _autosummary/article.adapters.dev_to.html.md

# article.adapters.dev_to

Dev.to adapter — Phase 2 syndication via the Forem API V1 (`httpx`).

Endpoint (verified against the Forem OpenAPI spec, `swagger/v1/api_v1.json`):

```default
POST https://dev.to/api/articles
```

Auth + headers:

```default
api-key: <YOUR_API_KEY>
Accept: application/vnd.forem.api-v1+json    # selects API V1
Content-Type: application/json
```

Canonical SEO: the **\`\`canonical_url\`\`** field (inside the wrapped `article`
object) carries the Substack SSOT URL.

Quirks encoded here (these *drift* — verified live):

- The payload is **wrapped** under a top-level `"article"` key; flat fields fail.
- In API V1, **\`\`tags\`\` is a comma-separated string**, not an array.
- `published: false` is the *only* draft control (no separate draft flag).

### Functions

| [`publish`](_autosummary/article.adapters.dev_to.html.md#article.adapters.dev_to.publish)(article, \*, canonical_url, config, ...)   | Build the Dev.to payload of `article`, `canonical_url` pointing at the SSOT.   |
|-----------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------|

### *async* article.adapters.dev_to.publish(article, `*`, canonical_url, config, secrets)

Build the Dev.to payload of `article`, `canonical_url` pointing at the SSOT.

A stub: it sends nothing, and its result says so (`PublishResult.manual()`).

```pycon
>>> import asyncio
>>> from article.config import Article, DevToConfig
>>> art = Article(title="T", slug="t", content_markdown="x", tags=["py", "web"])
>>> res = asyncio.run(publish(
...     art, canonical_url="https://me.substack.com/p/t",
...     config=DevToConfig(), secrets={"api_key": "k"},
... ))
>>> res.detail["payload"]["article"]["canonical_url"]
'https://me.substack.com/p/t'
>>> res.detail["payload"]["article"]["tags"]  # comma-separated string, not a list
'py,web'
>>> res.detail["payload"]["article"]["published"]  # draft default => False
False
```

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)


# _autosummary/article.adapters.hashnode.html.md

# article.adapters.hashnode

Hashnode adapter — Phase 2 syndication via the Hashnode GraphQL API (`httpx`).

Endpoint (verified against Hashnode’s generated `schema.graphql`):

```default
POST https://gql.hashnode.com
```

Auth (a common gotcha):

```default
Authorization: <PersonalAccessToken>     # RAW token, NO "Bearer" prefix
```

Canonical SEO: the **\`\`originalArticleURL\`\`** field of the input carries the
Substack SSOT URL.

Draft vs publish (encoded here — verified, and it *drifts*):

- `publishPost(input: PublishPostInput!)` **always publishes live** — there
  is no draft flag on it.
- To create a **draft**, use the *separate* `createDraft(input: CreateDraftInput!)`
  mutation (its input mirrors `PublishPostInput`).

So this adapter picks the mutation based on `config.publish_as_draft`. The
older `createPublicationStory` mutation and `api.hashnode.com` host are
removed — don’t use them.

### Functions

| [`publish`](_autosummary/article.adapters.hashnode.html.md#article.adapters.hashnode.publish)(article, \*, canonical_url, config, ...)   | Build the Hashnode request for `article`, `originalArticleURL` set to the SSOT.   |
|-----------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------|

### *async* article.adapters.hashnode.publish(article, `*`, canonical_url, config, secrets)

Build the Hashnode request for `article`, `originalArticleURL` set to the SSOT.

A stub: it sends nothing, and its result says so (`PublishResult.manual()`).

```pycon
>>> import asyncio
>>> from article.config import Article, HashnodeConfig
>>> art = Article(title="T", slug="t", content_markdown="x", tags=["Python"])
>>> res = asyncio.run(publish(
...     art, canonical_url="https://me.substack.com/p/t",
...     config=HashnodeConfig(publish_as_draft=True),
...     secrets={"token": "pat", "publication_id": "pub123"},
... ))
>>> res.detail["variables"]["input"]["originalArticleURL"]
'https://me.substack.com/p/t'
>>> res.detail["mutation"].startswith("mutation CreateDraft")  # draft path
True
>>> res.detail["variables"]["input"]["tags"]
[{'name': 'Python', 'slug': 'python'}]
```

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)


# _autosummary/article.adapters.medium.html.md

# article.adapters.medium

Medium adapter — Phase 2, as an honest manual step (“Import a story”).

Medium’s REST API is closed to new integrations (no new integration tokens
are issued, and the API docs repository is archived), so this adapter does
**not** post anything. Medium’s own *Import a story* tool is the supported
route, and it sets the imported story’s canonical link to the original URL,
which is exactly the SEO handoff this pipeline exists for.

The adapter returns a [`manual()`](_autosummary/article.base.html.md#article.base.PublishResult.manual) result whose
`next_step` names the URL to import and where to paste it. Nothing is ever
published to Medium.

### Module Attributes

| [`MEDIUM_IMPORT_URL`](_autosummary/article.adapters.medium.html.md#article.adapters.medium.MEDIUM_IMPORT_URL)   | Medium's "Import a story" page (Profile menu > Stories > Import a story).   |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------|

### Functions

| [`import_steps`](_autosummary/article.adapters.medium.html.md#article.adapters.medium.import_steps)(canonical_url)                      | The one-line instruction for importing `canonical_url` into Medium.      |
|---------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------|
| [`publish`](_autosummary/article.adapters.medium.html.md#article.adapters.medium.publish)(article, \*, canonical_url, config, ...) | Return the *Import a story* step for `article`; sends nothing to Medium. |

### article.adapters.medium.MEDIUM_IMPORT_URL *= 'https://medium.com/p/import'*

Medium’s “Import a story” page (Profile menu > Stories > Import a story).

### article.adapters.medium.import_steps(canonical_url)

The one-line instruction for importing `canonical_url` into Medium.

```pycon
>>> import_steps("https://me.substack.com/p/t")
'Once https://me.substack.com/p/t is live, open https://medium.com/p/import, ...'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### *async* article.adapters.medium.publish(article, `*`, canonical_url, config, secrets)

Return the *Import a story* step for `article`; sends nothing to Medium.

```pycon
>>> import asyncio
>>> from article.config import Article, MediumConfig
>>> art = Article(title="T", slug="t", content_markdown="x")
>>> res = asyncio.run(publish(
...     art, canonical_url="https://me.substack.com/p/t",
...     config=MediumConfig(), secrets={},
... ))
>>> res.state.value, res.detail["import_url"]
('manual', 'https://me.substack.com/p/t')
```

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)


# _autosummary/article.adapters.substack.html.md

# article.adapters.substack

Substack adapter — Phase 1 primary: an **unpublished draft**, via python-substack.

Substack has no official write API. This adapter uses the unofficial
[python-substack](https://github.com/ma2za/python-substack) library (MIT;
install with `pip install 'article[substack]'`), which converts Markdown to
Substack’s editor document, including `[^n]` footnotes,
`![alt](src "caption")` captions and `$...$` LaTeX, and uploads local
images to Substack’s CDN.

**Drafts only.** The adapter creates a draft and stops; it has no code path
that publishes. Review the draft in the Substack editor and publish it there.
`publish_as_draft=False` is refused with an explanation.

Before anything is uploaded, [`preflight()`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.preflight) checks the Markdown for what
the converter would lose silently, and refuses it with every problem listed:

- **tables** (Substack has no table node): refused by default, kept as a
  monospace code block with `tables="code"`, rendered to a PNG with
  `tables="image"` (needs Pillow: `pip install 'article[images]'`), or replaced
  by whatever a callable returns, never dropped;
- an **image sharing a paragraph with text** (the converter keeps only its
  alt text): put the image in its own paragraph, caption in the title slot;
- a **local image that does not exist** (paths resolve against the article’s
  `assets_dir`, the source file’s directory) or that sits **inside a list, quote
  or footnote** (Substack’s editor is not known to accept those; move it to the top
  level). Local image paths are rewritten to absolute ones, so conversion never
  depends on, or changes, the process’s working directory;
- a **raw HTML block** (the converter drops it), except a paragraph holding only one
  `<img src alt title width>` tag, which is read as `![alt](src "title")` (the only
  way to size an image that GitHub also honours): `width="480"` or `"60%"` becomes
  the image node’s `resizeWidth` (display size only: the upload stays full
  resolution), capped at the column width, [`COLUMN_WIDTH`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.COLUMN_WIDTH).

The result’s `url` is the post’s public address once published
(`<publication>/p/<slug>`), which the engine records as the canonical URL;
`detail["edit_url"]` opens the draft in the editor.

**Updating in place.** With `config.draft_id` set (the CLI’s `--update` fills it
from the state store), the existing draft is rewritten with python-substack’s
`update_draft_from_markdown` instead of creating a new one. The draft’s revision
(recorded when it was created or last updated) guards against clobbering edits made
in Substack’s editor: a changed draft is refused unless `config.overwrite_edits`.
The title is not updated in place.

The client is a seam: pass `api=` (anything with python-substack’s `Api`
methods) to [`create_substack_draft()`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.create_substack_draft); tests pass a fake.

### Module Attributes

| [`COLUMN_WIDTH`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.COLUMN_WIDTH)   | the most an image is displayed at.                                                                                |
|-----------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------|
| [`TablePolicy`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.TablePolicy)    | refuse it, keep it as a code block, or replace it with the Markdown a callable returns (e.g. an image reference). |

### Functions

| [`create_substack_draft`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.create_substack_draft)(article, \*[, config, ...])   | Create an **unpublished** Substack draft of `article`; never publishes.                                            |
|------------------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------------------------------------|
| [`display_width`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.display_width)(value, \*[, what])                    | Pixels from an `<img>` width (`"480"`, `"480px"`, `"60%"`), capped at the column.                                  |
| [`draft_document`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.draft_document)(article, markdown, \*, config)       | The draft payload python-substack posts (`draft_body` is a JSON string).                                           |
| [`dry_run`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.dry_run)(article, \*[, config, tables])              | Preflight and convert `article` without credentials or network; report counts.                                     |
| [`image_size`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.image_size)(path)                                    | `(width, height)` of a PNG, GIF or JPEG file read from its header, else `None`.                                    |
| [`make_substack_api`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.make_substack_api)(secrets, \*[, publication_url])   | A logged-in python-substack `Api` from `secrets` (cookies preferred).                                              |
| [`preflight`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.preflight)(markdown, \*[, assets_dir, tables, ...])  | Check `markdown` for content Substack would lose; return it ready to convert.                                      |
| [`publish`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.publish)(article, \*[, canonical_url, api, tables])  | Registry entry point: [`create_substack_draft()`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.create_substack_draft) off the event loop. |
| [`render_table_image`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.render_table_image)(table_markdown, \*[, ...])       | Render a Markdown table to a PNG and return the Markdown image that shows it.                                      |
| [`summarize_document`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.summarize_document)(draft)                           | Count what survived conversion: footnotes, images, captions, LaTeX, ...                                            |

### article.adapters.substack.COLUMN_WIDTH *= 728*

the most an image is displayed at.

* **Type:**
  The width, in pixels, of Substack’s post column

### article.adapters.substack.TablePolicy

refuse it, keep it as a code block, or
replace it with the Markdown a callable returns (e.g. an image reference).

* **Type:**
  How a Markdown table is handled

alias of [`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[‘error’, ‘code’, ‘image’] | `Callable`[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

### article.adapters.substack.create_substack_draft(article, `*`, config=None, secrets=None, api=None, tables=None)

Create an **unpublished** Substack draft of `article`; never publishes.

`api` defaults to a python-substack `Api` built from `secrets`;
`tables` defaults to `config.tables`.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

### article.adapters.substack.display_width(value, `*`, what='width')

Pixels from an `<img>` width (`"480"`, `"480px"`, `"60%"`), capped at the column.

```pycon
>>> display_width("480"), display_width("60%"), display_width("2000px")
(480, 437, 728)
```

* **Return type:**
  [`int`](https://docs.python.org/3/builtins/functions.html#int)

### article.adapters.substack.draft_document(article, markdown, `*`, config, api=None, user_id=0, widths=None)

The draft payload python-substack posts (`draft_body` is a JSON string).

`markdown` is what [`preflight()`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.preflight) returned (its local image paths are
absolute), `widths` the display widths it reported. With `api=None` nothing is
uploaded (so only remote images can be given their width).

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)

### article.adapters.substack.dry_run(article, `*`, config=None, tables=None)

Preflight and convert `article` without credentials or network; report counts.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### article.adapters.substack.image_size(path)

`(width, height)` of a PNG, GIF or JPEG file read from its header, else `None`.

Stdlib only; other formats are measured with Pillow when it is installed.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`int`](https://docs.python.org/3/builtins/functions.html#int), [`int`](https://docs.python.org/3/builtins/functions.html#int)]]

### article.adapters.substack.make_substack_api(secrets, `*`, publication_url=None)

A logged-in python-substack `Api` from `secrets` (cookies preferred).

### article.adapters.substack.preflight(markdown, `*`, assets_dir=None, tables='error', widths=None, default_width=None)

Check `markdown` for content Substack would lose; return it ready to convert.

Returns `(markdown, warnings)`, where tables have been replaced per
`tables` and each paragraph of one `<img>` tag is the Markdown image it stands
for. Raises [`AdapterError`](_autosummary/article.base.html.md#article.base.AdapterError) listing every problem at once.

`widths`, when given, is filled with the display width (pixels) of each image,
by the source it has in the returned Markdown: its own `width` if it came as an
`<img>` with one, else `default_width` (capped at [`COLUMN_WIDTH`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.COLUMN_WIDTH)).

```pycon
>>> md, warnings = preflight("| a | b |\n|---|---|\n| 1 | 2 |\n", tables="code")
>>> md.splitlines()[0]
'```'
>>> preflight("| a | b |\n|---|---|\n| 1 | 2 |\n")
Traceback (most recent call last):
...
article.base.AdapterError: substack: 1 problem(s) ... body line 1 ("| a | b |"): a table ...
```

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`list`](https://docs.python.org/3/builtins/stdtypes.html#list)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]]

### *async* article.adapters.substack.publish(article, `*`, canonical_url=None, config, secrets, api=None, tables=None)

Registry entry point: [`create_substack_draft()`](_autosummary/article.adapters.substack.html.md#article.adapters.substack.create_substack_draft) off the event loop.

The name is the registry’s contract; what it does is create a **draft**.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

### article.adapters.substack.render_table_image(table_markdown, `*`, out_dir=None, scale=2)

Render a Markdown table to a PNG and return the Markdown image that shows it.

The file name is the content hash, so re-running reuses the file. Needs Pillow.
`out_dir` defaults to a folder under the system temp directory.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### article.adapters.substack.summarize_document(draft)

Count what survived conversion: footnotes, images, captions, LaTeX, …

```pycon
>>> summarize_document({"draft_body": '{"type": "doc", "content": '
...     '[{"type": "footnote", "content": []}]}'})
{'footnotes': 1}
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`int`](https://docs.python.org/3/builtins/functions.html#int)]


# _autosummary/article.base.html.md

# article.base

Core vocabulary for the `article` publishing pipeline.

This module holds only *foundational* types — the names every other layer
speaks in — and no business logic:

- `PlatformName` and the platform-name constants
  (`SUBSTACK`, `MEDIUM`, `DEV_TO`, `HASHNODE`).
- [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult) — the immutable, per-platform outcome of one publish
  attempt, with [`PublishResult.success()`](_autosummary/article.base.html.md#article.base.PublishResult.success) / [`failure()`](_autosummary/article.base.html.md#article.base.PublishResult.failure)
  / [`skipped()`](_autosummary/article.base.html.md#article.base.PublishResult.skipped) constructors so call sites read declaratively.
- [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary) — the structured result of a whole phase (a tuple of
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult) plus the resolved `canonical_url`).
- The package exception hierarchy, all rooted at [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError).

Keeping these here (rather than scattered) is the SSOT for the package’s shared
types and keeps import edges acyclic: `base` imports nothing from the package.

### Module Attributes

| [`PRIMARY_PLATFORM`](_autosummary/article.base.html.md#article.base.PRIMARY_PLATFORM)    | The primary platform whose assigned public URL becomes the canonical SSOT.        |
|----------------------------------------------------------------------|-----------------------------------------------------------------------------------|
| [`SECONDARY_PLATFORMS`](_autosummary/article.base.html.md#article.base.SECONDARY_PLATFORMS) | The platforms syndicated to in phase 2, each pointing canonically at the primary. |
| [`ALL_PLATFORMS`](_autosummary/article.base.html.md#article.base.ALL_PLATFORMS)       | All known platforms, primary first.                                               |

### Classes

| [`Phase`](_autosummary/article.base.html.md#article.base.Phase)(\*values)                             | The two pipeline phases, named exactly as their CLI commands.          |
|----------------------------------------------------------------------------------------------|------------------------------------------------------------------------|
| [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)(platform, state[, url, ...])  | Immutable outcome of one platform publish attempt.                     |
| [`PublishState`](_autosummary/article.base.html.md#article.base.PublishState)(\*values)                      | Outcome state of a single platform publish attempt.                    |
| [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)(phase, results[, canonical_url]) | Structured result of one pipeline phase across all targeted platforms. |

### Exceptions

| [`AdapterError`](_autosummary/article.base.html.md#article.base.AdapterError)           | A platform adapter could not complete its publish attempt.                  |
|-------------------------------------------------------------------------|-----------------------------------------------------------------------------|
| [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)           | Base class for every error this package raises deliberately.                |
| [`ArticleValidationError`](_autosummary/article.base.html.md#article.base.ArticleValidationError) | An article JSON file failed schema validation (with a friendly message).    |
| [`CanonicalUrlMissing`](_autosummary/article.base.html.md#article.base.CanonicalUrlMissing)    | Phase 2 was requested before phase 1 recorded a canonical_url.              |
| [`CanonicalUrlNotLive`](_autosummary/article.base.html.md#article.base.CanonicalUrlNotLive)    | Phase 2 was requested while the primary post is still an unpublished draft. |
| [`ConfigError`](_autosummary/article.base.html.md#article.base.ConfigError)            | Required configuration or secret is missing/invalid.                        |
| [`UnknownPlatformError`](_autosummary/article.base.html.md#article.base.UnknownPlatformError)   | No adapter is registered under the requested platform name.                 |

### article.base.ALL_PLATFORMS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['substack', 'medium', 'dev_to', 'hashnode'], ...]* *= ('substack', 'medium', 'dev_to', 'hashnode')*

All known platforms, primary first.

### *exception* article.base.AdapterError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

A platform adapter could not complete its publish attempt.

### *exception* article.base.ArticleError

Bases: [`Exception`](https://docs.python.org/3/builtins/exceptions.html#Exception)

Base class for every error this package raises deliberately.

### *exception* article.base.ArticleValidationError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

An article JSON file failed schema validation (with a friendly message).

### *exception* article.base.CanonicalUrlMissing

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Phase 2 was requested before phase 1 recorded a canonical_url.

### *exception* article.base.CanonicalUrlNotLive

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Phase 2 was requested while the primary post is still an unpublished draft.

The recorded canonical URL is the post’s *future* address, so syndicating now
would point other platforms at a 404.

### *exception* article.base.ConfigError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError)

Required configuration or secret is missing/invalid.

### article.base.PRIMARY_PLATFORM *: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['substack', 'medium', 'dev_to', 'hashnode']* *= 'substack'*

The primary platform whose assigned public URL becomes the canonical SSOT.

### *class* article.base.Phase(\*values)

Bases: [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Enum`](https://docs.python.org/3/library/enum.html#enum.Enum)

The two pipeline phases, named exactly as their CLI commands.

### *class* article.base.PublishResult(platform, state, url=None, status=None, canonical_url=None, error=None, detail=dict())

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Immutable outcome of one platform publish attempt.

Construct via the classmethods rather than the raw initializer so intent is
explicit at the call site:

```pycon
>>> PublishResult.success("medium", url="https://medium.com/p/x", status="draft").ok
True
>>> r = PublishResult.failure("hashnode", error="HTTP 401")
>>> r.ok, r.state.value, r.error
(False, 'failed', 'HTTP 401')
>>> PublishResult.skipped("dev_to", reason="not configured").state.value
'skipped'
>>> PublishResult.manual("medium", next_step="import it").ok
False
```

#### as_record()

A JSON-serializable summary, suitable for the state store.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *classmethod* failure(platform, `*`, error, detail=None)

A failed attempt on `platform` — the run continues past it.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *classmethod* manual(platform, `*`, next_step, canonical_url=None, detail=None)

Nothing was sent to `platform`; `next_step` says what a person must do.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *property* ok *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True iff the attempt succeeded.

#### *classmethod* skipped(platform, `*`, reason, detail=None)

`platform` was not attempted (e.g. absent from the article config).

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

#### *classmethod* success(platform, `*`, url=None, status=None, canonical_url=None, detail=None)

A successful publish/draft to `platform`.

* **Return type:**
  [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult)

### *class* article.base.PublishState(\*values)

Bases: [`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Enum`](https://docs.python.org/3/library/enum.html#enum.Enum)

Outcome state of a single platform publish attempt.

#### MANUAL *= 'manual'*

the result carries
the steps for a person to do by hand (`detail["next_step"]`).

* **Type:**
  Nothing was sent (no usable API, or no adapter for it yet)

### *class* article.base.RunSummary(phase, results, canonical_url=None)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Structured result of one pipeline phase across all targeted platforms.

```pycon
>>> results = (
...     PublishResult.success("medium", url="m"),
...     PublishResult.failure("dev_to", error="boom"),
... )
>>> summary = RunSummary(phase="syndicate-secondary", results=results, canonical_url="c")
>>> summary.ok
False
>>> [r.platform for r in summary.failures]
['dev_to']
>>> summary.by_platform["medium"].url
'm'
```

#### as_record()

A JSON-serializable summary, suitable for the state store.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### *property* by_platform *: [dict](https://docs.python.org/3/builtins/stdtypes.html#dict)[[str](https://docs.python.org/3/builtins/stdtypes.html#str), [PublishResult](_autosummary/article.base.html.md#article.base.PublishResult)]*

Results keyed by platform name.

#### *property* failures *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that failed.

#### *property* manual_steps *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that need a person to finish them by hand.

#### *property* ok *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

True iff no targeted platform failed (skipped platforms don’t count).

#### render()

A compact human-readable, multi-line summary.

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

#### *property* successes *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[PublishResult](_autosummary/article.base.html.md#article.base.PublishResult), ...]*

The subset of results that succeeded.

### article.base.SECONDARY_PLATFORMS *: [tuple](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['substack', 'medium', 'dev_to', 'hashnode'], ...]* *= ('medium', 'dev_to', 'hashnode')*

The platforms syndicated to in phase 2, each pointing canonically at the primary.

### *exception* article.base.UnknownPlatformError

Bases: [`ArticleError`](_autosummary/article.base.html.md#article.base.ArticleError), [`KeyError`](https://docs.python.org/3/builtins/exceptions.html#KeyError)

No adapter is registered under the requested platform name.


# _autosummary/article.config.html.md

# article.config

Domain schema + configuration facade.

Two concerns live here, both expressed as Pydantic v2 models so validation is
declarative and the SSOT for *shape*:

1. **The article domain model** ([`Article`](_autosummary/article.config.html.md#article.config.Article) + the per-platform config
   models) — parsed from a standardized JSON file via [`load_article()`](_autosummary/article.config.html.md#article.config.load_article),
   which turns raw Pydantic tracebacks into a single actionable message
   (which field, why).
2. **Runtime settings/secrets** ([`Settings`](_autosummary/article.config.html.md#article.config.Settings)) — API tokens and Substack
   credentials loaded from `.env` / the environment via
   [`load_settings()`](_autosummary/article.config.html.md#article.config.load_settings), the single facade the rest of the package calls.

   Secrets are marked `repr=False` so they never leak into logs or tracebacks.

Per-platform presence is the on/off switch: a platform absent from
`article.platforms` is simply skipped.

### Functions

| [`load_article`](_autosummary/article.config.html.md#article.config.load_article)(source)          | Load and validate an [`Article`](_autosummary/article.config.html.md#article.config.Article) from a file, a JSON string, or a mapping.   |
|--------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------|
| [`load_settings`](_autosummary/article.config.html.md#article.config.load_settings)(\*[, env_file]) | Load [`Settings`](_autosummary/article.config.html.md#article.config.Settings) from `.env` / environment, with optional overrides.        |

### Classes

| [`Article`](_autosummary/article.config.html.md#article.config.Article)(\*, title[, subtitle, tags, ...])          | A single-source-of-truth article authored once and published everywhere.           |
|-----------------------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| [`DevToConfig`](_autosummary/article.config.html.md#article.config.DevToConfig)(\*[, publish_as_draft, title, ...])    | Dev.to / Forem syndication options (`canonical_url` carries SEO).                  |
| [`HashnodeConfig`](_autosummary/article.config.html.md#article.config.HashnodeConfig)(\*[, publish_as_draft, title, ...]) | Hashnode syndication options (`originalArticleURL` carries SEO).                   |
| [`MediumConfig`](_autosummary/article.config.html.md#article.config.MediumConfig)(\*[, publish_as_draft, title, ...])   | Medium syndication options.                                                        |
| [`PlatformConfigs`](_autosummary/article.config.html.md#article.config.PlatformConfigs)(\*[, substack, medium, ...])       | Per-platform map.                                                                  |
| [`Settings`](_autosummary/article.config.html.md#article.config.Settings)([_case_sensitive, ...])                   | Secrets and runtime config, loaded from environment / `.env`.                      |
| [`SubstackConfig`](_autosummary/article.config.html.md#article.config.SubstackConfig)(\*[, publish_as_draft, title, ...]) | Primary platform: creates an **unpublished draft** (it defines the canonical URL). |

### *class* article.config.Article(\*, title, subtitle=None, slug, content_markdown, tags=<factory>, keywords=<factory>, cover_image_url=None, description=None, assets_dir=None, platforms=<factory>)

Bases: `BaseModel`

A single-source-of-truth article authored once and published everywhere.

```pycon
>>> art = Article(
...     title="Hello World",
...     slug="hello-world",
...     content_markdown="# Hi\n\nBody text.",
...     tags=["python", "automation"],
...     platforms=PlatformConfigs(medium=MediumConfig(), dev_to=DevToConfig()),
... )
>>> art.slug
'hello-world'
>>> sorted(art.platforms.configured())
['dev_to', 'medium']
```

#### assets_dir *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

Directory that relative image paths in `content_markdown` resolve
against. [`load_article()`](_autosummary/article.config.html.md#article.config.load_article) sets it to the source file’s directory.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid', 'str_strip_whitespace': True}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* article.config.DevToConfig(`*`, publish_as_draft=True, title=None, tags=None, organization_id=None, series=None)

Bases: `_PlatformConfig`

Dev.to / Forem syndication options (`canonical_url` carries SEO).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* article.config.HashnodeConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_id=None, series_id=None, subtitle=None)

Bases: `_PlatformConfig`

Hashnode syndication options (`originalArticleURL` carries SEO).

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### publication_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

ObjectId of the target publication; else taken from settings.

### *class* article.config.MediumConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_id=None, notify_followers=False, license='all-rights-reserved')

Bases: `_PlatformConfig`

Medium syndication options.

Medium’s API is closed to new integrations, so the adapter does not post:
it returns the *Import a story* steps (which set the canonical link). The
fields below are kept so existing article files still validate.

#### license *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

One of Medium’s license enum values.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### publication_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

Publish under a Medium publication instead of the user profile.

### *class* article.config.PlatformConfigs(`*`, substack=None, medium=None, dev_to=None, hashnode=None)

Bases: `BaseModel`

Per-platform map. A `None` (absent) entry means *skip that platform*.

#### configured()

The subset of platforms that are present (non-`None`), keyed by name.

```pycon
>>> PlatformConfigs(medium=MediumConfig()).configured().keys()
dict_keys(['medium'])
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`Literal`](https://docs.python.org/3/library/typing.html#typing.Literal)[`'substack'`, `'medium'`, `'dev_to'`, `'hashnode'`], `_PlatformConfig`]

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

### *class* article.config.Settings(\_case_sensitive=None, \_nested_model_default_partial_update=None, \_env_prefix=None, \_env_prefix_target=None, \_env_file=PosixPath('.'), \_env_file_encoding=None, \_env_file_depth=None, \_env_ignore_empty=None, \_env_nested_delimiter=None, \_env_nested_max_split=None, \_env_parse_none_str=None, \_env_parse_enums=None, \_cli_prog_name=None, \_cli_parse_args=None, \_cli_settings_source=None, \_cli_parse_none_str=None, \_cli_hide_none_type=None, \_cli_avoid_json=None, \_cli_enforce_required=None, \_cli_use_class_docs_for_groups=None, \_cli_show_env_vars=None, \_cli_exit_on_error=None, \_cli_prefix=None, \_cli_flag_prefix_char=None, \_cli_implicit_flags=None, \_cli_ignore_unknown_args=None, \_cli_kebab_case=None, \_cli_shortcuts=None, \_secrets_dir=None, \_build_sources=None, `*`, substack_cookies=None, substack_cookies_path=None, substack_email=None, substack_password=None, substack_publication_url=None, medium_token=None, medium_user_id=None, devto_api_key=None, hashnode_token=None, hashnode_publication_id=None, state_path='pipeline_state.json')

Bases: `BaseSettings`

Secrets and runtime config, loaded from environment / `.env`.

Env var names are the field names upper-cased (e.g. `MEDIUM_TOKEN`,
`DEVTO_API_KEY`, `SUBSTACK_EMAIL`). Use [`load_settings()`](_autosummary/article.config.html.md#article.config.load_settings) rather
than constructing this directly.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[SettingsConfigDict]* *= {'arbitrary_types_allowed': True, 'case_sensitive': False, 'cli_avoid_json': False, 'cli_enforce_required': False, 'cli_exit_on_error': True, 'cli_flag_prefix_char': '-', 'cli_hide_none_type': False, 'cli_ignore_unknown_args': False, 'cli_implicit_flags': False, 'cli_kebab_case': False, 'cli_parse_args': None, 'cli_parse_none_str': None, 'cli_prefix': '', 'cli_prog_name': None, 'cli_shortcuts': None, 'cli_show_env_vars': False, 'cli_use_class_docs_for_groups': False, 'enable_decoding': True, 'env_file': '.env', 'env_file_depth': 0, 'env_file_encoding': 'utf-8', 'env_ignore_empty': False, 'env_nested_delimiter': None, 'env_nested_max_split': None, 'env_parse_enums': None, 'env_parse_none_str': None, 'env_prefix': '', 'env_prefix_target': 'variable', 'extra': 'ignore', 'json_file': None, 'json_file_encoding': None, 'nested_model_default_partial_update': False, 'protected_namespaces': ('model_validate', 'model_dump', 'settings_cached', 'settings_clear_cache', 'settings_customise_sources'), 'secrets_case_sensitive': None, 'secrets_dir': None, 'secrets_dir_max_size': None, 'secrets_dir_missing': None, 'secrets_nested_delimiter': None, 'secrets_nested_subdir': None, 'secrets_prefix': None, 'toml_file': None, 'validate_default': True, 'yaml_config_section': None, 'yaml_file': None, 'yaml_file_encoding': None}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### secrets_for(platform)

The minimal secrets/identity an adapter needs — injected, not global.

Returning only the relevant subset keeps adapters from reaching into a
global `Settings` (dependency injection + least privilege).

```pycon
>>> s = Settings(medium_token="t", medium_user_id="u", _env_file=None)
>>> s.secrets_for("medium") == {"token": "t", "user_id": "u"}
True
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

#### state_path *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

JSON state store path (the canonical_url SSOT lives here, keyed by slug).

### *class* article.config.SubstackConfig(`*`, publish_as_draft=True, title=None, tags=None, publication_url=None, section_id=None, send_email=False, audience='everyone', tables='error', draft_id=None, expected_revision=None, overwrite_edits=False, image_width=None)

Bases: `_PlatformConfig`

Primary platform: creates an **unpublished draft** (it defines the canonical URL).

This tool never publishes to Substack: `publish_as_draft=False` is refused
by the adapter. Review the draft and press *Publish* in the Substack editor.

#### audience *: [str](https://docs.python.org/3/builtins/stdtypes.html#str)*

everyone / only_paid / founding / only_free.

* **Type:**
  Audience visibility

#### draft_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Update this existing draft in place instead of creating a new one (the CLI’s
`--update` fills it, and `expected_revision`, from the state store).

#### expected_revision *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[dict](https://docs.python.org/3/builtins/stdtypes.html#dict)]*

The draft’s revision as last recorded; a draft edited since is refused.

#### image_width *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Default display width (pixels, at most the 728 px column) of images that have no
width of their own; `<img width="...">` sets one per image. Display only.

#### model_config *: [ClassVar](https://docs.python.org/3/library/typing.html#typing.ClassVar)[ConfigDict]* *= {'extra': 'forbid'}*

Configuration for the model, should be a dictionary conforming to [`ConfigDict`][pydantic.config.ConfigDict].

#### overwrite_edits *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Overwrite edits made in the Substack editor since `expected_revision`.

#### publication_url *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[str](https://docs.python.org/3/builtins/stdtypes.html#str)]*

`https://<sub>.substack.com` (or custom domain); else taken from settings.

#### publish_as_draft *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Default to a draft for visual QA before going public. Overridden per platform.

#### section_id *: [Optional](https://docs.python.org/3/library/typing.html#typing.Optional)[[int](https://docs.python.org/3/builtins/functions.html#int)]*

Optional Substack section id to file the post under.

#### send_email *: [bool](https://docs.python.org/3/builtins/functions.html#bool)*

Kept for article-file compatibility; unused, since this tool never publishes.

#### tables *: [Literal](https://docs.python.org/3/library/typing.html#typing.Literal)['error', 'code', 'image']*

What to do with a Markdown table, which Substack cannot represent:
`"error"` (refuse, naming every table) or `"code"` (keep it as a
monospace code block). Never dropped silently.

### article.config.load_article(source)

Load and validate an [`Article`](_autosummary/article.config.html.md#article.config.Article) from a file, a JSON string, or a mapping.

A file is either an article JSON file or a plain Markdown file (`.md` /
`.markdown`; see [`article.md_source`](_autosummary/article.md_source.html.md#module-article.md_source) for how its title, slug and
front matter are read). Relative image paths in either resolve against the
file’s directory (`assets_dir`) unless the article sets its own.

Validation failures are re-raised as [`ArticleValidationError`](_autosummary/article.base.html.md#article.base.ArticleValidationError)
with a single message naming each offending field — not a raw traceback.

```pycon
>>> load_article({
...     "title": "Hello",
...     "slug": "hello-world",
...     "content_markdown": "x",
...     "platforms": {"dev_to": {}},
... }).slug
'hello-world'
```

```pycon
>>> load_article({"title": "x"})
Traceback (most recent call last):
...
article.base.ArticleValidationError: Invalid article ...slug... content_markdown...
```

```pycon
>>> load_article({"title": "x", "slug": "Bad Slug", "content_markdown": "y"})
Traceback (most recent call last):
...
article.base.ArticleValidationError: Invalid article ...slug: String should match pattern...
```

* **Return type:**
  [`Article`](_autosummary/article.config.html.md#article.config.Article)

### article.config.load_settings(`*`, env_file=None, \*\*overrides)

Load [`Settings`](_autosummary/article.config.html.md#article.config.Settings) from `.env` / environment, with optional overrides.

The single configuration facade. `env_file=None` uses the default lookup
(`.env` in the working directory); pass an explicit path to point
elsewhere; pass keyword `overrides` to set fields directly (tests, CLI).

* **Return type:**
  [`Settings`](_autosummary/article.config.html.md#article.config.Settings)


# _autosummary/article.engine.html.md

# article.engine

Orchestration engine — the two-phase, canonical-URL SSOT pipeline.

The engine sequences the workflow, resolves adapters from the registry, and
injects each adapter’s config + secrets. It owns the one rule that makes the
whole package cohere:

> Phase 1 (`publish_primary`) publishes to the primary platform (Substack),
> captures the live public URL it assigns, and writes it to the state store
> as `canonical_url` — the single source of truth.

> Phase 2 (`syndicate_secondary`), run later, reads that `canonical_url`
> back and injects it into every secondary platform’s payload, so each emits
> `<link rel="canonical">` pointing at the primary. If phase 1 never ran,
> phase 2 refuses to proceed ([`CanonicalUrlMissing`](_autosummary/article.base.html.md#article.base.CanonicalUrlMissing)).

Reliability: a failure on one platform is caught, logged, recorded to the
state store, and the run continues with the remaining platforms — one failure
never aborts the sequence. Every phase returns a structured
[`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary).

Simple things simple (module-level [`publish_primary()`](_autosummary/article.engine.html.md#article.engine.publish_primary) /
[`syndicate_secondary()`](_autosummary/article.engine.html.md#article.engine.syndicate_secondary) build a default engine); complex things possible
(construct [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine) with an injected store, settings, or adapter
resolver for testing and alternate backends).

### Module Attributes

| [`DFLT_LIVE_TIMEOUT`](_autosummary/article.engine.html.md#article.engine.DFLT_LIVE_TIMEOUT)   | Seconds the draft-liveness GET may take before the URL counts as not live.   |
|----------------------------------------------------------------------|------------------------------------------------------------------------------|

### Functions

| [`build_engine`](_autosummary/article.engine.html.md#article.engine.build_engine)(\*[, settings, store])               | Construct a [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine) with sensible defaults.   |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------|
| [`publish_primary`](_autosummary/article.engine.html.md#article.engine.publish_primary)(article, \*[, settings, store])   | Phase 1 facade: publish to the primary platform and record canonical_url.                             |
| [`syndicate_secondary`](_autosummary/article.engine.html.md#article.engine.syndicate_secondary)(article, \*[, settings, ...]) | Phase 2 facade: syndicate to secondaries with the canonical_url injected.                             |
| [`url_is_live`](_autosummary/article.engine.html.md#article.engine.url_is_live)(url, \*[, timeout])                   | Whether one GET of `url` answers 2xx (redirects followed); any failure is False.                      |

### Classes

| [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine)(settings, store[, ...])   | Coordinates the publishing phases over an injected store + settings.   |
|-------------------------------------------------------------------------------------------|------------------------------------------------------------------------|

### article.engine.DFLT_LIVE_TIMEOUT *= 10.0*

Seconds the draft-liveness GET may take before the URL counts as not live.

### *class* article.engine.PipelineEngine(settings, store, resolve_adapter=<function get_adapter>, is_live=<function url_is_live>)

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

Coordinates the publishing phases over an injected store + settings.

* **Parameters:**
  * **settings** ([`Settings`](_autosummary/article.config.html.md#article.config.Settings)) – secrets/runtime config facade.
  * **store** ([`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)) – the state store (any `MutableMapping` keyed by slug).
  * **resolve_adapter** ([`Callable`](https://docs.python.org/3/library/typing.html#typing.Callable)[[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)], [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)]) – registry lookup (injected for testing / overrides).

#### is_live(`*`, timeout=10.0)

`url -> bool`: is the canonical URL live? Asked in phase 2 unless the
primary post is recorded as published. Defaults to one HTTP GET ([`url_is_live()`](_autosummary/article.engine.html.md#article.engine.url_is_live)).

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

#### *async* publish_primary(article)

Publish to the primary platform and record its URL as `canonical_url`.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

#### resolve_adapter()

Resolve the adapter registered under `name`.

```pycon
>>> get_adapter("nope")
Traceback (most recent call last):
...
article.base.UnknownPlatformError: ...no adapter registered for 'nope'...
```

* **Return type:**
  [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)

#### *async* syndicate_secondary(article, `*`, platforms=None, allow_unpublished=False)

Syndicate to each configured secondary, injecting the canonical URL.

Raises [`CanonicalUrlMissing`](_autosummary/article.base.html.md#article.base.CanonicalUrlMissing) if phase 1 hasn’t
recorded a canonical URL for this slug yet, and
[`CanonicalUrlNotLive`](_autosummary/article.base.html.md#article.base.CanonicalUrlNotLive) if the primary post is not recorded
as published and its URL does not resolve (`allow_unpublished=True` skips the check).

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### article.engine.build_engine(`*`, settings=None, store=None)

Construct a [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine) with sensible defaults.

Defaults: settings from `.env`/environment, and a JSON state store at
`settings.state_path`. Pass either explicitly to override (tests, alt backends).

* **Return type:**
  [`PipelineEngine`](_autosummary/article.engine.html.md#article.engine.PipelineEngine)

### *async* article.engine.publish_primary(article, `*`, settings=None, store=None)

Phase 1 facade: publish to the primary platform and record canonical_url.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### *async* article.engine.syndicate_secondary(article, `*`, settings=None, store=None, platforms=None, allow_unpublished=False)

Phase 2 facade: syndicate to secondaries with the canonical_url injected.

* **Return type:**
  [`RunSummary`](_autosummary/article.base.html.md#article.base.RunSummary)

### article.engine.url_is_live(url, `*`, timeout=10.0)

Whether one GET of `url` answers 2xx (redirects followed); any failure is False.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)


# _autosummary/article.md_source.html.md

# article.md_source

Read an article from a plain Markdown file (no JSON envelope needed).

A Markdown file becomes the fields of an [`Article`](_autosummary/article.config.html.md#article.config.Article):

- **Front matter** (a leading `---` YAML block) supplies any article field
  directly: `title`, `subtitle`, `slug`, `tags`, `description`,
  `platforms`, …
- **Title**: front matter `title`, else the level-1 ATX heading
  (`# Title`) when there is exactly one, or when the first of several opens
  the file; anything else is ambiguous and refused. The heading used as the
  title is removed from the body, since every platform renders the title itself.
- **Slug**: front matter `slug`, else derived from the title.

```pycon
>>> fields = markdown_to_fields('''---
... subtitle: A test
... tags: [a, b]
... ---
... # Hello, World!
...
... Body text.[^1]
...
... [^1]: A note.
... ''')
>>> fields["title"], fields["slug"], fields["subtitle"], fields["tags"]
('Hello, World!', 'hello-world', 'A test', ['a', 'b'])
>>> fields["content_markdown"].splitlines()[0]
'Body text.[^1]'
```

### Functions

| [`markdown_to_fields`](_autosummary/article.md_source.html.md#article.md_source.markdown_to_fields)(text, \*[, origin])   | Article fields from Markdown text: front matter, then the H1 title, then the slug.   |
|-------------------------------------------------------------------------------------------|--------------------------------------------------------------------------------------|
| [`slugify`](_autosummary/article.md_source.html.md#article.md_source.slugify)(text)                            | A URL-safe slug: ASCII-folded, lowercase, hyphen-joined alphanumerics.               |

### article.md_source.markdown_to_fields(text, `*`, origin='<markdown>')

Article fields from Markdown text: front matter, then the H1 title, then the slug.

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### article.md_source.slugify(text)

A URL-safe slug: ASCII-folded, lowercase, hyphen-joined alphanumerics.

```pycon
>>> slugify("Déjà vu: the Agile Religion & the Agentic Reformation")
'deja-vu-the-agile-religion-the-agentic-reformation'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# _autosummary/article.published.html.md

# article.published

Read a published post back into ordered items: `fetch_published(url)`.

Turning a published post into another medium (a narrated video, a podcast) needs its
text and *every image, in order, with its position in the text*, plus each paragraph’s
links. [`fetch_published()`](_autosummary/article.published.html.md#article.published.fetch_published) fetches the page and [`parse_published()`](_autosummary/article.published.html.md#article.published.parse_published) reads it
(offline, from saved HTML) into a [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost): ordered blocks, each a plain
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

[`PublishedPost.to_markdown()`](_autosummary/article.published.html.md#article.published.PublishedPost.to_markdown) renders the items as the Markdown that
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

| [`fetch_published`](_autosummary/article.published.html.md#article.published.fetch_published)(url, \*[, assets_dir, ...])       | Fetch a published post and read it into ordered items.                                                                        |
|----------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------------------------------------------------------------|
| [`original_image_url`](_autosummary/article.published.html.md#article.published.original_image_url)(src)                           | The original image behind a Substack CDN fetch wrapper (others come back as they are).                                        |
| [`parse_published`](_autosummary/article.published.html.md#article.published.parse_published)(html, \*[, url, assets_dir, ...]) | Read a published post's HTML into a [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost) (no network unless asked). |

### Classes

| [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost)(url, title, items[, author, ...])   | A published post: its `title`, `url` and the ordered `items`.   |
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
  [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost)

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

Read a published post’s HTML into a [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost) (no network unless asked).

`reader(root, base_url) -> items` replaces the HTML-to-items step (the default reads
Substack’s markup, or any `<article>`/`<body>`).

With `assets_dir`, each image’s original is downloaded there (`download(url) ->
bytes`, by default an HTTP GET) and the item gets `local_file`.

* **Return type:**
  [`PublishedPost`](_autosummary/article.published.html.md#article.published.PublishedPost)


# _autosummary/article.registry.html.md

# article.registry

Adapter `Protocol` + an open-closed registry keyed by platform name.

Adding a platform means writing one async adapter function and decorating it
with [`register_adapter()`](_autosummary/article.registry.html.md#article.registry.register_adapter) — no edits to the engine, the CLI, or any switch
statement (open-closed). Adapters are plain async callables (favour functions
over classes) that satisfy [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter); they receive their config
and secrets by injection from the engine and never reach into globals.

### Functions

| [`available_adapters`](_autosummary/article.registry.html.md#article.registry.available_adapters)()   | The platform names with a registered adapter (sorted).   |
|-------------------------------------------------------------------------|----------------------------------------------------------|
| [`get_adapter`](_autosummary/article.registry.html.md#article.registry.get_adapter)(name)      | Resolve the adapter registered under `name`.             |
| [`is_registered`](_autosummary/article.registry.html.md#article.registry.is_registered)(name)    | Whether an adapter is registered under `name`.           |
| [`register_adapter`](_autosummary/article.registry.html.md#article.registry.register_adapter)(name) | Decorator registering an adapter callable under `name`.  |

### Classes

| [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)(\*args, \*\*kwargs)   | The contract every platform adapter satisfies.   |
|---------------------------------------------------------------------------------------|--------------------------------------------------|

### *class* article.registry.PublishAdapter(\*args, \*\*kwargs)

Bases: [`Protocol`](https://docs.python.org/3/library/typing.html#typing.Protocol)

The contract every platform adapter satisfies.

An adapter is an `async` callable. The engine injects:

- `article`: the validated [`Article`](_autosummary/article.config.html.md#article.config.Article).
- `canonical_url`: the SSOT URL (`None` only for the primary, which
  *defines* it; secondaries must receive and honour it).
- `config`: the platform’s config model (overrides + options).
- `secrets`: the minimal credentials/identity for this platform.

and receives a [`PublishResult`](_autosummary/article.base.html.md#article.base.PublishResult) back.

### article.registry.available_adapters()

The platform names with a registered adapter (sorted).

* **Return type:**
  [`tuple`](https://docs.python.org/3/builtins/stdtypes.html#tuple)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`...`](https://docs.python.org/3/builtins/constants.html#Ellipsis)]

### article.registry.get_adapter(name)

Resolve the adapter registered under `name`.

```pycon
>>> get_adapter("nope")
Traceback (most recent call last):
...
article.base.UnknownPlatformError: ...no adapter registered for 'nope'...
```

* **Return type:**
  [`PublishAdapter`](_autosummary/article.registry.html.md#article.registry.PublishAdapter)

### article.registry.is_registered(name)

Whether an adapter is registered under `name`.

* **Return type:**
  [`bool`](https://docs.python.org/3/builtins/functions.html#bool)

### article.registry.register_adapter(name)

Decorator registering an adapter callable under `name`.

```pycon
>>> @register_adapter("demo")
... async def publish(article, *, canonical_url, config, secrets):
...     ...
```


# _autosummary/article.state.html.md

# article.state

Pipeline state store — a `MutableMapping` facade over a JSON backend.

The canonical URL produced in phase 1 is the SSOT that ties the two phases
together, and it lives here, keyed by article `slug`. Exposing it as a
[`collections.abc.MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping) means callers depend only on the
mapping interface — the JSON file can later be swapped for SQLite, Redis, S3
(e.g. any `dol` store), or a cloud KV with zero changes upstream
(open-closed). Each value is a JSON-serializable per-article record, e.g.:

```default
{
    "slug": "hello-world",
    "title": "Hello World",
    "canonical_url": "https://me.substack.com/p/hello-world",
    "primary": {...},          # the last phase-1 run that succeeded (until one has, the latest)
    "primary_failure": {...},  # a later phase-1 run that did not (null once one does)
    "syndication": {"medium": {...}, "dev_to": {...}},
    "updated_at": "2026-06-21T...",
}
```

### Module Attributes

| [`CANONICAL_URL_KEY`](_autosummary/article.state.html.md#article.state.CANONICAL_URL_KEY)   | The state-record key holding the canonical SSOT URL.   |
|----------------------------------------------------------------------|--------------------------------------------------------|

### Functions

| [`default_state_store`](_autosummary/article.state.html.md#article.state.default_state_store)(state_path)   | Construct the default (JSON-file) state store at `state_path`.   |
|------------------------------------------------------------------------------------|------------------------------------------------------------------|

### Classes

| [`JsonStateStore`](_autosummary/article.state.html.md#article.state.JsonStateStore)(path)   | A whole-file JSON `MutableMapping` keyed by article slug.   |
|-------------------------------------------------------------------------|-------------------------------------------------------------|

### article.state.CANONICAL_URL_KEY *= 'canonical_url'*

The state-record key holding the canonical SSOT URL.

### *class* article.state.JsonStateStore(path)

Bases: [`MutableMapping`](https://docs.python.org/3/library/collections.abc.html#collections.abc.MutableMapping)

A whole-file JSON `MutableMapping` keyed by article slug.

Reads parse the file fresh and writes replace it atomically, so the file on
disk is always the source of truth (no in-memory drift) and never left
half-written.

```pycon
>>> import tempfile, os
>>> path = os.path.join(tempfile.mkdtemp(), "pipeline_state.json")
>>> store = JsonStateStore(path)
>>> store["hello-world"] = {"canonical_url": "https://me.substack.com/p/hello-world"}
>>> # A fresh instance over the same file sees the persisted record:
>>> JsonStateStore(path)["hello-world"]["canonical_url"]
'https://me.substack.com/p/hello-world'
>>> list(store)
['hello-world']
>>> len(store)
1
>>> del store["hello-world"]
>>> list(store)
[]
```

#### get_canonical_url(slug)

The recorded canonical URL for `slug`, or `None` if not yet set.

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str)]

#### set_canonical_url(slug, canonical_url)

Record `canonical_url` for `slug` (the phase-1 → phase-2 SSOT handoff).

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

#### update_record(slug, \*\*fields)

Merge `fields` into the record for `slug` (read-modify-write).

Creates the record if absent and stamps `updated_at`. Returns the
merged record.

```pycon
>>> import tempfile, os
>>> store = JsonStateStore(os.path.join(tempfile.mkdtemp(), "s.json"))
>>> _ = store.update_record("x", title="T")
>>> rec = store.update_record("x", canonical_url="c")
>>> rec["title"], rec["canonical_url"]
('T', 'c')
```

* **Return type:**
  [`dict`](https://docs.python.org/3/builtins/stdtypes.html#dict)[[`str`](https://docs.python.org/3/builtins/stdtypes.html#str), [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)]

### article.state.default_state_store(state_path)

Construct the default (JSON-file) state store at `state_path`.

A single seam to swap the backend implementation package-wide.

* **Return type:**
  [`JsonStateStore`](_autosummary/article.state.html.md#article.state.JsonStateStore)


# _autosummary/article.util.html.md

# article.util

Thin, dependency-light utilities shared across the package.

Nothing here knows about platforms or pipelines — these are general helpers:
logging, human-like async pacing (so automating your *own* account doesn’t trip
automated-traffic heuristics), atomic JSON IO for the state store, and the
canonical-URL guard that every secondary adapter calls so the SSOT link is
never silently dropped.

Side-effecting primitives (sleeping, the clock, the RNG) are injected as
keyword-only parameters so the helpers stay deterministic under test.

### Functions

| [`atomic_write_json`](_autosummary/article.util.html.md#article.util.atomic_write_json)(path, data, \*[, indent])      | Write `data` as JSON atomically (temp file + `os.replace`).             |
|---------------------------------------------------------------------------------------------------|-------------------------------------------------------------------------|
| [`coalesce`](_autosummary/article.util.html.md#article.util.coalesce)(\*values)                               | First non-`None` value, else `None` (SQL `COALESCE`).                   |
| [`get_logger`](_autosummary/article.util.html.md#article.util.get_logger)([name])                               | Return the package logger, attaching a single stderr handler once.      |
| [`human_delay`](_autosummary/article.util.html.md#article.util.human_delay)(min_seconds, max_seconds, \*[, ...]) | Sleep a randomized, human-like interval; return the delay used.         |
| [`post_by_hand_step`](_autosummary/article.util.html.md#article.util.post_by_hand_step)(platform_name, ...)            | What a person must do on a platform this package cannot post to yet.    |
| [`read_json`](_autosummary/article.util.html.md#article.util.read_json)(path, \*[, default])                   | Read and parse a JSON file, returning `default` if it doesn't exist.    |
| [`require_canonical_url`](_autosummary/article.util.html.md#article.util.require_canonical_url)(platform, canonical_url)   | Return `canonical_url` or raise — the SSOT link is never optional.      |
| [`run_sync`](_autosummary/article.util.html.md#article.util.run_sync)(coro)                                   | Run an async coroutine to completion from sync code (CLI entry points). |
| [`utcnow_iso`](_autosummary/article.util.html.md#article.util.utcnow_iso)(\*[, \_now])                          | Current UTC time as an ISO-8601 string (clock injectable for tests).    |

### Classes

| [`suppress_errors`](_autosummary/article.util.html.md#article.util.suppress_errors)()   | A tiny `contextlib.suppress(Exception)` without the import churn.   |
|----------------------------------------------------------------------|---------------------------------------------------------------------|

### article.util.atomic_write_json(path, data, `*`, indent=2)

Write `data` as JSON atomically (temp file + `os.replace`).

Creates parent directories as needed. The temp-then-replace dance means a
crashed write never leaves a half-written state file behind.

* **Return type:**
  [`None`](https://docs.python.org/3/builtins/constants.html#None)

### article.util.coalesce(\*values)

First non-`None` value, else `None` (SQL `COALESCE`).

```pycon
>>> coalesce(None, None, 3, 4)
3
>>> coalesce(None, None) is None
True
```

* **Return type:**
  [`Optional`](https://docs.python.org/3/library/typing.html#typing.Optional)[`T`]

### article.util.get_logger(name='article')

Return the package logger, attaching a single stderr handler once.

Idempotent: repeated calls don’t stack handlers.

```pycon
>>> log = get_logger()
>>> log.name
'article'
>>> get_logger() is log
True
```

* **Return type:**
  [`Logger`](https://docs.python.org/3/library/logging.html#logging.Logger)

### *async* article.util.human_delay(min_seconds, max_seconds, \*, \_sleep=<function sleep>, \_rand=<bound method Random.uniform of <random.Random object>>)

Sleep a randomized, human-like interval; return the delay used.

Used between scripted browser actions so automation of one’s own account
paces like a person. The sleeper and RNG are injectable for deterministic
tests:

```pycon
>>> import asyncio
>>> async def _no_sleep(_): pass
>>> asyncio.run(human_delay(0.5, 0.5, _sleep=_no_sleep))
0.5
```

* **Return type:**
  [`float`](https://docs.python.org/3/builtins/functions.html#float)

### article.util.post_by_hand_step(platform_name, new_post_url, canonical_url)

What a person must do on a platform this package cannot post to yet.

```pycon
>>> post_by_hand_step("Dev.to", "https://dev.to/new", "https://me.substack.com/p/t")
'nothing was sent, posting to Dev.to is not implemented yet: create the post by hand at https://dev.to/new and set its canonical URL to https://me.substack.com/p/t'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### article.util.read_json(path, `*`, default=None)

Read and parse a JSON file, returning `default` if it doesn’t exist.

* **Return type:**
  [`Any`](https://docs.python.org/3/library/typing.html#typing.Any)

### article.util.require_canonical_url(platform, canonical_url)

Return `canonical_url` or raise — the SSOT link is never optional.

Every *secondary* adapter calls this first so a missing canonical link
fails loudly instead of silently emitting a self-canonical post.

```pycon
>>> require_canonical_url("medium", "https://x.substack.com/p/y")
'https://x.substack.com/p/y'
>>> require_canonical_url("medium", None)
Traceback (most recent call last):
...
article.base.AdapterError: medium: canonical_url is required for syndication but was missing
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)

### article.util.run_sync(coro)

Run an async coroutine to completion from sync code (CLI entry points).

A thin, named wrapper over [`asyncio.run()`](https://docs.python.org/3/library/asyncio-runner.html#asyncio.run) so the dispatch-to-interface
seam is obvious and easy to swap (e.g. for an existing event loop later).

* **Return type:**
  `T`

### *class* article.util.suppress_errors

Bases: [`object`](https://docs.python.org/3/builtins/functions.html#object)

A tiny `contextlib.suppress(Exception)` without the import churn.

### article.util.utcnow_iso(\*, \_now=<function <lambda>>)

Current UTC time as an ISO-8601 string (clock injectable for tests).

```pycon
>>> from datetime import datetime, timezone
>>> utcnow_iso(_now=lambda: datetime(2026, 6, 21, tzinfo=timezone.utc))
'2026-06-21T00:00:00+00:00'
```

* **Return type:**
  [`str`](https://docs.python.org/3/builtins/stdtypes.html#str)


# about-this-build.html.md

# About this build

This documentation was built on **2026-12-29 21:01 UTC** from commit cbffae5 on branch main, for **article 0.1.11** (from pyproject.toml).

#### NOTE
Nothing suggests a mismatch: the tree was clean at the commit above, and the documented version is the one on PyPI.

## Source

|                     |                                          |
|---------------------|------------------------------------------|
| Commit              | cbffae5f133f64145371c4aaa365e5f94def6a90 |
| Branch              | main                                     |
| Tags at this commit | none                                     |
| Working tree        | clean                                    |
| Remote              | https://github.com/thorwhalen/article    |

## Continuous integration

|              |                                                                               |
|--------------|-------------------------------------------------------------------------------|
| Repository   | thorwhalen/article                                                            |
| Run          | 52612693868                                                                   |
| Ref          | refs/heads/main                                                               |
| Event commit | cbffae5f133f64145371c4aaa365e5f94def6a90 (in the history of the built commit) |

## Tools

|          |         |
|----------|---------|
| epythet  | 0.2.36  |
| Sphinx   | 9.1.1   |
| docutils | 0.22.4  |
| Python   | 3.12.16 |

## Configuration as resolved

|               |                             |
|---------------|-----------------------------|
| theme         | auto (Sphinx theme shibuya) |
| accent        | #933334                     |
| api_generator | autosummary                 |
| ignore        | tests/, scrap/, examples/   |
| agent_outputs | true                        |
| aggregates    | md                          |
| ai_artifacts  | true                        |

## Package on PyPI

Latest release: 0.1.11, the same as the documented version.

## Reproduce

```bash
git clone https://github.com/thorwhalen/article && cd article
git checkout cbffae5f133f64145371c4aaa365e5f94def6a90
pip install "epythet==0.2.36"
epythet quickstart . --ignore tests/ scrap/ examples/
```

The same data, for machines: build_info.json (schema version 1).


