"""fetch_published: a saved Substack post becomes ordered items, offline."""

from pathlib import Path

import pytest

import article
from article.published import fetch_published, original_image_url, parse_published

HTML = (Path(__file__).parent / "data" / "substack_post.html").read_text()
URL = "https://example.substack.com/p/paper-boats"


@pytest.fixture
def post():
    return parse_published(HTML, url=URL)


def test_items_come_in_page_order_with_indexes(post):
    kinds = [i["kind"] for i in post.items]
    assert kinds == [
        "paragraph", "image", "heading", "paragraph", "quote",
        "list", "list", "divider", "code", "image", "paragraph", "footnote",
    ]
    assert [i["index"] for i in post.items] == list(range(len(kinds)))


def test_page_chrome_widgets_and_scripts_are_not_content(post):
    text = " ".join(i.get("text", "") for i in post.items)
    for junk in ("Subscribe", "Share this post", "not content"):
        assert junk not in text


def test_title_and_metadata(post):
    assert post.title == "Paper boats" and post.subtitle == "A short walk by the stream"
    assert post.author == "Ada Example" and post.published.startswith("2026-11-02")


def test_paragraph_text_markdown_links_and_footnote_refs(post):
    first = post.items[0]
    assert first["text"].startswith("We set out at dawn, with nothing but a notebook and a map.")
    assert "*nothing*" in first["markdown"] and "**notebook**" in first["markdown"]
    assert "[a map](https://example.org/map)" in first["markdown"]
    assert first["links"] == [{"text": "a map", "href": "https://example.org/map"}]
    assert first["footnote_refs"] == ["1"] and "[^1]" in first["markdown"]


def test_images_carry_original_alt_caption_size_and_position(post):
    boat, stream = post.images
    assert boat["src"] == "https://substack-post-media.s3.amazonaws.com/public/images/boat.png"
    assert boat["cdn_src"].startswith("https://substackcdn.com/image/fetch/")
    assert boat["alt"] == "A folded boat on water" and boat["caption"] == "The first boat, launched at 6:12."
    assert (boat["width"], boat["height"]) == (900, 600)
    assert boat["href"].startswith("https://substackcdn.com/")
    assert boat["follows"] == 0 and post.items[boat["follows"]]["kind"] == "paragraph"
    # no data-attrs: the original is decoded from the CDN wrapper
    assert stream["src"] == "https://substack-post-media.s3.amazonaws.com/public/images/stream.jpg"
    assert stream["alt"] == "" and stream["caption"] == "" and stream["follows"] == 8


def test_headings_lists_quote_code_divider(post):
    by_kind = {i["kind"]: i for i in post.items}
    assert (by_kind["heading"]["level"], by_kind["heading"]["text"]) == (2, "Part one")
    assert by_kind["quote"]["text"] == "Water finds its level."
    lists = post.of_kind("list")
    assert lists[0]["ordered"] is False and len(lists[0]["items"]) == 2
    assert [e["text"] for e in lists[1]["items"]] == ["first", "second"] and lists[1]["ordered"]
    assert by_kind["code"]["text"] == 'print("boat")'


def test_relative_links_resolve_against_the_post_url(post):
    link = post.of_kind("list")[0]["items"][0]["links"][0]
    assert link["href"] == "https://example.substack.com/relative"


def test_line_break_in_a_paragraph(post):
    assert post.items[3]["text"] == "Second paragraph.\nWith a line break."


def test_footnote_item(post):
    note = post.items[-1]
    assert note["kind"] == "footnote" and note["id"] == "1"
    assert note["text"] == "See the notes." and note["links"][0]["href"] == "https://example.org/notes"


def test_to_markdown_is_what_draft_substack_reads(post):
    from article.adapters.substack import preflight

    md = post.to_markdown()
    assert md.startswith("We set out at dawn")
    assert '![A folded boat on water](<https://substack-post-media.s3.amazonaws.com/public/images/boat.png> "The first boat, launched at 6:12.")' in md
    assert "## Part one" in md and "> Water finds its level." in md
    assert "1. first\n2. second" in md and "- one" in md and "---" in md
    assert "[^1]: See [the notes](https://example.org/notes)." in md
    checked, _ = preflight(md)  # draft-substack's own checks accept it
    assert "boat.png" in checked


