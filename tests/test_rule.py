from typing import Type
from unittest.mock import Mock

import pytest
import sympy

from comb_spec_searcher import (
    AtomStrategy,
    CartesianProduct,
    CombinatorialClass,
    CombinatorialSpecificationSearcher,
    DisjointUnion,
    StrategyPack,
)
from comb_spec_searcher.exception import SpecificationNotFound
from comb_spec_searcher.strategies.rule import EquivalenceRule
from example import AvoidingWithPrefix, ExpansionStrategy, RemoveFrontOfPrefix


def test_reverse_equivalence():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "a", False)
    rule = ExpansionStrategy()(comb_class)
    eqv_rule = rule.to_equivalence_rule()
    assert len(rule.non_empty_children()) == 1
    equiv_then_reverse = rule.to_equivalence_rule().to_reverse_rule(0)
    assert equiv_then_reverse.is_equivalence()
    assert equiv_then_reverse.children == (comb_class,)
    assert equiv_then_reverse.comb_class == rule.non_empty_children()[0]
    assert isinstance(equiv_then_reverse, EquivalenceRule)
    reverse_then_equiv = rule.to_reverse_rule(0).to_equivalence_rule()
    assert reverse_then_equiv.is_equivalence()
    assert reverse_then_equiv.children == (comb_class,)
    assert reverse_then_equiv.comb_class == rule.non_empty_children()[0]
    assert isinstance(reverse_then_equiv, EquivalenceRule)
    assert (
        eqv_rule.formal_step == "Either just the prefix, or append a"
        " letter from the alphabet but only child and index 0 is non-empty"
    )
    assert reverse_then_equiv.formal_step == f"reverse of '{eqv_rule.formal_step}'"
    assert equiv_then_reverse.formal_step == f"reverse of '{eqv_rule.formal_step}'"


def test_complement_rule():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "abc", False)
    rule = ExpansionStrategy()(comb_class)
    all_comb_classes = (rule.comb_class,) + rule.children
    x = sympy.var("x")

    def get_function(w):
        i = all_comb_classes.index(w)
        return sympy.Function(f"F_{i}")(x)

    reverse0 = rule.to_reverse_rule(0)
    reverse1 = rule.to_reverse_rule(1)
    reverse2 = rule.to_reverse_rule(2)
    reverse3 = rule.to_reverse_rule(3)
    for i in range(4):
        rule.sanity_check(i)
        reverse0.sanity_check(i)
        reverse1.sanity_check(i)
        reverse2.sanity_check(i)
        reverse3.sanity_check(i)
    assert rule.get_equation(get_function) == sympy.sympify(
        "Eq(F_0(x), F_1(x) + F_2(x) + F_3(x) + F_4(x))"
    )
    assert reverse0.get_equation(get_function) == sympy.sympify(
        "Eq(F_1(x), F_0(x) - F_2(x) - F_3(x) - F_4(x))"
    )
    assert reverse1.get_equation(get_function) == sympy.sympify(
        "Eq(F_2(x), F_0(x) - F_1(x) - F_3(x) - F_4(x))"
    )
    assert reverse2.get_equation(get_function) == sympy.sympify(
        "Eq(F_3(x), F_0(x) - F_1(x) - F_2(x) - F_4(x))"
    )
    assert reverse3.get_equation(get_function) == sympy.sympify(
        "Eq(F_4(x), F_0(x) - F_1(x) - F_2(x) - F_3(x))"
    )


def test_quotient_rule():
    comb_class = AvoidingWithPrefix("aaa", ["aa"], "a", False)
    rule = RemoveFrontOfPrefix()(comb_class)

    all_comb_classes = (rule.comb_class,) + rule.children
    x = sympy.var("x")

    def get_function(w):
        i = all_comb_classes.index(w)
        return sympy.Function(f"F_{i}")(x)

    reverse0 = rule.to_reverse_rule(0)
    reverse1 = rule.to_reverse_rule(1)
    assert rule.get_equation(get_function) == sympy.sympify(
        "Eq(F_0(x), F_1(x) * F_2(x))"
    )
    assert reverse0.get_equation(get_function) == sympy.sympify(
        "Eq(F_1(x), F_0(x) / F_2(x))"
    )
    assert reverse1.get_equation(get_function) == sympy.sympify(
        "Eq(F_2(x), F_0(x) / F_1(x))"
    )


