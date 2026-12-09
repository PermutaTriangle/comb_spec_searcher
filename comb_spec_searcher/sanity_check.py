"""Independent class counts used during a single specification sanity check."""

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Iterator, Optional

from .combinatorial_class import CombinatorialClass
from .typing import Terms


class EnumeratedTerms(dict[tuple[CombinatorialClass, int], Terms]):
    """Cache class enumeration independently of the rules being tested."""

    def __missing__(self, key: tuple[CombinatorialClass, int]) -> Terms:
        comb_class, n = key
        terms = comb_class.get_terms(n)
        self[key] = terms
        return terms


_active_terms: ContextVar[Optional[EnumeratedTerms]] = ContextVar(
    "sanity_check_enumerated_terms", default=None
)


@contextmanager
def share_enumerated_terms() -> Iterator[EnumeratedTerms]:
    """Keep the public rule.sanity_check(n) hook usable by custom rules."""
    terms = EnumeratedTerms()
    token = _active_terms.set(terms)
    try:
        yield terms
    finally:
        _active_terms.reset(token)


def rule_check_terms(comb_class: CombinatorialClass, n: int) -> Terms:
    terms = _active_terms.get()
    if terms is None:
        return comb_class.get_terms(n)
    # A constructor may modify a Counter passed to it. Protect the reference.
    return terms[comb_class, n].copy()