def test_fetch_uses_the_seams_and_downloads_images(tmp_path):
    seen = []
    post = fetch_published(
        URL,
        assets_dir=tmp_path,
        get_html=lambda url: seen.append(url) or HTML,
        download=lambda url: seen.append(url) or b"IMG:" + url.encode(),
    )
    assert seen[0] == URL and len(seen) == 3
    first = Path(post.images[0]["local_file"])
    assert first.parent == tmp_path and first.name == "001-boat.png"
    assert first.read_bytes().startswith(b"IMG:https://substack-post-media")
    assert str(first) in post.to_markdown()


def test_plain_html_without_substack_markup():
    post = parse_published("<html><body><article><h1>T</h1><p>Hi</p></article></body></html>")
    assert post.title == "T" and [i["text"] for i in post.items] == ["T", "Hi"]


def test_empty_and_broken_html_do_not_raise():
    assert parse_published("").items == []
    assert parse_published("<p>unclosed <b>bold").items[0]["text"] == "unclosed bold"


def test_original_image_url_leaves_other_urls_alone():
    assert original_image_url("") == "" and original_image_url("a.png") == "a.png"


def test_the_package_exports_it():
    assert article.fetch_published is fetch_published


def _items(html):
    return parse_published(html, url="https://x.org/p").items


def test_emphasis_and_links_keep_the_spaces_around_them():
    (p,) = _items("<p>with<em> nothing </em>but <a href='/a'> a map </a>end</p>")
    assert p["markdown"] == "with *nothing* but [a map](https://x.org/a) end"


def test_implied_end_tags_do_not_glue_paragraphs_or_items():
    items = _items("<p>a<p>b<ul><li>x<li>y</ul>")
    assert [i["kind"] for i in items] == ["paragraph", "paragraph", "list"]
    assert [e["text"] for e in items[2]["items"]] == ["x", "y"]


def test_text_directly_in_a_div_and_multi_paragraph_quotes_survive():
    items = _items("<div>loose words <b>here</b><p>then a paragraph</p></div><blockquote><p>one.</p><p>two.</p></blockquote>")
    assert [i["text"] for i in items] == ["loose words here", "then a paragraph", "one.\ntwo."]


def test_tables_and_embeds_become_items():
    items = _items("<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table><iframe src='https://player.example/v/1'></iframe>")
    assert items[0] == {"kind": "table", "rows": [["a", "b"], ["1", "2"]], "index": 0}
    assert items[1]["kind"] == "embed" and items[1]["src"] == "https://player.example/v/1"
    md = parse_published("<table><tr><th>a</th></tr><tr><td>1</td></tr></table>").to_markdown()
    assert md.startswith("| a |\n| --- |\n| 1 |")


def test_every_image_is_kept_in_place_in_figures_paragraphs_and_lists():
    items = _items(
        "<p>before <img src='https://x.org/1.png'> after</p>"
        "<figure><img src='https://x.org/2.png'><img src='https://x.org/3.png'><figcaption>cap</figcaption></figure>"
        "<ul><li>item <img src='https://x.org/4.png'></li></ul>"
    )
    assert [(i["kind"], i.get("src", i.get("text"))) for i in items] == [
        ("paragraph", "before"), ("image", "https://x.org/1.png"), ("paragraph", "after"),
        ("image", "https://x.org/2.png"), ("image", "https://x.org/3.png"),
        ("list", None), ("image", "https://x.org/4.png"),
    ]


def test_hostile_data_attrs_fall_back_to_the_src():
    for attrs in ("[1]", '{"src": 5}', "null", "not json", '{"width": "wide"}'):
        (img,) = [i for i in _items(f"<img src='https://x.org/a.png' data-attrs='{attrs}'>")]
        assert img["src"] == "https://x.org/a.png"


