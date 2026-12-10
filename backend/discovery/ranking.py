"""Rank restaurants by how much they are discussed, and choose the frozen list."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from uuid import UUID

from backend.discovery.merge import MergedName
from backend.discovery.threads import ThreadItem


@dataclass(frozen=True)
class Candidate:
    """A restaurant discussed in this search's threads, with its stats.

    `thread_ids` are the threads naming it; `authors` counts distinct
    known authors; `upvotes` sums the upvotes (never below 0 each) of the
    posts and comments naming it.
    """

    name: str
    aliases: tuple[str, ...]
    area: str | None
    restaurant_id: UUID | None
    thread_ids: tuple[str, ...]
    authors: int
    upvotes: int

    @property
    def threads(self) -> int:
        """How many threads name it."""
        return len(self.thread_ids)


def to_candidate(merged: MergedName, items: Mapping[str, ThreadItem]) -> Candidate:
    """Count the threads, authors and upvotes behind one merged name."""
    named_in = [items[item_id] for item_id in merged.item_ids if item_id in items]
    return Candidate(
        name=merged.name,
        aliases=merged.aliases,
        area=merged.area,
        restaurant_id=merged.restaurant_id,
        thread_ids=tuple(sorted({item.thread_id for item in named_in})),
        authors=len({item.author for item in named_in if item.author is not None}),
        upvotes=sum(max(item.upvotes, 0) for item in named_in),
    )


def rank_candidates(candidates: Iterable[Candidate]) -> list[Candidate]:
    """Order by distinct threads, then distinct authors, then total upvotes.

    The name breaks remaining ties, so the order is stable.
    """
    return sorted(
        candidates,
        key=lambda c: (-c.threads, -c.authors, -c.upvotes, c.name.casefold()),
    )


def qualifies(candidate: Candidate, min_threads: int, min_authors: int) -> bool:
    """Return whether a candidate is discussed widely enough to be frozen."""
    return candidate.threads >= min_threads and candidate.authors >= min_authors
