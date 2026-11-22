"""Bitmask dynamic programming for minimum set cover."""

from .model import SetCoverInstance, SubsetName


class StateLimitExceeded(RuntimeError):
    """The search was stopped before proving an optimum."""


def dynamic_programming_cover(
    instance: SetCoverInstance,
    *,
    max_states: int | None = None,
) -> tuple[SubsetName, ...]:
    """Find an optimal cover using dynamic programming over covered elements."""
    if max_states is not None and (type(max_states) is not int or max_states < 1):
        raise ValueError("max_states must be a positive integer")
    if not instance.universe:
        return ()
    elements = tuple(instance.universe)
    full_mask = (1 << len(elements)) - 1
    candidates = tuple(
        (name, sum(1 << index for index, element in enumerate(elements) if element in subset))
        for name, subset in instance.subsets.items()
        if subset & instance.universe
    )
    dp: dict[int, tuple[SubsetName, ...]] = {0: ()}
    for name, subset_mask in candidates:
        for mask, selected in tuple(dp.items()):
            new_mask = mask | subset_mask
            proposed = selected + (name,)
            previous = dp.get(new_mask)
            if previous is None:
                if max_states is not None and len(dp) >= max_states:
                    raise StateLimitExceeded(f"DP reached the limit of {max_states} states")
                dp[new_mask] = proposed
            elif len(proposed) < len(previous):
                dp[new_mask] = proposed
    if full_mask not in dp:
        raise ValueError("the instance cannot be covered")
    return dp[full_mask]