def test_markdown_metacharacters_in_text_are_escaped_and_fences_grow():
    post = parse_published("<p>2026. A year</p><p># not a heading</p><p>a*b_c [x]</p><pre>```\ncode\n```</pre>")
    md = post.to_markdown()
    assert "2026\\. A year" in md and "\\# not a heading" in md and "a\\*b\\_c \\[x\\]" in md
    assert "````\n```\ncode\n```\n````" in md


def test_unsafe_link_schemes_keep_the_text_only():
    (p,) = _items("<p><a href='javascript:alert(1)'>click</a> <a href='https://x.org/a b(1)'>ok</a></p>")
    assert p["text"] == "click ok" and [l["href"] for l in p["links"]] == ["https://x.org/a b(1)"]
    assert "javascript" not in p["markdown"] and "<https://x.org/a b(1)>" in p["markdown"]


def test_footnote_ids_are_never_empty_or_a_length():
    post = parse_published("<p>t<a class='footnote-anchor' href='#fn'>*</a></p><div class='footnote'><a class='footnote-number'>*</a><div class='footnote-content'><p>n</p></div></div>")
    ids = {i["id"] for i in post.of_kind("footnote")} | set(post.items[0]["footnote_refs"])
    assert ids == {"note"}  # a bare "*" anchor: a stable label, the same on both ends


def test_a_paywall_marks_the_post_truncated():
    assert parse_published("<div class='body markup'><p>free</p></div><div class='paywall'></div>").truncated
    assert not parse_published("<p>x</p>").truncated


def test_nav_header_footer_are_not_content_on_plain_pages():
    post = parse_published("<body><nav>Menu</nav><article><p>Body</p></article><footer>Copyright</footer></body>")
    assert [i["text"] for i in post.items] == ["Body"]


def test_very_deep_html_does_not_blow_the_stack():
    deep = "<div>" * 3000 + "<p>deep</p>" + "</div>" * 3000
    assert parse_published(deep).items[0]["text"] == "deep"


def test_a_custom_reader_replaces_the_html_step():
    post = parse_published("<p>x</p>", reader=lambda root, url: [{"kind": "divider"}])
    assert post.items == [{"kind": "divider", "index": 0}]


def test_a_failed_download_is_recorded_not_raised(tmp_path):
    def download(url):
        raise OSError("boom")

    post = parse_published("<img src='https://x.org/a.png'>", assets_dir=tmp_path, download=download)
    assert "boom" in post.images[0]["error"] and "local_file" not in post.images[0]


def test_the_default_fetchers_refuse_non_public_targets():
    from article.published import _check_public_http

    for url in ("file:///etc/passwd", "http://127.0.0.1/x", "http://169.254.169.254/latest", "ftp://x.org/a"):
        with pytest.raises(ValueError):
            _check_public_http(url)


def _items(html):
    return parse_published(html, url="https://x.org/p").items


def test_emphasis_and_links_keep_the_spaces_around_them():
    (p,) = _items("<p>with<em> nothing </em>but <a href='/a'> a map </a>end</p>")
    assert p["markdown"] == "with *nothing* but [a map](https://x.org/a) end"


def test_implied_end_tags_do_not_glue_paragraphs_or_items():
    items = _items("<p>a<p>b<ul><li>x<li>y</ul>")
    assert [i["kind"] for i in items] == ["paragraph", "paragraph", "list"]
    assert [e["text"] for e in items[2]["items"]] == ["x", "y"]


def test_text_directly_in_a_div_and_multi_paragraph_quotes_survive():
    items = _items(
        "<div>loose words <b>here</b><p>then a paragraph</p></div><blockquote><p>one.</p><p>two.</p></blockquote>"
    )
    assert [i["text"] for i in items] == [
        "loose words here",
        "then a paragraph",
        "one.\ntwo.",
    ]


