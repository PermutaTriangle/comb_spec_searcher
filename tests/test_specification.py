import itertools
import json
from collections import Counter

import pytest
import sympy

from comb_spec_searcher import (
    AtomStrategy,
    CombinatorialSpecification,
    CombinatorialSpecificationSearcher,
)
from comb_spec_searcher.exception import (
    IncorrectGeneratingFunctionError,
    InvalidOperationError,
    SanityCheckFailure,
    SpecificationNotFound,
)
from comb_spec_searcher.rule_db import RuleDBForest, RuleDBForgetStrategy
from comb_spec_searcher.strategies.strategy import VerificationStrategy
from comb_spec_searcher.strategies.strategy_pack import StrategyPack
from comb_spec_searcher.utils import taylor_expand
from example import (
    AvoidingWithPrefix,
    ExpansionStrategy,
    RemoveFrontOfPrefix,
    Word,
    pack,
)


@pytest.fixture
def specification():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["ababa", "babb"], alphabet)
    searcher = CombinatorialSpecificationSearcher(start_class, pack)
    return searcher.auto_search()


@pytest.fixture
def finite_specification():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["aa", "bb", "ab", "ba"], alphabet)
    searcher = CombinatorialSpecificationSearcher(start_class, pack)
    return searcher.auto_search()


def test_specification_with_genf(specification):
    genf = specification.get_genf()
    assert taylor_expand(genf) == [1, 2, 4, 8, 15, 27, 48, 87, 157, 283, 511]


def test_specification_json(specification):
    new_spec = CombinatorialSpecification.from_dict(
        json.loads(json.dumps(specification.to_jsonable()))
    )
    assert isinstance(new_spec, CombinatorialSpecification)
    assert specification.root == new_spec.root
    assert specification.get_genf() == new_spec.get_genf()
    assert specification.count_objects_of_size(20) == new_spec.count_objects_of_size(20)
    assert list(specification.generate_objects_of_size(8)) == list(
        new_spec.generate_objects_of_size(8)
    )


@pytest.mark.repeat(50)
def test_count_object_of_length_single_value(specification):
    assert specification.count_objects_of_size(n=15) == 9798


@pytest.mark.repeat(50)
def test_count_object_of_length_all_values(specification):
    assert [specification.count_objects_of_size(n=i) for i in range(11)] == [
        1,
        2,
        4,
        8,
        15,
        27,
        48,
        87,
        157,
        283,
        511,
    ]


def test_generate_objects_of_length(specification):
    assert len(list(specification.generate_objects_of_size(0))) == 1
    assert len(list(specification.generate_objects_of_size(1))) == 2
    assert len(list(specification.generate_objects_of_size(2))) == 4
    assert len(list(specification.generate_objects_of_size(3))) == 8
    assert len(list(specification.generate_objects_of_size(4))) == 15
    assert Word("babb") not in specification.generate_objects_of_size(4)
    assert Word("aaaa") in specification.generate_objects_of_size(4)


def test_comb_classes(specification):
    assert len(specification.comb_classes()) >= len(specification.rules_dict)


def test_count_object_of_length_big_value(specification):
    for i in range(1001):
        specification.count_objects_of_size(i)


def test_random_sample(specification):
    """
    Just test that it works and don't hit the maximum recursion depth.
    """
    assert specification.random_sample_object_of_size(0) == ""
    assert len(specification.random_sample_object_of_size(100)) == 100


def test_random_sample_from_finite(finite_specification):
    """
    Testing that the finite spec behaves properly.
    """
    assert finite_specification.random_sample_object_of_size(0) == ""
    assert finite_specification.random_sample_object_of_size(1) in set(
        [Word("a"), Word("b")]
    )
    with pytest.raises(InvalidOperationError):
        finite_specification.random_sample_object_of_size(2)
    with pytest.raises(InvalidOperationError):
        finite_specification.random_sample_object_of_size(100)