def comb_class_with_parameters(*parameters: str) -> Mock:
    """A combinatorial class with the given extra parameters, for a constructor."""
    comb_class = Mock(spec=CombinatorialClass, extra_parameters=parameters)
    comb_class.minimum_size_of_object.return_value = 0
    comb_class.get_minimum_value.return_value = 0
    comb_class.is_atom.return_value = False
    return comb_class


@pytest.mark.parametrize(
    "constructor, combine",
    [(CartesianProduct, sympy.Mul), (DisjointUnion, sympy.Add)],
    ids=["product", "union"],
)
def test_a_child_parameter_with_no_parent_is_summed_out(constructor, combine):
    """The counting sums out a parameter of a child that no parent parameter maps to,
    so the equation takes the child's function at 1 there, rather than at the child's
    own variable, which reads as the parent's of the same name."""
    parent = comb_class_with_parameters("k_0")
    children = (
        comb_class_with_parameters("k_0", "k_1"),
        comb_class_with_parameters("k_0", "k_1"),
    )
    x, k_0, k_1 = sympy.symbols("x k_0 k_1")
    parent_function = sympy.Function("P")(x, k_0)
    first_child, second_child = sympy.Function("C0"), sympy.Function("C1")
    rule_constructor = constructor(
        parent, children, extra_parameters=({"k_0": "k_0"}, {})
    )
    equation = rule_constructor.get_equation(
        parent_function, (first_child(x, k_0, k_1), second_child(x, k_0, k_1))
    )
    assert equation == sympy.Eq(
        parent_function, combine(first_child(x, k_0, 1), second_child(x, 1, 1))
    )


@pytest.mark.parametrize(
    "constructor, combine",
    [(CartesianProduct, sympy.Mul), (DisjointUnion, sympy.Add)],
    ids=["product", "union"],
)
def test_a_child_parameter_is_summed_out_before_the_others_are_renamed(
    constructor, combine
):
    """The first child's k_1 becomes the parent's k_0, and its own k_0, which no
    parent parameter maps to, is summed out first: the first child's function is taken
    at 1 and k_0, not at k_0 twice."""
    parent = comb_class_with_parameters("k_0")
    children = (
        comb_class_with_parameters("k_0", "k_1"),
        comb_class_with_parameters("k_0", "k_1"),
    )
    x, k_0, k_1 = sympy.symbols("x k_0 k_1")
    parent_function = sympy.Function("P")(x, k_0)
    first_child, second_child = sympy.Function("C0"), sympy.Function("C1")
    rule_constructor = constructor(
        parent, children, extra_parameters=({"k_0": "k_1"}, {})
    )
    equation = rule_constructor.get_equation(
        parent_function, (first_child(x, k_0, k_1), second_child(x, k_0, k_1))
    )
    assert equation == sympy.Eq(
        parent_function, combine(first_child(x, 1, k_0), second_child(x, 1, 1))
    )


@pytest.mark.parametrize(
    "constructor, combine",
    [(CartesianProduct, sympy.Mul), (DisjointUnion, sympy.Add)],
    ids=["product", "union"],
)
def test_swapped_parameters_are_renamed_at_once(constructor, combine):
    """A map that swaps a child's two parameters gives the parent's in the other
    order."""
    parent = comb_class_with_parameters("k_0", "k_1")
    children = (
        comb_class_with_parameters("k_0", "k_1"),
        comb_class_with_parameters("k_0", "k_1"),
    )
    x, k_0, k_1 = sympy.symbols("x k_0 k_1")
    parent_function = sympy.Function("P")(x, k_0, k_1)
    first_child, second_child = sympy.Function("C0"), sympy.Function("C1")
    rule_constructor = constructor(
        parent,
        children,
        extra_parameters=({"k_0": "k_1", "k_1": "k_0"}, {"k_0": "k_0", "k_1": "k_1"}),
    )
    equation = rule_constructor.get_equation(
        parent_function, (first_child(x, k_0, k_1), second_child(x, k_0, k_1))
    )
    assert equation == sympy.Eq(
        parent_function, combine(first_child(x, k_1, k_0), second_child(x, k_0, k_1))
    )