def test_tables_and_embeds_become_items():
    items = _items(
        "<table><tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table><iframe src='https://player.example/v/1'></iframe>"
    )
    assert items[0] == {"kind": "table", "rows": [["a", "b"], ["1", "2"]], "index": 0}
    assert (
        items[1]["kind"] == "embed" and items[1]["src"] == "https://player.example/v/1"
    )
    md = parse_published(
        "<table><tr><th>a</th></tr><tr><td>1</td></tr></table>"
    ).to_markdown()
    assert md.startswith("| a |\n| --- |\n| 1 |")


def test_every_image_is_kept_in_place_in_figures_paragraphs_and_lists():
    items = _items(
        "<p>before <img src='https://x.org/1.png'> after</p>"
        "<figure><img src='https://x.org/2.png'><img src='https://x.org/3.png'><figcaption>cap</figcaption></figure>"
        "<ul><li>item <img src='https://x.org/4.png'></li></ul>"
    )
    assert [(i["kind"], i.get("src", i.get("text"))) for i in items] == [
        ("paragraph", "before"),
        ("image", "https://x.org/1.png"),
        ("paragraph", "after"),
        ("image", "https://x.org/2.png"),
        ("image", "https://x.org/3.png"),
        ("list", None),
        ("image", "https://x.org/4.png"),
    ]


def test_hostile_data_attrs_fall_back_to_the_src():
    for attrs in ("[1]", '{"src": 5}', "null", "not json", '{"width": "wide"}'):
        (img,) = [
            i for i in _items(f"<img src='https://x.org/a.png' data-attrs='{attrs}'>")
        ]
        assert img["src"] == "https://x.org/a.png"


def test_markdown_metacharacters_in_text_are_escaped_and_fences_grow():
    post = parse_published(
        "<p>2026. A year</p><p># not a heading</p><p>a*b_c [x]</p><pre>```\ncode\n```</pre>"
    )
    md = post.to_markdown()
    assert (
        "2026\\. A year" in md
        and "\\# not a heading" in md
        and "a\\*b\\_c \\[x\\]" in md
    )
    assert "````\n```\ncode\n```\n````" in md


def test_unsafe_link_schemes_keep_the_text_only():
    (p,) = _items(
        "<p><a href='javascript:alert(1)'>click</a> <a href='https://x.org/a b(1)'>ok</a></p>"
    )
    assert p["text"] == "click ok" and [l["href"] for l in p["links"]] == [
        "https://x.org/a b(1)"
    ]
    assert (
        "javascript" not in p["markdown"] and "<https://x.org/a b(1)>" in p["markdown"]
    )


def test_footnote_ids_are_never_empty_or_a_length():
    post = parse_published(
        "<p>t<a class='footnote-anchor' href='#fn'>*</a></p><div class='footnote'><a class='footnote-number'>*</a><div class='footnote-content'><p>n</p></div></div>"
    )
    ids = {i["id"] for i in post.of_kind("footnote")} | set(
        post.items[0]["footnote_refs"]
    )
    assert ids == {"note"}  # a bare "*" anchor: a stable label, the same on both ends


def test_a_paywall_marks_the_post_truncated():
    assert parse_published(
        "<div class='body markup'><p>free</p></div><div class='paywall'></div>"
    ).truncated
    assert not parse_published("<p>x</p>").truncated


def test_nav_header_footer_are_not_content_on_plain_pages():
    post = parse_published(
        "<body><nav>Menu</nav><article><p>Body</p></article><footer>Copyright</footer></body>"
    )
    assert [i["text"] for i in post.items] == ["Body"]


def test_very_deep_html_does_not_blow_the_stack():
    deep = "<div>" * 3000 + "<p>deep</p>" + "</div>" * 3000
    assert parse_published(deep).items[0]["text"] == "deep"


def test_a_custom_reader_replaces_the_html_step():
    post = parse_published("<p>x</p>", reader=lambda root, url: [{"kind": "divider"}])
    assert post.items == [{"kind": "divider", "index": 0}]


