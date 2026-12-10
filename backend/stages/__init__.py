"""Run stages. Each stage is replaced by its real implementation ticket by ticket."""

from backend.pipeline import Stage
from backend.stages import stubs


def default_stages() -> list[Stage]:
    """Return the eight stages of a run in execution order."""
    return [
        Stage("check", "Check and expand the question", stubs.check_and_expand),
        Stage("broad_pass", "Search Reddit for discussion", stubs.broad_pass),
        Stage("extract", "Find restaurant names", stubs.extract_names),
        Stage("freeze", "Freeze the most discussed restaurants", stubs.freeze),
        Stage("collect", "Collect mentions per restaurant", stubs.collect),
        Stage("clean", "Clean the evidence", stubs.clean),
        Stage("score", "Score quality, taste and value", stubs.score),
        Stage("snapshot", "Save the results", stubs.snapshot),
    ]