def test_a_union_child_parameter_that_two_parents_map_to_takes_their_product():
    """In a union, a child parameter that two parent parameters map to counts both, so
    the equation takes the child's function at their product."""
    parent = comb_class_with_parameters("k_0", "k_1")
    children = (comb_class_with_parameters("k_0"), comb_class_with_parameters("k_0"))
    x, k_0, k_1 = sympy.symbols("x k_0 k_1")
    parent_function = sympy.Function("P")(x, k_0, k_1)
    first_child, second_child = sympy.Function("C0"), sympy.Function("C1")
    union = DisjointUnion(
        parent,
        children,
        extra_parameters=({"k_0": "k_0", "k_1": "k_0"}, {"k_0": "k_0"}),
    )
    equation = union.get_equation(
        parent_function, (first_child(x, k_0), second_child(x, k_0))
    )
    assert equation == sympy.Eq(
        parent_function, first_child(x, k_0 * k_1) + second_child(x, k_0)
    )


WORDS = AvoidingWithPrefix("", ["aa"], ["a", "b"])


class UngeneratedUnion(DisjointUnion):
    """A disjoint union that cannot generate its objects."""

    def get_sub_objects(self, subobjs, n):
        raise NotImplementedError("the union does not generate")


class UnsampledUnion(DisjointUnion):
    """A disjoint union that finds no specification to sample by."""

    def random_sample_sub_objects(
        self, parent_count, subsamplers, subrecs, n, **parameters
    ):
        raise SpecificationNotFound("no specification to sample the union by")


class UnimplementedSamplingUnion(DisjointUnion):
    """A disjoint union that does not implement sampling."""

    def random_sample_sub_objects(
        self, parent_count, subsamplers, subrecs, n, **parameters
    ):
        raise NotImplementedError("the union does not sample")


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


class UngeneratedExpansion(ExpansionIntoUnion):
    """The expansion of example.py, into a union that cannot generate."""

    union = UngeneratedUnion


class UnsampledExpansion(ExpansionIntoUnion):
    """The expansion of example.py, into a union that cannot sample."""

    union = UnsampledUnion


class UnimplementedSamplingExpansion(ExpansionIntoUnion):
    """The expansion of example.py, into a union that does not implement sampling."""

    union = UnimplementedSamplingUnion


def rule_of_the_words(expansion: ExpansionIntoUnion):
    """The rule of the words in the specification that the pack of example.py finds,
    with the given expansion in place of its own."""
    strategy_pack = StrategyPack(
        initial_strats=[RemoveFrontOfPrefix()],
        inferral_strats=[],
        expansion_strats=[[expansion]],
        ver_strats=[AtomStrategy()],
        name=f"The pack of example.py, with {type(expansion).__name__}",
    )
    searcher = CombinatorialSpecificationSearcher(WORDS, strategy_pack)
    rule = searcher.auto_search().get_rule(WORDS)
    assert isinstance(rule.strategy, type(expansion))
    return rule


def subfunctions(rule):
    """The functions by which the rule generates, samples and counts its children."""
    return (rule.subobjects, rule.subsamplers, rule.subrecs, rule.subterms)


def test_the_objects_check_gives_a_rule_back_its_subobjects():
    """While the check generates a rule's objects, the rule generates its children's by
    brute force. After the check, it generates them by the specification again, though
    the rule could not generate and the check skipped it."""
    rule = rule_of_the_words(UngeneratedExpansion())
    subobjects = rule.subobjects
    assert rule.sanity_check(2)
    assert rule.subobjects is subobjects


def test_the_sampling_check_gives_a_rule_back_its_samplers():
    """While the check samples a rule, the rule samples and counts its children by
    brute force. After the check, it does so by the specification again, though its
    sampling raised."""
    rule = rule_of_the_words(UnsampledExpansion())
    samplers = (rule.subsamplers, rule.subrecs, rule.subterms)
    with pytest.raises(SpecificationNotFound, match="sample the union"):
        rule.sanity_check(2)
    assert all(
        after is before
        for after, before in zip(
            (rule.subsamplers, rule.subrecs, rule.subterms), samplers
        )
    )


def test_a_passing_check_gives_a_rule_back_its_subfunctions():
    """A check that passes gives the rule back all four of its subfunctions."""
    rule = rule_of_the_words(ExpansionIntoUnion())
    subfunctions_before = subfunctions(rule)
    assert rule.sanity_check(2)
    assert all(
        after is before
        for after, before in zip(subfunctions(rule), subfunctions_before)
    )


def test_the_sampling_check_skipping_a_rule_gives_it_back_its_samplers():
    """A rule that does not implement sampling passes its sampling check, and gets
    its subfunctions back."""
    rule = rule_of_the_words(UnimplementedSamplingExpansion())
    subfunctions_before = subfunctions(rule)
    assert rule.sanity_check(2)
    assert all(
        after is before
        for after, before in zip(subfunctions(rule), subfunctions_before)
    )