def test_a_failed_download_is_recorded_not_raised(tmp_path):
    def download(url):
        raise OSError("boom")

    post = parse_published(
        "<img src='https://x.org/a.png'>", assets_dir=tmp_path, download=download
    )
    assert "boom" in post.images[0]["error"] and "local_file" not in post.images[0]


def test_the_default_fetchers_refuse_non_public_targets():
    from article.published import _check_public_http

    for url in (
        "file:///etc/passwd",
        "http://127.0.0.1/x",
        "http://169.254.169.254/latest",
        "ftp://x.org/a",
    ):
        with pytest.raises(ValueError):
            _check_public_http(url)


def _items(body, url="https://x.org/p/post"):
    return parse_published(
        f"<html><body><article>{body}</article></body></html>", url=url
    ).items


def test_title_prefers_the_post_title_then_metadata_over_any_h1():
    html = '<html><head><meta property="og:title" content="The post"></head><body><h1>The publication</h1></body></html>'
    assert parse_published(html).title == "The post"


def test_a_substack_tweet_or_linked_post_is_one_embed_not_its_chrome():
    attrs = '{"url": "https://x.com/a/status/1", "full_text": "Hello world"}'
    body = (  # as Substack serves it: the name on the link, the data on the div inside
        "<p>Before</p><a data-component-name='Twitter2ToDOM' href='https://x.com/a/status/1'>"
        f"<div class='tweet' data-attrs='{attrs}'>"
        "<img src='https://x.org/avatar.png' width='40'><p>Hello world</p><p>15 Replies · 25 Reposts</p></div></a>"
        "<div data-component-name='DigestPostEmbed'><a href='https://y.substack.com/p/z'><h4>Linked title</h4>Read full story</a></div>"
    )
    items = _items(body)
    assert [i["kind"] for i in items] == ["paragraph", "embed", "embed"]
    assert (
        items[1]["src"] == "https://x.com/a/status/1"
        and items[1]["text"] == "Hello world"
    )
    assert (
        items[2]["src"] == "https://y.substack.com/p/z"
        and items[2]["text"] == "Linked title"
    )


def test_each_image_gets_its_own_caption_and_link():
    gallery = (
        "<figure class='wp-block-gallery'><figure><img src='/a.jpg'><figcaption>cap A</figcaption></figure>"
        "<figure><img src='/b.jpg'><figcaption>cap B</figcaption></figure></figure>"
    )
    assert [i["caption"] for i in _items(gallery)] == ["cap A", "cap B"]
    listed = (
        "<ul><li>x</li><li><figure><a class='image-link' href='https://x.org/A-big.png'><img src='/A.png'></a>"
        "<figcaption>cap A</figcaption></figure><figure><img src='/B.png'><figcaption>cap B</figcaption></figure></li></ul>"
    )
    images = [i for i in _items(listed) if i["kind"] == "image"]
    assert [(i["caption"], i["href"]) for i in images] == [
        ("cap A", "https://x.org/A-big.png"),
        ("cap B", None),
    ]
    linked = "<p>See <a href='https://x.org/big.jpg'><img src='https://x.org/small.jpg'></a> here</p>"
    assert [i["href"] for i in _items(linked) if i["kind"] == "image"] == [
        "https://x.org/big.jpg"
    ]


def test_lazy_images_are_found_once_and_hidden_ones_are_not():
    once = "<figure><img src='/a.jpg' class='lazyload'><noscript><img src='/a.jpg'></noscript></figure>"
    assert len(_items(once)) == 1
    icon = "<ul><li>x<button><img src='/icon.svg'></button></li></ul>"
    assert [i["kind"] for i in _items(icon)] == ["list"]
    lazy = (
        "<figure><img data-src='/real.jpg' src='data:image/gif;base64,R0lGOD'></figure>"
    )
    assert _items(lazy)[0]["src"] == "https://x.org/real.jpg"
    only_set = "<figure><img srcset='/s.jpg 300w, /l.jpg 1200w'></figure>"
    assert _items(only_set)[0]["src"] == "https://x.org/l.jpg"


