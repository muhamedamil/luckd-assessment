"""Rank statistics for the evaluation report, in plain Python."""

import math
from collections.abc import Sequence


def average_ranks(values: Sequence[float]) -> list[float]:
    """Return each value's rank from 1, tied values sharing their mean rank."""
    order = sorted(range(len(values)), key=lambda index: values[index])
    ranks = [0.0] * len(values)
    start = 0
    while start < len(order):
        end = start
        while end + 1 < len(order) and values[order[end + 1]] == values[order[start]]:
            end += 1
        shared = (start + end) / 2 + 1
        for position in range(start, end + 1):
            ranks[order[position]] = shared
        start = end + 1
    return ranks


def spearman(first: Sequence[float], second: Sequence[float]) -> float | None:
    """Return Spearman's rank correlation of two paired lists.

    None when it is undefined: fewer than 3 pairs, or one list has every
    value equal.
    """
    if len(first) != len(second):
        raise ValueError("spearman needs two lists of the same length")
    if len(first) < 3:
        return None
    return _pearson(average_ranks(first), average_ranks(second))


def kendall_tau(first: Sequence[str], second: Sequence[str]) -> float | None:
    """Return Kendall's tau between two orderings of the same items.

    1 means the same order, -1 the reverse. None for fewer than 2 items.
    """
    if sorted(first) != sorted(second):
        raise ValueError("kendall_tau needs two orderings of the same items")
    count = len(first)
    if count < 2:
        return None
    position = {item: index for index, item in enumerate(second)}
    concordant = discordant = 0
    for i in range(count):
        for j in range(i + 1, count):
            if position[first[i]] < position[first[j]]:
                concordant += 1
            else:
                discordant += 1
    return (concordant - discordant) / (count * (count - 1) / 2)


def top_overlap(first: Sequence[str], second: Sequence[str], top_n: int) -> float:
    """Return the share of the first list's top `top_n` also in the second's."""
    size = min(top_n, len(first))
    if size == 0:
        return 1.0
    return len(set(first[:size]) & set(second[:size])) / size


def _pearson(first: Sequence[float], second: Sequence[float]) -> float | None:
    mean_first = sum(first) / len(first)
    mean_second = sum(second) / len(second)
    covariance = sum(
        (a - mean_first) * (b - mean_second) for a, b in zip(first, second, strict=True)
    )
    spread_first = math.sqrt(sum((a - mean_first) ** 2 for a in first))
    spread_second = math.sqrt(sum((b - mean_second) ** 2 for b in second))
    if spread_first == 0 or spread_second == 0:
        return None
    return covariance / (spread_first * spread_second)
