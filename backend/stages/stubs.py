"""Placeholder stages that produce fixture data.

They exist so the whole path (database, worker, API, UI) works end to end
before any real external service is wired in. Later tickets replace them one
at a time with the real stage implementations.
"""

from backend.pipeline import StageContext, StageResult

_STUB_RESTAURANTS = [
    # (name, area, cuisine, headline, quality, taste, value, confidence, mentions)
    ("Sample Diner A", "Indiranagar", "South Indian", 8.1, 8.3, 8.4, 7.2, "high", 38),
    ("Sample Bistro B", "Koramangala", "Cafe", 7.4, 7.6, 7.5, 6.6, "medium", 21),
    ("Sample Grill C", "Indiranagar", "North Indian", 6.8, 6.9, 7.1, 6.0, "low", 9),
    ("Sample Kitchen D", "HSR Layout", "Biryani", 6.2, 6.0, 6.6, 6.1, "medium", 17),
    ("Sample Cafe E", "Jayanagar", "Cafe", None, None, None, None, "insufficient", 3),
]


def check_and_expand(context: StageContext) -> StageResult:
    """Pretend to validate the question and produce two variations."""
    return StageResult(counts={"variations": 2})


def broad_pass(context: StageContext) -> StageResult:
    """Pretend to sweep Reddit for threads."""
    return StageResult(counts={"threads_found": 60, "comments_found": 1840})


def extract_names(context: StageContext) -> StageResult:
    """Pretend to extract restaurant names from the threads."""
    return StageResult(counts={"names_found": 42})


def freeze(context: StageContext) -> StageResult:
    """Pretend to freeze the most discussed restaurants."""
    return StageResult(counts={"restaurants_frozen": len(_STUB_RESTAURANTS)})


def collect(context: StageContext) -> StageResult:
    """Pretend to collect mentions for each frozen restaurant."""
    return StageResult(counts={"mentions_collected": 160, "restaurants_reused": 0})


def clean(context: StageContext) -> StageResult:
    """Pretend to clean the collected mentions."""
    return StageResult(counts={"mentions_kept": 88})


def score(context: StageContext) -> StageResult:
    """Pretend to score every kept mention."""
    return StageResult(counts={"mentions_scored": 88, "mentions_to_score": 88})


def snapshot(context: StageContext) -> StageResult:
    """Produce a fixture result snapshot in the final shape the UI expects."""
    restaurants = []
    for rank, row in enumerate(_STUB_RESTAURANTS, start=1):
        name, area, cuisine, headline, quality, taste, value, confidence, mentions = row
        restaurants.append(
            {
                "id": f"stub-{rank}",
                "rank": rank,
                "name": name,
                "area": area,
                "cuisine": cuisine,
                "headline": {"score": headline, "confidence": confidence},
                "aspects": {
                    "quality": {"score": quality, "confidence": confidence},
                    "taste": {"score": taste, "confidence": confidence},
                    "value": {"score": value, "confidence": confidence},
                },
                "mention_count": mentions,
                "instagram_coverage": "none",
            }
        )
    return StageResult(
        outcome="results",
        result_snapshot={"restaurants": restaurants, "is_stub": True},
    )