def test_a_nested_list_is_not_repeated():
    items = _items("<ul><li>A<ul><li>B</li><li>C</li></ul></li><li>D</li></ul>")
    assert [e["text"] for e in items[0]["items"]] == ["A\nB\nC", "D"]


def test_an_embed_with_text_renders_as_a_quote_and_its_link():
    attrs = '{"url": "https://x.com/a/status/1", "full_text": "Hi *there*"}'
    post = parse_published(
        f"<html><body><article><div data-component-name='Twitter2ToDOM' data-attrs='{attrs}'></div></article></body></html>"
    )
    assert (
        "> Hi \\*there\\*" in post.to_markdown()
        and "<https://x.com/a/status/1>" in post.to_markdown()
    )


def test_a_player_component_keeps_its_player_url_and_an_empty_one_is_dropped():
    yt = (
        "<div data-component-name='Youtube2ToDOM' data-attrs='{\"videoId\": \"X\"}'><div>"
        "<iframe src='https://www.youtube-nocookie.com/embed/X'></iframe></div></div>"
        "<div data-component-name='PollToDOM'></div><p>after</p>"
    )
    items = _items(yt)
    assert [(i["kind"], i.get("src")) for i in items] == [
        ("embed", "https://www.youtube-nocookie.com/embed/X"),
        ("paragraph", None),
    ]


def test_list_items_inside_wrappers_are_kept():
    items = _items("<ul><div><li>alpha</li><li>beta</li></div></ul><ul><span><li>s1</li></span><li>s2</li></ul>")
    assert [[e["text"] for e in i["items"]] for i in items] == [["alpha", "beta"], ["s1", "s2"]]


def test_srcset_urls_may_hold_commas():
    cdn = "https://substackcdn.com/image/fetch/w_{w},c_limit,f_auto/https%3A%2F%2Fb.s3.amazonaws.com%2Fa.png"
    body = f"<figure><img srcset='{cdn.format(w=424)} 424w, {cdn.format(w=848)} 848w'></figure>"
    assert _items(body)[0]["src"] == "https://b.s3.amazonaws.com/a.png"
    assert _items("<figure><img srcset='/a.png 1x,/b.png 2x'></figure>")[0]["src"] == "https://x.org/b.png"


def test_a_tweet_keeps_its_quoted_tweet_photos_and_paragraphs():
    attrs = (
        '{"url": "https://x.com/a/status/1", "full_text": "First R&amp;amp;D.\\n\\n# Second.",'
        ' "username": "a", "name": "Ann",'
        ' "quoted_tweet": {"full_text": "Quoted words", "username": "b"},'
        ' "photos": [{"img_url": "https://pbs.twimg.com/media/P.jpg", "alt_text": "a ] chart\\n\\nwith notes"}]}'
    )
    post = parse_published(
        "<html><body><article><a data-component-name='Twitter2ToDOM' href='https://x.com/a/status/1'>"
        f"<div data-attrs='{attrs}'><a href='https://x.com/a'>@a</a></div></a></article></body></html>"
    )
    embed = post.items[0]
    assert embed["text"] == "First R&D.\n\n# Second." and (embed["author"], embed["name"]) == ("a", "Ann")
    assert embed["quote"] == {"text": "Quoted words", "author": "b"}
    assert embed["photos"][0]["src"] == "https://pbs.twimg.com/media/P.jpg"
    md = post.to_markdown()
    assert "> **Ann** @a:\n> First R&D.\n>\n> \\# Second." in md
    assert "> > @b:\n> > Quoted words" in md
    assert "> ![a \\] chart with notes](<https://pbs.twimg.com/media/P.jpg>)" in md


def test_a_list_put_straight_into_a_list_keeps_its_items():
    items = _items("<ul><li>a</li><ul><li>a1</li><li>a2</li></ul><li>b</li></ul>")
    assert [e["text"] for e in items[0]["items"]] == ["a", "a1", "a2", "b"]


