"""Tests for the objects of a size, which a specification counts, generates and
samples.

No object has a negative size, whatever sizes the specification has cached, and
generating a size with no objects leaves no trace in the rule's objects. The
specifications are of the words of example.py."""

import pytest

from comb_spec_searcher import (
    CombinatorialSpecification,
    CombinatorialSpecificationSearcher,
)
from comb_spec_searcher.exception import InvalidOperationError
from example import AvoidingWithPrefix, pack

WORDS_AVOIDING_AA = AvoidingWithPrefix("", ["aa"], ["a", "b"])


def search(words: AvoidingWithPrefix) -> CombinatorialSpecification:
    """The specification that the pack of example.py finds for the words."""
    return CombinatorialSpecificationSearcher(words, pack).auto_search()


def test_no_object_has_a_negative_size():
    """A negative size has no objects to count, generate or sample, before the
    specification caches a size and after, where the cache's last size answered."""
    specification = search(WORDS_AVOIDING_AA)
    assert specification.count_objects_of_size(-1) == 0
    assert not list(specification.generate_objects_of_size(-1))
    assert [specification.count_objects_of_size(n) for n in range(7)] == [
        1,
        2,
        3,
        5,
        8,
        13,
        21,
    ]
    for n in range(4):
        assert len(list(specification.generate_objects_of_size(n))) == [1, 2, 3, 5][n]
    assert specification.count_objects_of_size(-1) == 0
    assert specification.count_objects_of_size(-2) == 0
    assert not list(specification.generate_objects_of_size(-1))
    with pytest.raises(InvalidOperationError):
        specification.random_sample_object_of_size(-1)


def test_generating_a_size_with_no_objects_leaves_no_trace():
    """A rule that generates no objects of a size adds no values of the parameters to
    its objects of that size, so the specification's sanity check, which compares
    them with the class's own, still passes."""
    specification = search(WORDS_AVOIDING_AA)
    rule = next(
        rule
        for rule in specification
        if rule.children and not list(rule.comb_class.objects_of_size(0))
    )
    assert not list(rule.generate_objects_of_size(0))
    assert not rule.get_objects(0)
    assert specification.sanity_check(3)