def test_forget_ruledb():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["ababa", "babb"], alphabet)
    ruledb = RuleDBForgetStrategy()
    searcher = CombinatorialSpecificationSearcher(start_class, pack, ruledb=ruledb)
    spec = searcher.auto_search()
    expected_count = [1, 2, 4, 8, 15, 27, 48, 87, 157, 283]
    count = [spec.count_objects_of_size(n) for n in range(10)]
    assert count == expected_count


def test_forest_ruledb():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["ababa", "babb"], alphabet)
    ruledb = RuleDBForest()
    searcher = CombinatorialSpecificationSearcher(start_class, pack, ruledb=ruledb)
    spec = searcher.auto_search()
    expected_count = [1, 2, 4, 8, 15, 27, 48, 87, 157, 283]
    count = [spec.count_objects_of_size(n) for n in range(10)]
    assert count == expected_count


def test_sancheck(specification):
    assert specification.sanity_check(6)


def test_expand_size1_spec():
    """
    Test that the expansion of spec with only one verification rule works.
    """
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["ababa", "babb"], alphabet)

    class RootVerificationStrategy(VerificationStrategy):
        """
        Verify the specific root for this run so that we get a specification
        with only one rule.
        """

        def verified(self, comb_class):
            return comb_class == start_class

        def formal_step(self):
            return f"Verify {start_class}"

        def from_dict(self, d):
            raise NotImplementedError

        def pack(self, comb_class):
            if comb_class == start_class:
                return pack
            else:
                raise NotImplementedError

    verif_root_pack = StrategyPack(
        [], [], [], [RootVerificationStrategy()], "root_verif"
    )

    searcher = CombinatorialSpecificationSearcher(start_class, verif_root_pack)
    spec = searcher.auto_search()
    assert spec.number_of_rules() == 1
    new_spec = spec.expand_verified()
    assert new_spec.number_of_rules() > 1
    assert new_spec.count_objects_of_size(10) == 511


def test_cant_count_unexpanded():
    """
    Test that the expanded spec is not using the same rule object as the original spec.
    """
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["aa"], alphabet)

    class SomeVerification(VerificationStrategy):
        """
        Verify the specific root for this run so that we get a specification
        with only one rule.
        """

        comb_class = AvoidingWithPrefix("a", ["aa"], alphabet)

        def verified(self, comb_class):
            return comb_class == SomeVerification.comb_class

        def formal_step(self):
            return f"Verify {SomeVerification.comb_class}"

        def from_dict(self, d):
            raise NotImplementedError

        def get_terms(self, comb_class, n):
            raise NotImplementedError

        def pack(self, comb_class):
            if comb_class == SomeVerification.comb_class:
                return pack
            else:
                raise NotImplementedError

    extra_pack = pack.add_verification(SomeVerification())

    searcher = CombinatorialSpecificationSearcher(start_class, extra_pack)
    spec = searcher.auto_search()
    with pytest.raises(NotImplementedError):
        spec.count_objects_of_size(10)
    new_spec = spec.expand_verified()
    with pytest.raises(NotImplementedError):
        spec.count_objects_of_size(10)
    assert new_spec.count_objects_of_size(10) == 144
    for rule1, rule2 in itertools.product(spec, new_spec):
        assert not (rule1 is rule2)


def test_sanity_check_requires_root_coefficients(finite_specification, monkeypatch):
    spec = finite_specification
    root = spec.get_function(spec.root)
    monkeypatch.setattr(spec.root_rule, "get_equation", lambda *args: sympy.true)
    assert spec.sanity_check(2, check_equations=False)
    with pytest.raises(SanityCheckFailure, match="Could not check root coefficients"):
        spec.sanity_check(2)

    missing = sympy.Function("NOTIMPLEMENTED")(*root.args)
    monkeypatch.setattr(
        spec.root_rule, "get_equation", lambda *args: sympy.Eq(root, missing)
    )
    with pytest.raises(SanityCheckFailure, match="rule 0.*NOTIMPLEMENTED"):
        spec.sanity_check(2)


