"""Versioned prompt files: `name.vN.md`, where a change means a new N."""

import re
from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "prompts"

_PROMPT_FILE = re.compile(r"^(?P<name>.+)\.v(?P<version>\d+)\.md$")


class PromptNotFoundError(Exception):
    """Raised when no version of a named prompt exists."""


@dataclass(frozen=True)
class Prompt:
    """One version of a prompt.

    `version` (for example "check_and_expand.v1") is stored with every AI
    output and is part of its cache key.
    """

    name: str
    version: str
    text: str


def latest_prompt_versions(prompts_dir: Path = PROMPTS_DIR) -> dict[str, str]:
    """Return each prompt's newest version, e.g. {"check_and_expand": "v2"}."""
    return {
        name: f"v{number}"
        for name, number in sorted(_latest_numbers(prompts_dir).items())
    }


def load_prompt(name: str, prompts_dir: Path = PROMPTS_DIR) -> Prompt:
    """Load the newest version of the prompt called `name`.

    Raises:
        PromptNotFoundError: if no `name.vN.md` file exists.
    """
    number = _latest_numbers(prompts_dir).get(name)
    if number is None:
        raise PromptNotFoundError(f"No prompt file named {name}.vN.md in {prompts_dir}")
    path = prompts_dir / f"{name}.v{number}.md"
    return Prompt(
        name=name, version=f"{name}.v{number}", text=path.read_text(encoding="utf-8")
    )


def _latest_numbers(prompts_dir: Path) -> dict[str, int]:
    latest: dict[str, int] = {}
    if prompts_dir.is_dir():
        for path in prompts_dir.glob("*.md"):
            match = _PROMPT_FILE.match(path.name)
            if match:
                name, number = match["name"], int(match["version"])
                latest[name] = max(number, latest.get(name, 0))
    return latest
