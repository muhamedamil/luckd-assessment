"""Seam 2: S6 cleaning, from collected texts to mentions with reasons."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

from backend.cleaning.clean import (
    BOT,
    CAPPED,
    DELETED,
    DUPLICATE,
    NOT_BENGALURU,
    OWNER,
    PROMO,
    TOO_SHORT,
    UNCERTAIN_MATCH,
    CleaningResult,
    MentionRecord,
    UncertainMatch,
    clean_mentions,
)
from backend.cleaning.entities import RestaurantNames
from backend.cleaning.rules import author_flags
from backend.settings import CleaningSettings

SETTINGS = CleaningSettings(
    near_duplicate_similarity=90,
    min_words=4,
    mentions_per_restaurant=40,
    top_by_weight=30,
    sample_seed=42,
    resolution_batch_size=40,
    max_resolution_calls=3,
)
START = datetime(2026, 1, 1, tzinfo=UTC)

TOIT = RestaurantNames(uuid4(), "Toit", ("Toit",))
MEGHANA = RestaurantNames(uuid4(), "Meghana Foods", ("Meghana's",))
IDC = RestaurantNames(uuid4(), "IDC", ("IDC",))
SUBKO = RestaurantNames(uuid4(), "Subko", ())
AJJI = RestaurantNames(uuid4(), "Ajji House by Subko", ())
FROZEN = [TOIT, MEGHANA, IDC, SUBKO, AJJI]

_counter = iter(range(1, 10_000))


def mention(
    restaurant: RestaurantNames,
    text: str,
    *,
    author: str | None = "a1",
    upvotes: int = 5,
    platform: str = "reddit",
    source_id: str | None = None,
    flags: dict | None = None,
    minutes: int | None = None,
) -> MentionRecord:
    number = next(_counter)
    return MentionRecord(
        id=f"m{number}",
        restaurant_id=restaurant.restaurant_id,
        platform=platform,
        source_type="comment",
        source_id=source_id or f"t1_{number}",
        url=f"https://www.reddit.com/r/bangalore/comments/x/{number}/",
        raw_text=text,
        relevant_sentence=text,
        parent_context="Best food in Indiranagar?",
        upvotes=upvotes,
        posted_at=START + timedelta(minutes=number if minutes is None else minutes),
        author_hash=author,
        collected_at=START + timedelta(days=1),
        flags=flags or {},
    )


def clean(
    mentions: list[MentionRecord],
    to_clean: list[RestaurantNames] | None = None,
    confirm=lambda matches: set(),
    settings: CleaningSettings = SETTINGS,
) -> CleaningResult:
    return clean_mentions(mentions, to_clean or FROZEN, FROZEN, confirm, settings, 400)


def by_id(result: CleaningResult) -> dict[str, MentionRecord]:
    return {m.id: m for m in result.mentions}


def test_sarcastic_text_is_kept_for_scoring_with_its_emoji() -> None:
    sarcastic = mention(
        TOIT,
        "Oh great, another 2 hour wait at Toit for mediocre beer. "
        "Totally worth it 🙄 https://example.com/x",
    )
    result = by_id(clean([sarcastic]))[sarcastic.id]

    assert result.exclusion_reason is None
    assert "🙄" in (result.clean_text or "")
    assert "https://" not in (result.clean_text or "")
    assert result.raw_text == sarcastic.raw_text


def test_mixed_hindi_kannada_english_comment_is_tagged_without_translation() -> None:
    mixed = mention(
        MEGHANA,
        "Meghana's biryani tumba chennagide guys, but bahut spicy tha yaar",
    )
    native = mention(MEGHANA, "Meghana Foods ಬಿರಿಯಾನಿ ತುಂಬಾ ಚೆನ್ನಾಗಿದೆ, ಮತ್ತೆ ಹೋಗ್ತೀನಿ")
    hindi = mention(MEGHANA, "Meghana Foods की बिरयानी बहुत अच्छी है, ज़रूर जाइए")
    results = by_id(clean([mixed, native, hindi]))

    assert results[mixed.id].language == "en+hi+kn"
    assert results[mixed.id].script == "latin"
    assert results[mixed.id].clean_text == mixed.raw_text
    # A Latin-script restaurant name does not make a sentence English.
    assert results[native.id].language == "kn"
    assert results[native.id].script == "kannada+latin"
    assert results[hindi.id].language == "hi"
    assert results[hindi.id].script == "devanagari+latin"
    assert all(m.exclusion_reason is None for m in results.values())


def test_promo_posts_are_flagged_and_excluded() -> None:
    hashtag = mention(
        TOIT, "Loved the new menu at Toit tonight #ad #collab", author="p1"
    )
    phrase = mention(
        TOIT,
        "Head to Toit this weekend and use code BEER20 for a discount",
        author="p2",
    )
    sponsored = mention(
        TOIT,
        "Toit has the best craft beer in town, cheers",
        platform="instagram",
        author="p3",
        flags={"sponsored": True},
    )
    honest = mention(TOIT, "Toit has the best craft beer in town honestly", author="p4")
    results = by_id(clean([hashtag, phrase, sponsored, honest]))

    for promo in (hashtag, phrase, sponsored):
        assert results[promo.id].exclusion_reason == PROMO
        assert results[promo.id].flags["promo"] is True
    assert results[sponsored.id].flags["promo_signals"] == ["sponsored"]
    assert results[honest.id].exclusion_reason is None


def test_one_author_posting_the_same_praise_for_several_places_is_a_promo() -> None:
    template = "Absolutely the best place in Bangalore, must visit with family!!"
    toit = mention(TOIT, f"Toit: {template}", author="shill")
    meghana = mention(MEGHANA, f"Meghana Foods: {template}", author="shill")
    results = by_id(clean([toit, meghana]))

    assert results[toit.id].exclusion_reason == PROMO
    assert results[meghana.id].exclusion_reason == PROMO
    assert "repeated_across_restaurants" in results[toit.id].flags["promo_signals"]


def test_duplicate_reposts_collapse_to_the_first_posting() -> None:
    text = "Toit is still the best brewery in Indiranagar, the pizza is great too"
    original = mention(TOIT, text, author="a1", minutes=1)
    exact = mention(TOIT, text.upper(), author="a2", minutes=5)
    near = mention(TOIT, text + "!!", author="a3", minutes=9)
    different = mention(
        TOIT, "Toit was too crowded and the beer was flat, never again", author="a4"
    )
    results = by_id(clean([near, exact, original, different]))

    assert results[original.id].exclusion_reason is None
    assert results[exact.id].exclusion_reason == DUPLICATE
    assert results[near.id].exclusion_reason == DUPLICATE
    assert results[different.id].exclusion_reason is None


def test_a_short_comment_is_not_a_duplicate_of_a_long_one_containing_it() -> None:
    short = mention(TOIT, "Toit beer is great", author="a1", minutes=1)
    long = mention(
        TOIT,
        "Toit beer is great, but the food is overpriced and service slow on weekends",
        author="a2",
        minutes=2,
    )
    results = by_id(clean([short, long]))

    assert results[long.id].exclusion_reason is None


def test_deleted_content_bots_and_the_restaurants_own_account_are_dropped() -> None:
    removed_post = mention(TOIT, "Toit is overrated?\n\n[removed]")
    bot_by_flag = mention(
        TOIT,
        "Reminder about Toit in 2 days",
        flags=author_flags("RemindMeBot", "Toit", ("Toit",)),
    )
    automod = mention(
        TOIT,
        "Your post about Toit was removed. I am a bot, and this action was "
        "performed automatically.",
    )
    owner = mention(
        TOIT,
        "Come try our new IPA at Toit this Friday, great music too",
        flags=author_flags("toit_brewpub", "Toit", ("Toit",)),
    )
    speaks_for_it = mention(TOIT, "We at Toit are thrilled to launch a new menu")
    results = by_id(clean([removed_post, bot_by_flag, automod, owner, speaks_for_it]))

    assert results[removed_post.id].exclusion_reason == DELETED
    assert results[bot_by_flag.id].exclusion_reason == BOT
    assert results[automod.id].exclusion_reason == BOT
    assert results[owner.id].exclusion_reason == OWNER
    assert results[speaks_for_it.id].exclusion_reason == OWNER


def test_author_flags_need_a_bot_handle_or_the_restaurants_name() -> None:
    assert author_flags("RemindMeBot", "Toit", ()) == {"bot_author": True}
    assert author_flags("AutoModerator", "Toit", ()) == {"bot_author": True}
    assert author_flags("talbot", "Toit", ()) == {}
    assert author_flags("foodie_blr", "Toit", ()) == {}
    assert author_flags(None, "Toit", ()) == {}
    assert author_flags("MeghanaFoodsOfficial", "Meghana Foods", ()) == {
        "owner_author": True
    }


def test_out_of_city_instagram_post_is_excluded() -> None:
    mumbai = mention(
        TOIT,
        "Toit Mumbai finally opened and the beer is just as good",
        platform="instagram",
        flags={"location": "Toit, Lower Parel, Mumbai"},
    )
    local = mention(
        TOIT,
        "Toit on a Sunday afternoon is the best way to unwind",
        platform="instagram",
        flags={"location": "Toit, Indiranagar, Bengaluru"},
    )
    results = by_id(clean([mumbai, local]))

    assert results[mumbai.id].exclusion_reason == NOT_BENGALURU
    assert results[local.id].exclusion_reason is None


def test_a_reddit_sentence_about_another_city_is_an_uncertain_match() -> None:
    elsewhere = mention(TOIT, "The Toit in Pune is much better than the original")
    results = by_id(clean([elsewhere]))

    assert results[elsewhere.id].exclusion_reason == UNCERTAIN_MATCH


def test_a_text_about_several_restaurants_yields_one_mention_each() -> None:
    text = (
        "Toit has great beer but the food is meh. "
        "For biryani nothing beats Meghana's, the boneless one is fantastic."
    )
    collected = mention(TOIT, text, source_id="t1_multi")
    result = clean([collected])
    mentions = [m for m in result.mentions if m.source_id == "t1_multi"]

    assert {m.restaurant_id for m in mentions} == {
        TOIT.restaurant_id,
        MEGHANA.restaurant_id,
    }
    meghana = next(m for m in mentions if m.restaurant_id == MEGHANA.restaurant_id)
    assert meghana.exclusion_reason is None
    assert meghana.relevant_sentence.startswith("For biryani nothing beats Meghana's")
    assert meghana.relevant_sentence in meghana.raw_text
    assert meghana.id != collected.id
    assert meghana.author_hash == collected.author_hash
    # Cleaning the result again changes nothing.
    assert by_id(clean(result.mentions)) == by_id(result)


def test_a_name_inside_a_longer_frozen_name_counts_for_the_longer_one() -> None:
    text = "Ajji House by Subko does the best filter coffee and buns"
    subko = mention(SUBKO, text, source_id="t1_ajji")
    results = clean([subko], to_clean=[SUBKO])

    assert by_id(results)[subko.id].exclusion_reason == UNCERTAIN_MATCH
    # Ajji House is not being cleaned here, so no mention is added for it.
    assert len(results.mentions) == 1


def test_short_everyday_word_matches_go_to_the_ai_and_stay_out_unless_confirmed() -> (
    None
):
    slang = mention(IDC, "honestly idc where we go tonight, anything with beer works")
    real = mention(IDC, "idc is my go to for idli vada in the morning")
    capitals = mention(IDC, "IDC: if you are tired of the crowds just go there")
    asked: list[UncertainMatch] = []

    def confirm(matches: list[UncertainMatch]) -> set[str]:
        asked.extend(matches)
        return {real.id}

    results = by_id(clean([slang, real, capitals], confirm=confirm))

    assert {m.mention_id for m in asked} == {slang.id, real.id}
    assert all(m.restaurant_name == "IDC" for m in asked)
    assert results[slang.id].exclusion_reason == UNCERTAIN_MATCH
    assert results[real.id].exclusion_reason is None
    assert results[real.id].flags["ai_confirmed"] is True
    assert results[capitals.id].exclusion_reason is None


def test_texts_under_four_words_are_dropped() -> None:
    short = mention(TOIT, "Toit 👍👍 love it")
    enough = mention(TOIT, "Toit is lovely 👍 always")
    results = by_id(clean([short, enough]))

    assert results[short.id].exclusion_reason == TOO_SHORT
    assert results[enough.id].exclusion_reason is None


def test_cap_keeps_the_heaviest_plus_a_seeded_sample() -> None:
    many = [
        mention(
            TOIT,
            f"Toit visit number {i}: " + " ".join(f"word{i}x{j}" for j in range(8)),
            author=f"author{i}",
            upvotes=i,
        )
        for i in range(60)
    ]
    first = clean(many)
    again = clean(list(reversed(many)))

    kept = {m.id for m in first.mentions if m.exclusion_reason is None}
    capped = {m.id for m in first.mentions if m.exclusion_reason == CAPPED}
    assert len(kept) == 40
    assert len(capped) == 20
    heaviest = {m.id for m in sorted(many, key=lambda m: -m.upvotes)[:30]}
    assert heaviest <= kept
    assert kept == {m.id for m in again.mentions if m.exclusion_reason is None}


def test_counts_before_and_after_each_step_are_reported() -> None:
    mentions = [
        mention(TOIT, "Toit is overrated?\n\n[removed]"),
        mention(TOIT, "Toit has the best beer in the city", author="a1"),
        mention(TOIT, "Toit has the best beer in the city", author="a2"),
        mention(TOIT, "Toit 👍"),
    ]
    result = clean(mentions)
    steps = {step.step: (step.before, step.after) for step in result.steps}

    assert list(steps) == [
        "drop_unusable",
        "normalize",
        "deduplicate",
        "tag_language",
        "flag_promos",
        "resolve_restaurants",
        "exclude_outside_bengaluru",
        "drop_short",
        "cap",
    ]
    assert steps["drop_unusable"] == (4, 3)
    assert steps["deduplicate"] == (3, 2)
    assert steps["drop_short"] == (2, 1)
    assert result.kept == 1


def test_every_mention_keeps_its_text_and_an_exclusion_keeps_its_reason() -> None:
    mentions = [
        mention(TOIT, "Toit is overrated?\n\n[removed]"),
        mention(TOIT, "Toit has the best beer in the city"),
    ]
    result = clean(mentions)

    assert {m.id for m in mentions} <= {m.id for m in result.mentions}
    for cleaned in result.mentions:
        original = next((m for m in mentions if m.id == cleaned.id), None)
        if original is not None:
            assert cleaned.raw_text == original.raw_text
        assert cleaned.relevant_sentence in cleaned.raw_text
