"""Placeholder stages for the parts of the run not built yet.

They keep the whole path (database, worker, API, UI) working end to end
while later tickets replace them one at a time with the real stages.
"""

from backend.pipeline import StageContext, StageResult


def collect(context: StageContext) -> StageResult:
    """Pretend to collect mentions for each frozen restaurant."""
    return StageResult(counts={"mentions_collected": 0, "restaurants_reused": 0})


def clean(context: StageContext) -> StageResult:
    """Pretend to clean the collected mentions."""
    return StageResult(counts={"mentions_kept": 0})


def score(context: StageContext) -> StageResult:
    """Pretend to score every kept mention."""
    return StageResult(counts={"mentions_scored": 0, "mentions_to_score": 0})


def snapshot(context: StageContext) -> StageResult:
    """Finish with an unscored snapshot: the frozen list is all there is yet.

    The frozen list itself is served from `search_frozen`; scores arrive
    with the real scoring and snapshot stages.
    """
    return StageResult(
        outcome="results",
        result_snapshot={"restaurants": [], "unscored": True},
    )
