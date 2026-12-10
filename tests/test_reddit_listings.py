"""Reddit response parsing and broad-pass thread selection, no I/O."""

import json

import pytest

from backend.reddit.client import (
    MISSING_CREDENTIALS_NOTE,
    PrawRedditClient,
    RedditResponseError,
    RedditUnavailableError,
)
from backend.reddit.listings import (
    ThreadSummary,
    parse_more_comments,
    parse_search_results,
    parse_thread,
)
from backend.settings import load_settings
from backend.stages.broad_pass import broad_pass_queries, select_threads
from tests.record_reddit_fixtures import pseudonym, scrub
from tests.reddit_fixtures import FIXTURES_DIR

DATABASE_URL = "postgresql://user:pass@localhost:5432/unused"


def _fixture(stem: str) -> object:
    return json.loads((FIXTURES_DIR / f"{stem}.json").read_text(encoding="utf-8"))


def _summary(thread_id: str, score: int = 10) -> ThreadSummary:
    return {
        "id": thread_id,
        "subreddit": "bangalore",
        "title": thread_id,
        "score": score,
        "num_comments": 0,
        "created_utc": 0.0,
        "permalink": f"/r/bangalore/comments/{thread_id}/",
    }


def test_a_thread_keeps_only_top_level_comments_and_load_more_ids() -> None:
    thread = parse_thread(_fixture("thread_1g7h8i"))

    assert thread["id"] == "1g7h8i"
    assert [c["id"] for c in thread["comments"]] == ["c3a", "c3c"]
    assert thread["more_comment_ids"] == []


def test_a_deleted_author_and_load_more_ids_are_kept() -> None:
    thread = parse_thread(_fixture("thread_1a2b3c"))

    assert thread["comments"][2]["author"] == "[deleted]"
    assert thread["more_comment_ids"] == ["c1d", "c1e"]


def test_load_more_drops_replies_to_comments() -> None:
    comments = parse_more_comments(_fixture("more_1a2b3c"), "1a2b3c")

    assert [c["id"] for c in comments] == ["c1d", "c1e"]


def test_search_results_keep_reddit_order() -> None:
    results = parse_search_results(_fixture("search_best_food_spots_in_indiranagar"))

    assert [r["id"] for r in results] == ["1a2b3c", "1g7h8i", "1d4e5f"]


@pytest.mark.parametrize(
    "body",
    [
        {"kind": "Listing"},
        {"kind": "Listing", "data": {"children": [{"kind": "t3", "data": {}}]}},
        "not json at all",
    ],
)
def test_a_search_listing_of_the_wrong_shape_is_rejected(body: object) -> None:
    with pytest.raises(RedditResponseError):
        parse_search_results(body)


def test_a_thread_body_of_the_wrong_shape_is_rejected() -> None:
    with pytest.raises(RedditResponseError, match="pair"):
        parse_thread({"kind": "Listing"})


def test_threads_found_by_more_queries_rank_first_and_duplicates_merge() -> None:
    results = {
        "q1": [_summary("a"), _summary("b"), _summary("c")],
        "q2": [_summary("c"), _summary("d")],
        "q3": [_summary("e", score=99), _summary("c")],
    }

    kept = select_threads(results, keep=3)

    # "c" was found by all three; "a" and "e" both rank first in one query,
    # so upvotes break the tie.
    assert [t.thread_id for t in kept] == ["c", "e", "a"]
    assert {hit.query: hit.query_rank for hit in kept[0].found_by} == {
        "q1": 3,
        "q2": 1,
        "q3": 2,
    }


def test_the_question_and_variations_are_searched_once_each() -> None:
    queries = broad_pass_queries("Biryani ", ["biryani", "best biryani", ""])

    assert queries == ["Biryani", "best biryani"]


def test_missing_credentials_give_a_note_saying_what_to_set(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("REDDIT_CLIENT_ID", "")
    monkeypatch.setenv("REDDIT_CLIENT_SECRET", "")
    client = PrawRedditClient(load_settings(database_url=DATABASE_URL).reddit)

    with pytest.raises(RedditUnavailableError) as raised:
        client.get("r/bangalore/about", {})

    assert raised.value.note == MISSING_CREDENTIALS_NOTE


def test_recorded_fixtures_hide_authors_and_cut_long_text() -> None:
    body = {
        "kind": "t1",
        "data": {
            "id": "c1",
            "parent_id": "t3_x",
            "author": "real_handle",
            "author_fullname": "t2_abc",
            "body": "y" * 900,
            "body_html": "<p>y</p>",
            "score": 3,
            "created_utc": 0.0,
            "permalink": "/r/x/c1/",
        },
    }

    scrubbed = scrub(body)
    text = json.dumps(scrubbed)

    assert "real_handle" not in text
    assert "t2_abc" not in text
    assert "body_html" not in text
    assert scrubbed["data"]["author"] == pseudonym("real_handle")
    assert len(scrubbed["data"]["body"]) == 500
