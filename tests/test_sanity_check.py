"""Tests for the sanity check of a rule that cannot count, as an untracked rule in
Tilings cannot, and for what a specification's sanity check answers.

Such a rule's count cannot be checked, so the rule's own sanity check raises the
error that its count raised, and checks nothing more. A specification's sanity check
names the rule in a warning, with that error, and goes on with the other rules. It
checks every size up to the length asked, and answers False for a specification with
a nonempty class on no rule's left side. The rules here are built on the words of
example.py."""

from collections import Counter
from typing import Any, List, Type

import logzero
import pytest

import comb_spec_searcher.specification
from comb_spec_searcher import (
    AtomStrategy,
    CombinatorialSpecification,
    CombinatorialSpecificationSearcher,
    DisjointUnion,
    StrategyPack,
    VerificationStrategy,
)
from comb_spec_searcher.exception import SanityCheckFailure, SpecificationNotFound
from example import AvoidingWithPrefix, ExpansionStrategy, RemoveFrontOfPrefix, pack

WORDS = AvoidingWithPrefix("", ["aa"], ["a", "b"])
WORDS_STARTING_WITH_A = AvoidingWithPrefix("a", ["aa"], ["a", "b"])


class UntrackedUnion(DisjointUnion):
    """A disjoint union that cannot count."""

    def get_terms(self, parent_terms, subterms, n):
        raise NotImplementedError("the union is not tracked")


class UntrackedUnionGeneratingNothing(UntrackedUnion):
    """A disjoint union that cannot count, and generates no objects."""

    def get_sub_objects(self, subobjs, n):
        return iter(())


class UnionMiscountingAtThree(DisjointUnion):
    """A disjoint union that counts one too many at size 3, and right at other sizes."""

    def get_terms(self, parent_terms, subterms, n):
        terms = super().get_terms(parent_terms, subterms, n)
        if n == 3:
            return Counter(
                {parameters: count + 1 for parameters, count in terms.items()}
            )
        return terms


class UnionCountingToTwo(DisjointUnion):
    """A disjoint union that counts right to size 2, and cannot count from size 3 on."""

    def get_terms(self, parent_terms, subterms, n):
        if n >= 3:
            raise NotImplementedError("the union counts to size 2 alone")
        return super().get_terms(parent_terms, subterms, n)


class ExpansionIntoUnion(ExpansionStrategy):
    """The expansion of example.py, into a disjoint union of the class `union`."""

    union: Type[DisjointUnion] = DisjointUnion

    def constructor(self, comb_class, children=None):
        if children is None:
            children = self.decomposition_function(comb_class)
        return self.union(
            comb_class,
            children,
            extra_parameters=self.extra_parameters(comb_class, children),
        )


class UntrackedExpansion(ExpansionIntoUnion):
    """The expansion of example.py, into a union that cannot count."""

    union = UntrackedUnion


class UntrackedExpansionGeneratingNothing(ExpansionIntoUnion):
    """The expansion of example.py, into a union that cannot count and generates no
    objects."""

    union = UntrackedUnionGeneratingNothing


class ExpansionMiscountingAtThree(ExpansionIntoUnion):
    """The expansion of example.py, into a union that miscounts at size 3."""

    union = UnionMiscountingAtThree


class ExpansionCountingToTwo(ExpansionIntoUnion):
    """The expansion of example.py, into a union that cannot count from size 3 on."""

    union = UnionCountingToTwo


class UncountedVerification(VerificationStrategy):
    """Verifies the words that start with a, but finds no specification to count
    them by."""

    def verified(self, comb_class):
        return comb_class == WORDS_STARTING_WITH_A

    def formal_step(self):
        return "verify the words that start with a"

    def from_dict(self, d):
        raise NotImplementedError

    def get_terms(self, comb_class, n):
        raise SpecificationNotFound("no specification for the words that start with a")


def pack_with_expansion(expansion: ExpansionStrategy) -> StrategyPack:
    """The pack of example.py, with the given expansion in place of its own."""
    return StrategyPack(
        initial_strats=[RemoveFrontOfPrefix()],
        inferral_strats=[],
        expansion_strats=[[expansion]],
        ver_strats=[AtomStrategy()],
        name=f"The pack of example.py, with {type(expansion).__name__}",
    )


UNTRACKED_PACK = pack_with_expansion(UntrackedExpansion())
UNCOUNTED_VERIFICATION_PACK = pack.add_verification(UncountedVerification())


def search(strategy_pack: StrategyPack) -> CombinatorialSpecification:
    """The specification for the words that the strategy pack finds."""
    return CombinatorialSpecificationSearcher(WORDS, strategy_pack).auto_search()


def skipped_rules(logged_warnings: List[str]) -> List[str]:
    """The warnings of a specification's check about rules it could not check."""
    return [
        warning
        for warning in logged_warnings
        if warning.startswith("Can't sanity check the rule")
    ]


@pytest.fixture(name="logged_warnings")
def fixture_logged_warnings(monkeypatch: pytest.MonkeyPatch) -> List[str]:
    """The warnings logged during the test, with their arguments filled in."""
    logged_warnings: List[str] = []

    def log_warning(message: str, *args: Any, **kwargs: Any) -> None:
        logged_warnings.append(message % args)

    monkeypatch.setattr(comb_spec_searcher.specification.logger, "warning", log_warning)
    return logged_warnings


