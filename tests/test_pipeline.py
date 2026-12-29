"""End-to-end tests for the two-phase, canonical-URL SSOT pipeline.

These exercise every layer above the network: schema validation, the state
store, the registry, and the engine's phase-1 -> phase-2 handoff, including the
canonical-URL injection, the missing-canonical guard, and graceful per-platform
failure. The Substack adapter is the real one with its client faked
(``conftest.FakeSubstackApi``); the secondaries send nothing over the network,
so no credentials or I/O are needed.

Async adapters are driven with ``asyncio.run`` directly, so the suite needs no
``pytest-asyncio`` plugin.
"""

from __future__ import annotations

import asyncio
import functools
import json
import os

import pytest

try:
    import substack  # noqa: F401

    _HAS_SUBSTACK = True
except ImportError:
    _HAS_SUBSTACK = False

#: Phase-1 tests run the real Substack adapter, which needs the substack extra.
needs_substack = pytest.mark.skipif(
    not _HAS_SUBSTACK, reason="the primary adapter needs the substack extra"
)

from article import (
    Article,
    ArticleValidationError,
    CanonicalUrlMissing,
    JsonStateStore,
    PipelineEngine,
    Settings,
    available_adapters,
    get_adapter,
    load_article,
)
from article.base import DEV_TO, HASHNODE, MEDIUM, SUBSTACK, PublishState

from conftest import PUBLICATION_URL, FakeSubstackApi


def _settings(tmp_path) -> Settings:
    """Isolated settings: no .env read, a temp state file, a fixed publication URL."""
    return Settings(
        _env_file=None,
        substack_publication_url=PUBLICATION_URL,
        hashnode_publication_id="pub-test",
        state_path=str(tmp_path / "pipeline_state.json"),
    )


def _article() -> Article:
    return load_article(
        {
            "title": "Hello SSOT",
            "slug": "hello-ssot",
            "content_markdown": "# Hello\n\nBody.",
            "tags": ["python", "automation"],
            "platforms": {
                "substack": {},
                "medium": {},
                "dev_to": {},
                "hashnode": {},
            },
        }
    )


def _with_fake_substack(resolve=get_adapter):
    """The real Substack adapter, with python-substack's client faked."""

    def resolver(name):
        adapter = resolve(name)
        if name == SUBSTACK:
            return functools.partial(adapter, api=FakeSubstackApi())
        return adapter

    return resolver


def _engine(tmp_path, *, resolve_adapter=get_adapter) -> PipelineEngine:
    settings = _settings(tmp_path)
    store = JsonStateStore(settings.state_path)
    return PipelineEngine(
        settings=settings,
        store=store,
        resolve_adapter=_with_fake_substack(resolve_adapter),
        is_live=lambda url: True,  # no network: the draft counts as published
    )


# --------------------------------------------------------------------------- #
# Schema / loading                                                            #
# --------------------------------------------------------------------------- #


def test_load_article_valid():
    art = _article()
    assert art.slug == "hello-ssot"
    assert sorted(art.platforms.configured()) == [
        "dev_to",
        "hashnode",
        "medium",
        "substack",
    ]


@pytest.mark.parametrize("length", [10, 300, 5000, 100_000])
def test_load_article_reads_a_json_string_of_any_length(length):
    fields = {"title": "T", "slug": "t", "content_markdown": "word" * length}
    assert load_article(json.dumps(fields)).content_markdown == "word" * length


def test_load_article_raises_a_real_file_error(monkeypatch):
    def denied(self, **_):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr("article.config.Path.exists", denied)
    with pytest.raises(PermissionError):
        load_article("locked/article.json")


def test_load_article_friendly_error_names_fields():
    with pytest.raises(ArticleValidationError) as ei:
        load_article({"title": "x", "slug": "Bad Slug", "content_markdown": ""})
    msg = str(ei.value)
    assert "slug" in msg and "content_markdown" in msg  # both offenders named


def test_unknown_platform_key_rejected():
    with pytest.raises(ArticleValidationError):
        load_article(
            {
                "title": "x",
                "slug": "x",
                "content_markdown": "y",
                "platforms": {"twitter": {}},
            }
        )


# --------------------------------------------------------------------------- #
# State store                                                                 #
# --------------------------------------------------------------------------- #


def test_state_store_roundtrip_and_persistence(tmp_path):
    path = str(tmp_path / "s.json")
    store = JsonStateStore(path)
    store.set_canonical_url("a-slug", "https://x/p/a-slug")
    # A fresh instance over the same file sees it (file is the SSOT).
    assert JsonStateStore(path).get_canonical_url("a-slug") == "https://x/p/a-slug"
    assert os.path.exists(path)


# --------------------------------------------------------------------------- #
# Registry                                                                    #
# --------------------------------------------------------------------------- #