@pytest.mark.parametrize(
    "error",
    [
        SpecificationNotFound(),
        IncorrectGeneratingFunctionError("Could not compute the generating function"),
    ],
)
def test_equation_producer_failure(finite_specification, monkeypatch, error):
    spec = finite_specification
    rules = sorted(spec, key=lambda rule: spec.get_label(rule.comb_class))

    def unavailable(*args):
        raise error

    monkeypatch.setattr(rules[0], "get_equation", unavailable)
    assert spec.sanity_check(2, check_equations=False)
    with pytest.raises(type(error)):
        list(spec.get_equations())
    with pytest.raises(SanityCheckFailure) as failure:
        spec.sanity_check(2)
    strategy = type(rules[0].strategy).__name__
    reason = str(error) or type(error).__name__
    assert f"Rule 0 ({strategy}) produced no equation: {reason}" in str(failure.value)
    assert failure.value.__cause__ is error
    # A missing equation must not hide an error in a later rule.
    monkeypatch.setattr(rules[-1], "get_equation", lambda *args: False)
    with pytest.raises(SanityCheckFailure, match="simplifies to False"):
        spec.sanity_check(2)


def test_failing_rule_raises_even_if_the_caller_ignores_the_result(
    finite_specification, monkeypatch
):
    spec = finite_specification
    monkeypatch.setattr(spec.root_rule, "sanity_check", lambda n: False)
    with pytest.raises(SanityCheckFailure, match="Rule 0 failed at size 0"):
        spec.sanity_check(2)
    monkeypatch.setattr(spec, "_is_valid_spec", lambda: False)
    with pytest.raises(SanityCheckFailure, match="Invalid specification"):
        spec.sanity_check(2)


def test_delayed_equation_in_specification(finite_specification, monkeypatch):
    spec = finite_specification
    root = spec.get_function(spec.root)
    epsilon = next(eq.lhs for eq in spec.get_equations() if eq.rhs == 1)
    (x,) = root.args
    shifted = sympy.Eq(epsilon, 1 + x**8 * (root - (1 + 2 * x)))
    monkeypatch.setattr(spec.root_rule, "get_equation", lambda *args: shifted)
    with pytest.raises(SanityCheckFailure, match="size 0.*lookahead"):
        spec.sanity_check(5, max_lookahead=1)
    assert spec.sanity_check(5)

    pole = 1 / (epsilon - 1)
    monkeypatch.setattr(
        spec.root_rule,
        "get_equation",
        lambda *args: sympy.Eq(root + pole, 1 + 2 * x + pole),
    )
    with pytest.raises(SanityCheckFailure, match="denominator"):
        spec.sanity_check(5)


def test_shifted_quotient_reuses_class_counts(monkeypatch):
    """Strip a six-letter prefix to recover all unary words via division by x**6."""
    parent = AvoidingWithPrefix("aaaaaa", [], "a")
    reverse = RemoveFrontOfPrefix()(parent).to_reverse_rule(1)
    split = ExpansionStrategy()(parent)
    product = RemoveFrontOfPrefix()(split.children[1])
    divisor = reverse.children[1]
    rules = [
        reverse,
        split,
        product,
        AtomStrategy()(divisor),
        AtomStrategy()(product.children[0]),
    ]
    spec = CombinatorialSpecification(reverse.comb_class, rules, group_equiv=False)

    enumerations = Counter()
    brute_force = AvoidingWithPrefix.get_terms

    def counted(cls, n):
        enumerations[cls, n] += 1
        return brute_force(cls, n)

    monkeypatch.setattr(AvoidingWithPrefix, "get_terms", counted)

    assert spec.sanity_check(5)
    assert set(enumerations.values()) == {1}
    assert max(n for cls, n in enumerations if cls == spec.root) == 5
    assert (parent, 11) in enumerations
    assert (divisor, 6) in enumerations
    # A subsequent check uses fresh counts and tests the equation actually emitted.
    x = sympy.Symbol("x")
    eq = reverse.get_equation(spec.get_function)
    monkeypatch.setattr(
        reverse, "get_equation", lambda *_: sympy.Eq(eq.lhs, eq.rhs + x**5)
    )
    with pytest.raises(SanityCheckFailure, match="differs at size 5"):
        spec.sanity_check(5)
    assert enumerations[parent, 11] == 2
