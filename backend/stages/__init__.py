"""Run stages. Each stage is replaced by its real implementation ticket by ticket."""

from backend.ai.gemini import AiClient
from backend.pipeline import Stage, StageContext, StageFunction, StageResult
from backend.stages import stubs
from backend.stages.check_and_expand import check_and_expand_stage


def default_stages(ai_client: AiClient, stub_stage_seconds: float = 0) -> list[Stage]:
    """Return the eight stages of a run in execution order.

    Real stages make their AI calls through `ai_client`.
    `stub_stage_seconds` makes each placeholder stage wait that long, so a
    run can be watched by hand; it has no effect on real stages.
    """

    def stub(run: StageFunction) -> StageFunction:
        return _delayed(run, stub_stage_seconds)

    return [
        Stage(
            "check", "Check and expand the question", check_and_expand_stage(ai_client)
        ),
        Stage("broad_pass", "Search Reddit for discussion", stub(stubs.broad_pass)),
        Stage("extract", "Find restaurant names", stub(stubs.extract_names)),
        Stage("freeze", "Freeze the most discussed restaurants", stub(stubs.freeze)),
        Stage("collect", "Collect mentions per restaurant", stub(stubs.collect)),
        Stage("clean", "Clean the evidence", stub(stubs.clean)),
        Stage("score", "Score quality, taste and value", stub(stubs.score)),
        Stage("snapshot", "Save the results", stub(stubs.snapshot)),
    ]


def _delayed(run: StageFunction, seconds: float) -> StageFunction:
    if seconds <= 0:
        return run

    def run_after_delay(context: StageContext) -> StageResult:
        context.clock.sleep(seconds)
        return run(context)

    return run_after_delay