def test_registry_has_all_builtin_adapters():
    assert available_adapters() == (DEV_TO, HASHNODE, MEDIUM, SUBSTACK)
    assert callable(get_adapter(MEDIUM))


# --------------------------------------------------------------------------- #
# Phase 1 -> Phase 2 SSOT handoff                                             #
# --------------------------------------------------------------------------- #


@needs_substack
def test_phase1_records_canonical_url(tmp_path):
    engine = _engine(tmp_path)
    art = _article()
    summary = asyncio.run(engine.publish_primary(art))
    expected = f"{PUBLICATION_URL}/p/{art.slug}"
    assert summary.ok
    assert summary.canonical_url == expected
    # Persisted to the state store, keyed by slug.
    assert engine.store.get_canonical_url(art.slug) == expected


@needs_substack
def test_phase2_injects_canonical_into_every_secondary(tmp_path):
    engine = _engine(tmp_path)
    art = _article()
    asyncio.run(engine.publish_primary(art))
    summary = asyncio.run(engine.syndicate_secondary(art))

    canonical = f"{PUBLICATION_URL}/p/{art.slug}"
    assert summary.ok
    assert summary.by_platform[MEDIUM].state is PublishState.MANUAL
    assert {r.platform for r in summary.results} == {MEDIUM, DEV_TO, HASHNODE}
    # Every secondary result carries the canonical, and so does its payload.
    for r in summary.results:
        assert r.canonical_url == canonical
    payloads = summary.by_platform
    assert payloads[MEDIUM].detail["import_url"] == canonical  # Import a story
    assert payloads[DEV_TO].detail["payload"]["article"]["canonical_url"] == canonical
    assert (
        payloads[HASHNODE].detail["variables"]["input"]["originalArticleURL"]
        == canonical
    )


def test_phase2_before_phase1_raises(tmp_path):
    engine = _engine(tmp_path)
    with pytest.raises(CanonicalUrlMissing):
        asyncio.run(engine.syndicate_secondary(_article()))


@needs_substack
def test_devto_tags_are_comma_joined_string(tmp_path):
    """Encodes the verified Forem V1 drift: tags is a string, not a list."""
    engine = _engine(tmp_path)
    art = _article()
    asyncio.run(engine.publish_primary(art))
    summary = asyncio.run(engine.syndicate_secondary(art, platforms=[DEV_TO]))
    assert (
        summary.by_platform[DEV_TO].detail["payload"]["article"]["tags"]
        == "python,automation"
    )


# --------------------------------------------------------------------------- #
# Reliability: one platform failing never aborts the run                      #
# --------------------------------------------------------------------------- #


@needs_substack
def test_one_platform_failure_does_not_abort(tmp_path):
    async def _boom(article, *, canonical_url, config, secrets):
        raise RuntimeError("kaboom")

    def resolver(name):
        return _boom if name == MEDIUM else get_adapter(name)

    engine = _engine(tmp_path, resolve_adapter=resolver)
    art = _article()
    asyncio.run(engine.publish_primary(art))
    summary = asyncio.run(engine.syndicate_secondary(art))

    assert not summary.ok  # there was a failure ...
    assert [r.platform for r in summary.failures] == [MEDIUM]
    # ... but the other platforms still ran (they are stubs: a step to do by hand).
    assert {r.platform for r in summary.manual_steps} == {DEV_TO, HASHNODE}
    # Partial progress was persisted for the survivors.
    record = engine.store[art.slug]
    assert record["syndication"][DEV_TO]["state"] == "manual"
    assert record["syndication"][MEDIUM]["state"] == "failed"


@needs_substack
def test_unconfigured_secondary_is_not_attempted(tmp_path):
    engine = _engine(tmp_path)
    art = load_article(
        {
            "title": "Solo",
            "slug": "solo",
            "content_markdown": "x",
            "platforms": {"substack": {}, "medium": {}},  # no dev_to/hashnode
        }
    )
    asyncio.run(engine.publish_primary(art))
    summary = asyncio.run(engine.syndicate_secondary(art))
    assert {r.platform for r in summary.results} == {MEDIUM}


def test_phase2_refuses_while_the_substack_post_is_still_a_draft(tmp_path):
    from article.base import CanonicalUrlNotLive

    engine = _engine(tmp_path)
    engine.is_live = lambda url: False
    art = _article()
    asyncio.run(engine.publish_primary(art))
    with pytest.raises(CanonicalUrlNotLive, match="still a draft"):
        asyncio.run(engine.syndicate_secondary(art))
    summary = asyncio.run(engine.syndicate_secondary(art, allow_unpublished=True))
    assert summary.canonical_url
    engine.is_live = lambda url: True
    assert asyncio.run(engine.syndicate_secondary(art)).canonical_url


def test_url_is_live_is_false_for_an_unreachable_address():
    from article.engine import url_is_live

    assert url_is_live("http://127.0.0.1:9/never", timeout=0.2) is False