def test_a_linked_post_card_keeps_its_byline_and_cover():
    card = (
        "<div data-component-name='DigestPostEmbed'><a href='https://y.substack.com/p/z'>"
        "<img src='https://y.org/cover.jpg' alt='cover'><h4>Linked title</h4>"
        "<div>Noah Smith · Aug 28</div><div>Read full story</div></a></div>"
    )
    embed = _items(card)[0]
    assert embed["text"] == "Linked title\n\nNoah Smith · Aug 28"
    assert embed["photos"] == [{"src": "https://y.org/cover.jpg", "alt": "cover"}]


def test_components_without_text_do_not_break_the_page():
    body = (
        "<div data-component-name='PollToDOM' data-attrs='{\"id\": 123}'></div>"
        "<div data-component-name='Youtube2ToDOM' data-attrs='{\"videoId\": \"abc\"}'><div></div></div>"
        "<p>after</p>"
    )
    assert [i["kind"] for i in _items(body)] == ["paragraph"]


def test_alt_text_with_brackets_and_a_rule_line_stay_safe_markdown():
    cdn = "https://substackcdn.com/image/fetch/w_140,h_140,c_fill/https%3A%2F%2Fb.s3.amazonaws.com%2Fcover.jpg"
    attrs = (
        '{"url": "https://x.com/a/status/1", "full_text": "Thread below\\n---\\n1/ first",'
        ' "photos": [{"img_url": "https://pbs.twimg.com/media/P.jpg", "alt_text": "Chart [source: CDC]"}]}'
    )
    post = parse_published(
        f"<html><body><article><div data-component-name='Twitter2ToDOM' data-attrs='{attrs}'></div>"
        f"<div data-component-name='DigestPostEmbed'><a href='https://y.substack.com/p/z'><img src='{cdn}'><h4>T</h4></a></div>"
        "</article></body></html>"
    )
    md = post.to_markdown()
    assert "![Chart \\[source: CDC\\]](<https://pbs.twimg.com/media/P.jpg>)" in md
    assert "> \\---" in md  # not a heading underline
    assert post.items[1]["photos"][0]["src"] == "https://b.s3.amazonaws.com/cover.jpg"  # the original, not a thumbnail


def test_addresses_resolve_against_where_the_page_was_served_from_and_its_base():
    from article.published import _Page

    html = '<article><p><a href="next">n</a></p><img src="img/a.png"></article>'
    page = _Page(html, "https://example.org/blog/2026/post/")
    post = fetch_published("https://example.org/old", get_html=lambda u: page)
    assert post.url == "https://example.org/old"
    assert post.images[0]["src"] == "https://example.org/blog/2026/post/img/a.png"
    assert post.items[0]["links"][0]["href"] == "https://example.org/blog/2026/post/next"
    based = fetch_published(
        "https://example.org/old", get_html=lambda u: '<base href="/assets/">' + html
    )
    assert based.images[0]["src"] == "https://example.org/assets/img/a.png"
    hostile = fetch_published(
        "https://example.org/old", get_html=lambda u: '<base href="file:///etc/">' + html
    )
    assert hostile.images[0]["src"] == "https://example.org/img/a.png"


@pytest.mark.parametrize(
    "body, header",
    [
        (b'<meta charset=iso-8859-1><p>Caf\xe9 \x93x\x94</p>', None),
        (b'<meta http-equiv="Content-Type" content="text/html; charset=windows-1252"><p>Caf\xe9 \x93x\x94</p>', None),
        ("<p>Caf\xe9 “x”</p>".encode(), None),
        ("<meta charset=nonsense><p>Caf\xe9 “x”</p>".encode(), "bogus"),
        ('<!-- <meta charset="koi8-r"> --><p>Caf\xe9 “x”</p>'.encode(), None),
        (b"<meta charset=koi8-r><p>Caf\xe9 \x93x\x94</p>", "cp1252"),  # the header wins
        (b'\xef\xbb\xbf' + "<p>Caf\xe9 “x”</p>".encode(), "cp1252"),  # a BOM wins
    ],
)
def test_a_page_is_decoded_by_the_charset_it_declares(body, header):
    from article.published import _decode_page

    assert "Caf\xe9 “x”" in _decode_page(body, header)