def test_a_rule_that_cannot_count_fails_its_sanity_check():
    """The rule's count is not checked, so its sanity check raises the count's error,
    where it returned True as if the count had been checked."""
    rule = UntrackedExpansion()(WORDS)
    with pytest.raises(NotImplementedError, match="not tracked"):
        rule.sanity_check(2)


def test_a_rule_that_cannot_count_has_its_objects_left_unchecked():
    """The check stops at the count, so a rule that cannot count and generates no
    objects raises its count's error, where its objects failed the check."""
    rule = UntrackedExpansionGeneratingNothing()(WORDS)
    with pytest.raises(NotImplementedError, match="not tracked"):
        rule.sanity_check(2)


def test_the_sanity_check_gives_a_rule_back_its_subterms():
    """While the check counts a rule, the rule counts its children by brute force.
    After the check, it counts them by the specification again, though its count
    raised."""
    specification = search(UNTRACKED_PACK)
    rule = specification.get_rule(WORDS)
    assert isinstance(rule.strategy, UntrackedExpansion)
    subterms = rule.subterms
    with pytest.raises(NotImplementedError):
        rule.sanity_check(2)
    assert rule.subterms is subterms


def test_the_specification_names_each_rule_it_cannot_check(logged_warnings):
    """A specification's check warns about each rule that cannot count, with the
    rule's reason, and checks the others."""
    specification = search(UNTRACKED_PACK)
    untracked_rules = [
        rule for rule in specification if isinstance(rule.strategy, UntrackedExpansion)
    ]
    assert specification.sanity_check(3)
    skipped = skipped_rules(logged_warnings)
    assert len(skipped) == len(untracked_rules) > 0
    assert all(
        warning.endswith("Reason: the union is not tracked") for warning in skipped
    )


def test_a_verification_rule_that_cannot_count_fails_its_sanity_check():
    """A verification rule whose count finds no specification raises that, too."""
    rule = UncountedVerification()(WORDS_STARTING_WITH_A)
    with pytest.raises(SpecificationNotFound):
        rule.sanity_check(2)


def test_the_specification_names_a_verification_rule_it_cannot_check(
    logged_warnings,
):
    """A specification's check skips a rule that raises SpecificationNotFound, as it
    skips one that raises NotImplementedError."""
    specification = search(UNCOUNTED_VERIFICATION_PACK)
    rule = specification.get_rule(WORDS_STARTING_WITH_A)
    assert isinstance(rule.strategy, UncountedVerification)
    assert specification.sanity_check(3)
    assert [
        warning.rsplit("Reason: ", 1)[1] for warning in skipped_rules(logged_warnings)
    ] == ["no specification for the words that start with a"]


def test_a_debug_search_goes_past_a_rule_it_cannot_check():
    """In debug mode, the searcher sanity checks each rule it finds, and logs a rule
    that it cannot check rather than stop."""
    log_level = logzero.logger.level
    try:
        searcher = CombinatorialSpecificationSearcher(
            WORDS, UNCOUNTED_VERIFICATION_PACK, debug=True
        )
        specification = searcher.auto_search()
    finally:
        logzero.loglevel(log_level, True)
    rule = specification.get_rule(WORDS_STARTING_WITH_A)
    assert isinstance(rule.strategy, UncountedVerification)


def test_a_specification_missing_a_rule_is_not_sane():
    """A nonempty class on no rule's left side makes a specification's check False,
    before any rule is checked."""
    specification = search(pack)
    nonempty_classes = [
        rule.comb_class
        for rule in specification.rules_dict.values()
        if rule.comb_class != specification.root and not rule.comb_class.is_empty()
    ]
    assert nonempty_classes
    del specification.rules_dict[nonempty_classes[0]]
    assert specification.sanity_check(3) is False


def test_the_last_size_asked_is_checked():
    """A rule that miscounts at size 3 alone passes a specification's check to length
    2, and fails one to length 3."""
    specification = search(pack_with_expansion(ExpansionMiscountingAtThree()))
    assert specification.sanity_check(2)
    with pytest.raises(SanityCheckFailure):
        specification.sanity_check(3)


def test_a_rule_that_cannot_count_from_size_3_is_checked_below_it(logged_warnings):
    """A specification's check checks the rule's sizes below 3 with no warning. From
    size 3 on it skips the rule, with one warning a rule however many sizes past 2 are
    asked."""
    specification = search(pack_with_expansion(ExpansionCountingToTwo()))
    unions_counting_to_two = [
        rule
        for rule in specification
        if isinstance(rule.strategy, ExpansionCountingToTwo)
    ]
    assert unions_counting_to_two
    assert specification.sanity_check(2)
    assert not logged_warnings
    assert specification.sanity_check(5)
    assert len(logged_warnings) == len(unions_counting_to_two)
    assert all(
        warning.endswith("Reason: the union counts to size 2 alone")
        for warning in logged_warnings
    )


def test_a_passing_check_gives_a_rule_back_its_subterms():
    """After a check that passes, too, the rule counts its children by the
    specification again."""
    specification = search(pack)
    rule = specification.get_rule(WORDS)
    subterms = rule.subterms
    assert rule.sanity_check(2)
    assert rule.subterms is subterms
