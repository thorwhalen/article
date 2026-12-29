"""What a run says and records: nothing is called sent that was not, and a failed run loses nothing."""

from __future__ import annotations

import asyncio
import functools
import json

import pytest

pytest.importorskip("substack", reason="the primary adapter needs the substack extra")

import cw
from article import (
    JsonStateStore,
    PipelineEngine,
    Settings,
    get_adapter,
    load_article,
)
from article.__main__ import draft_substack
from article.base import (
    DEV_TO,
    HASHNODE,
    SUBSTACK,
    CanonicalUrlNotLive,
    PublishResult,
)

from conftest import PUBLICATION_URL, FakeSubstackApi

ARTICLE = {
    "title": "Hello",
    "slug": "hello",
    "content_markdown": "# Hello\n\nBody.",
    "platforms": {"substack": {}, "dev_to": {}, "hashnode": {}},
}


def _engine(tmp_path, primary):
    settings = Settings(
        _env_file=None,
        hashnode_publication_id="pub-test",
        state_path=str(tmp_path / "state.json"),
    )

    def resolver(name):
        return primary if name == SUBSTACK else get_adapter(name)

    return PipelineEngine(
        settings=settings,
        store=JsonStateStore(settings.state_path),
        resolve_adapter=resolver,
        is_live=lambda url: False,
    )


async def _draft(article, *, canonical_url, config, secrets):
    url = f"{PUBLICATION_URL}/p/{article.slug}"
    detail = {"draft_id": 7, "revision": {"revision": "a"}}
    return PublishResult.success(SUBSTACK, url=url, status="draft", detail=detail)


async def _refuse(article, *, canonical_url, config, secrets):
    raise RuntimeError("refused")


@pytest.mark.parametrize("platform", [DEV_TO, HASHNODE])
def test_a_platform_that_was_sent_nothing_is_not_reported_as_done(
    tmp_path, platform, caplog
):
    engine = _engine(tmp_path, _draft)
    article = load_article(ARTICLE)
    asyncio.run(engine.publish_primary(article))
    summary = asyncio.run(
        engine.syndicate_secondary(
            article, platforms=[platform], allow_unpublished=True
        )
    )
    assert summary.successes == () and summary.ok
    assert f"[todo] {platform}: nothing was sent" in summary.render()
    step = summary.by_platform[platform].detail["next_step"]
    assert f"{PUBLICATION_URL}/p/hello" in step
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    assert engine.store["hello"]["syndication"][platform]["state"] == "manual"


def test_a_failed_run_keeps_the_record_of_the_draft(tmp_path):
    engine = _engine(tmp_path, _draft)
    article = load_article(ARTICLE)
    asyncio.run(engine.publish_primary(article))
    good = engine.store["hello"]["primary"]
    engine.resolve_adapter = lambda name: _refuse
    assert not asyncio.run(engine.publish_primary(article)).ok
    record = engine.store["hello"]
    assert record["primary"] == good and good["detail"]["draft_id"] == 7
    assert "refused" in record["primary_failure"]["error"]
    # still known to be a draft, so phase 2 still checks its address
    with pytest.raises(CanonicalUrlNotLive):
        asyncio.run(engine.syndicate_secondary(article))
    no_substack = load_article({**ARTICLE, "platforms": {"dev_to": {}}})
    asyncio.run(engine.publish_primary(no_substack))
    assert engine.store["hello"]["primary"] == good
    engine.resolve_adapter = lambda name: _draft
    asyncio.run(engine.publish_primary(article))
    assert engine.store["hello"]["primary_failure"] is None


@pytest.mark.parametrize("primary", [{"state": "failed", "status": None}, None])
def test_an_address_not_known_to_be_published_is_checked(tmp_path, primary):
    engine = _engine(tmp_path, _draft)
    engine.store["hello"] = {
        "canonical_url": f"{PUBLICATION_URL}/p/hello",
        **({"primary": primary} if primary else {}),
    }
    with pytest.raises(CanonicalUrlNotLive, match="not known to be published"):
        asyncio.run(engine.syndicate_secondary(load_article(ARTICLE)))
    engine.is_live = lambda url: True
    assert asyncio.run(engine.syndicate_secondary(load_article(ARTICLE))).ok


def test_the_address_of_a_published_post_is_not_checked(tmp_path):
    engine = _engine(tmp_path, _draft)
    engine.store["hello"] = {
        "canonical_url": f"{PUBLICATION_URL}/p/hello",
        "primary": {"state": "success", "status": "published"},
    }
    assert asyncio.run(engine.syndicate_secondary(load_article(ARTICLE))).ok


def test_a_first_run_that_fails_is_recorded_and_replaced_by_the_next(tmp_path):
    engine = _engine(tmp_path, _refuse)
    article = load_article(ARTICLE)
    asyncio.run(engine.publish_primary(article))
    assert engine.store["hello"]["primary"]["state"] == "failed"

    async def refuse_again(article, **_):
        raise RuntimeError("another reason")

    engine.resolve_adapter = lambda name: refuse_again
    asyncio.run(engine.publish_primary(article))
    assert "another reason" in engine.store["hello"]["primary"]["error"]
    assert "primary_failure" not in engine.store["hello"]
    engine.resolve_adapter = lambda name: _draft
    asyncio.run(engine.publish_primary(article))
    assert engine.store["hello"]["primary"]["state"] == "success"


class _EditedDraftApi(FakeSubstackApi):
    """A draft edited in the Substack editor: updated only when told to overwrite."""

    def get_draft(self, draft_id):
        return {"id": draft_id}

    def update_draft_from_markdown(self, draft_id, markdown, *, allow_conflict, **kw):
        if not allow_conflict:
            raise type("DraftConflictError", (ValueError,), {})("remote draft changed")
        self.updates.append((draft_id, markdown))
        return {"draft": {"slug": "hello"}}


def test_overwriting_the_edits_works_after_a_refused_update(tmp_path, monkeypatch):
    api = _EditedDraftApi()
    adapter = functools.partial(get_adapter(SUBSTACK), api=api)
    init = PipelineEngine.__init__
    monkeypatch.setattr(
        PipelineEngine,
        "__init__",
        lambda self, **kw: init(self, **kw, resolve_adapter=lambda name: adapter),
    )
    essay, env = tmp_path / "hello.md", tmp_path / "test.env"
    essay.write_text("# Hello\n\nBody.\n", encoding="utf-8")
    env.write_text(
        f"SUBSTACK_PUBLICATION_URL={PUBLICATION_URL}\n", encoding="utf-8"
    )
    state = tmp_path / "state.json"
    run = functools.partial(
        draft_substack, str(essay), env_file=str(env), state_path=str(state)
    )
    run()
    with pytest.raises(cw.CommandError, match="--overwrite-edits"):
        run(update=True)
    run(update=True, overwrite_edits=True)
    assert [draft_id for draft_id, _ in api.updates[-1:]] == [1234]
    assert len(api.posted) == 1  # no second draft
    assert json.loads(state.read_text())["hello"]["primary"]["detail"]["draft_id"] == 1234
