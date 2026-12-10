"""Seam 2: Instagram hashtags, captions to mentions, coverage, cleaning."""

from datetime import UTC, datetime
from uuid import uuid4

from backend.cleaning.clean import NOT_BENGALURU, OWNER, PROMO, MentionRecord
from backend.cleaning.entities import RestaurantNames, match_restaurants
from backend.collection.mentions import CollectedMention
from backend.instagram.hashtags import restaurant_hashtag
from backend.instagram.posts import caption_mention, caption_mentions, parse_posts
from backend.settings import CollectionSettings
from backend.stages.instagram_pass import coverage_levels
from tests.instagram_fixtures import pilot_items
from tests.test_cleaning import FROZEN, clean

COLLECTION = CollectionSettings(
    reuse_days=7,
    name_search_results=25,
    threads_per_restaurant=10,
    food_qualifier="food",
    max_mention_chars=10000,
    relevant_sentence_chars=400,
    parent_context_chars=300,
)
RAMESHWARAM = RestaurantNames(uuid4(), "Rameshwaram Cafe", ("The Rameshwaram Cafe",))
THIRD_WAVE = RestaurantNames(uuid4(), "Third Wave Coffee", ())
COLLECTED_AT = datetime(2026, 12, 11, tzinfo=UTC)


def post(caption: str, **fields: object) -> dict[str, object]:
    return {
        "shortCode": fields.pop("shortCode", "Cabc123"),
        "url": "https://www.instagram.com/p/Cabc123/",
        "caption": caption,
        "likesCount": 40,
        "timestamp": "2026-11-02T10:00:00.000Z",
        "ownerUsername": "a_food_lover",
        "locationName": None,
        "paidPartnership": False,
        "inputUrl": "https://www.instagram.com/explore/tags/rameshwaramcafe",
        **fields,
    }


def as_record(mention: CollectedMention) -> MentionRecord:
    return MentionRecord(
        id=mention.id,
        restaurant_id=mention.restaurant_id,
        platform=mention.platform,
        source_type=mention.source_type,
        source_id=mention.source_id,
        url=mention.url,
        raw_text=mention.raw_text,
        relevant_sentence=mention.relevant_sentence,
        parent_context=mention.parent_context,
        upvotes=mention.upvotes,
        posted_at=mention.posted_at,
        author_hash=mention.author_hash,
        collected_at=COLLECTED_AT,
        flags=mention.flags,
    )


def one_mention(item: dict[str, object]) -> CollectedMention:
    (parsed,) = parse_posts([item])
    return caption_mention(parsed, RAMESHWARAM, "salt", COLLECTION)


def test_hashtag_is_the_name_without_spaces_plus_the_city_for_one_word_names() -> None:
    assert restaurant_hashtag("Meghana Foods", "bangalore") == "meghanafoods"
    assert restaurant_hashtag("Toit", "bangalore") == "toitbangalore"
    assert restaurant_hashtag("Third Wave Coffee", "bangalore") == (
        "thirdwavecoffeebangalore"
    )
    assert restaurant_hashtag("Koshy's", "bangalore") == "koshysbangalore"


def test_out_of_city_instagram_post_is_excluded() -> None:
    mumbai = one_mention(
        post(
            "Rameshwaram Cafe dosa was crispy and the ghee was perfect",
            locationName="Rameshwaram Cafe, Mumbai",
        )
    )
    local = one_mention(
        post(
            "Queued twenty minutes at Rameshwaram Cafe for filter coffee, no regrets",
            shortCode="Cdef456",
            locationName="Bengaluru, India",
        )
    )

    result = clean(
        [as_record(mumbai), as_record(local)], to_clean=[*FROZEN, RAMESHWARAM]
    )

    reasons = {m.id: m.exclusion_reason for m in result.mentions}
    assert reasons[mumbai.id] == NOT_BENGALURU
    assert reasons[local.id] is None


def test_a_caption_becomes_a_mention_with_hashed_owner_and_post_fields() -> None:
    mention = one_mention(
        post(
            "Benne dosa at #rameshwaramcafe was worth the queue",
            likesCount=-1,
            locationName="The Rameshwaram Cafe",
            paidPartnership=True,
        )
    )

    assert mention.platform == "instagram"
    assert mention.source_type == "caption"
    assert mention.upvotes == 0  # a hidden like count is -1
    assert mention.posted_at == datetime(2026, 11, 2, 10, tzinfo=UTC)
    assert mention.author_hash is not None
    assert "a_food_lover" not in mention.author_hash
    assert mention.flags == {"location": "The Rameshwaram Cafe", "sponsored": True}
    assert mention.relevant_sentence in mention.raw_text


def test_the_restaurants_own_account_and_paid_partnerships_are_excluded() -> None:
    own = one_mention(
        post(
            "Our new outlet opens today, come try the benne dosa",
            ownerUsername="therameshwaramcafe",
        )
    )
    paid = one_mention(
        post(
            "Loved the ghee podi idli at Rameshwaram Cafe this morning",
            shortCode="Cpaid01",
            paidPartnership=True,
        )
    )

    result = clean([as_record(own), as_record(paid)], to_clean=[*FROZEN, RAMESHWARAM])

    reasons = {m.id: m.exclusion_reason for m in result.mentions}
    assert reasons[own.id] == OWNER
    assert reasons[paid.id] == PROMO


def test_a_name_written_as_a_hashtag_or_handle_names_the_restaurant() -> None:
    restaurants = [RAMESHWARAM, THIRD_WAVE]

    assert set(match_restaurants("Coffee at #thirdwavecoffee", restaurants)) == {
        THIRD_WAVE.restaurant_id
    }
    assert set(match_restaurants("Dinner @therameshwaramcafe", restaurants)) == {
        RAMESHWARAM.restaurant_id
    }
    # A short one-word name is not looked for inside longer words.
    toit = RestaurantNames(uuid4(), "Toit", ())
    assert match_restaurants("#toitbangalore weekend", [toit]) == {}


def test_recorded_posts_map_to_the_restaurant_whose_hashtag_found_them() -> None:
    hashtags = {
        RAMESHWARAM.restaurant_id: "rameshwaramcafe",
        THIRD_WAVE.restaurant_id: "thirdwavecoffeebangalore",
    }

    found = caption_mentions(
        parse_posts(pilot_items()),
        hashtags,
        {r.restaurant_id: r for r in (RAMESHWARAM, THIRD_WAVE)},
        "salt",
        COLLECTION,
    )

    assert len(found[RAMESHWARAM.restaurant_id]) == 15
    assert len(found[THIRD_WAVE.restaurant_id]) == 15
    for mentions in found.values():
        for mention in mentions:
            assert mention.relevant_sentence in mention.raw_text
            assert mention.upvotes >= 0


def test_coverage_is_full_after_a_finished_run_and_partial_after_an_early_stop() -> (
    None
):
    first, second = uuid4(), uuid4()

    assert coverage_levels([first, second], {first}, "SUCCEEDED") == {
        first: "full",
        second: "full",
    }
    assert coverage_levels([first, second], {first}, "TIMED-OUT") == {
        first: "partial",
        second: "none",
    }
    assert coverage_levels([first, second], set(), None) == {
        first: "none",
        second: "none",
    }
