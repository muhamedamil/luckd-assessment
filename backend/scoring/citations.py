"""Citations in AI-written text: numbering mentions and cleaning the text.

Mentions are sent to the AI under short numbers counted across the
whole batch, so no two restaurants share one and a citation of another
restaurant's mention can be told apart from one of a mention that does
not exist.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

# Batch numbers a model sometimes writes into the text ("[mentions 5, 6]");
# the citations already carry them, and they mean nothing to a reader.
_WRITTEN_IDS = re.compile(
    r"\s*[\[(]\s*mentions?\s+[\d,\s]*(?:and\s+\d+)?\s*[\])]", re.I
)


@dataclass(frozen=True)
class CitedText:
    """A checked sentence or note and the mention ids it cites."""

    text: str
    mention_ids: tuple[str, ...]


def number_mentions(
    mention_ids_by_restaurant: Sequence[Sequence[str]],
) -> dict[tuple[int, str], str]:
    """Number every (restaurant number, mention id) from 1 across the batch.

    Restaurants are numbered from 1 in the order given.
    """
    numbers: dict[tuple[int, str], str] = {}
    for n, mention_ids in enumerate(mention_ids_by_restaurant, start=1):
        for mention_id in mention_ids:
            numbers[(n, mention_id)] = str(len(numbers) + 1)
    return numbers


def without_written_ids(text: str) -> str:
    """Remove the batch numbers a model wrote into the text itself."""
    return _WRITTEN_IDS.sub("", text).strip()