def test_source_line_breaks_do_not_split_a_table_cell_or_a_caption():
    html = (
        "<article><table><tr><td>foo\n   bar</td></tr></table>"
        '<figure><img src="https://example.org/a.png"><figcaption>two\n  lines</figcaption></figure></article>'
    )
    table, image = parse_published(html, url="https://example.org/p").items
    assert table["rows"] == [["foo bar"]] and image["caption"] == "two lines"


def test_a_card_cover_or_tweet_photo_without_a_source_is_not_the_post_itself():
    html = (
        '<article><div data-component-name="DigestPostEmbed"><p>Card</p><img>'
        '<img src=""><img src="data:image/gif;base64,AA"></div>'
        "<div data-component-name=\"Twitter2ToDOM\" data-attrs='"
        '{"full_text": "t", "photos": [{"img_url": "   "}, {"img_url": "https://example.org/p.jpg"}]}\'></div></article>'
    )
    card, tweet = parse_published(html, url="https://example.org/p").items
    assert "photos" not in card
    assert [p["src"] for p in tweet["photos"]] == ["https://example.org/p.jpg"]


def test_a_page_cannot_choose_a_codec_the_web_does_not_use():
    from article.published import _decode_page

    for label in ("punycode", "idna", "unicode_escape", "utf-7", "rot13", "base64"):
        body = f"<meta charset={label}><p>Caf\xe9 \\x41 +AEE-</p>".encode()
        assert "Caf\xe9 \\x41 +AEE-" in _decode_page(body, None), label
        assert "Caf\xe9" in _decode_page(body, label), label


def test_only_a_meta_declaration_sets_the_charset():
    from article.published import _decode_page

    body = (
        '<meta name="description" content="How charset=koi8-r works">'
        '<script>"<!--"; "<meta charset=koi8-r>"</script><div data-charset="koi8-r"></div>'
        '<meta charset="utf-8"><p>Caf\xe9</p>'
    ).encode()
    assert "Caf\xe9" in _decode_page(body, None)


@pytest.mark.parametrize("href", ["http://[", "http:", "javascript:alert(1)"])
def test_a_useless_base_is_ignored(href):
    html = f'<base href="{href}"><article><img src="a.png"></article>'
    post = parse_published(html, url="https://example.org/d/p")
    assert post.images[0]["src"] == "https://example.org/d/a.png"


def test_the_fetch_follows_redirects_and_decodes_the_final_page(monkeypatch):
    import httpx

    from article import published

    def serve(request):
        if request.url.path == "/old":
            return httpx.Response(301, headers={"location": "/new/post/"})
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=koi8-r"},
            content="<article><p>\u043f\u0440\u0438\u0432\u0435\u0442</p><img src=a.png></article>".encode("koi8-r"),
        )

    client = httpx.Client(transport=httpx.MockTransport(serve))
    monkeypatch.setattr(httpx, "stream", client.stream)
    monkeypatch.setattr(published, "_check_public_http", lambda url: None)
    post = fetch_published("https://example.org/old")
    assert post.items[0]["text"] == "\u043f\u0440\u0438\u0432\u0435\u0442"
    assert post.images[0]["src"] == "https://example.org/new/post/a.png"


def test_a_line_break_in_a_cell_or_caption_is_a_space_and_hash_is_no_photo():
    html = (
        "<article><table><tr><td>foo<br>bar</td></tr></table>"
        '<div data-component-name="DigestPostEmbed"><p>Card</p><img src="#"><img src="?"></div></article>'
    )
    table, card = parse_published(html, url="https://example.org/p").items
    assert table["rows"] == [["foo bar"]] and "photos" not in card
