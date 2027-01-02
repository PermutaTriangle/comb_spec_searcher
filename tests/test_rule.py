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
from comb_spec_searcher.exception import ObjectMappingError, SpecificationNotFound
from comb_spec_searcher.strategies import (
    CartesianProductStrategy,
    DisjointUnionStrategy,
)
from comb_spec_searcher.strategies.rule import EquivalenceRule
from example import AvoidingWithPrefix, ExpansionStrategy, RemoveFrontOfPrefix, Word

WORDS = AvoidingWithPrefix("", ["aa"], ["a", "b"])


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


class UpperCaseExpansionStrategy(ExpansionStrategy):
    """
    The expansion of a class of words, with every child's words in upper case,
    so that the rule's maps change the words they map.
    """

    @staticmethod
    def upper(avoiding_with_prefix):
        return AvoidingWithPrefix(
            avoiding_with_prefix.prefix.upper(),
            [pattern.upper() for pattern in avoiding_with_prefix.patterns],
            [letter.upper() for letter in avoiding_with_prefix.alphabet],
            avoiding_with_prefix.just_prefix,
        )

    def decomposition_function(self, avoiding_with_prefix):
        children = super().decomposition_function(avoiding_with_prefix)
        if children is None:
            return None
        return tuple(self.upper(child) for child in children)

    def forward_map(self, avoiding_with_prefix, word, children=None):
        lower_case_children = ExpansionStrategy.decomposition_function(
            self, avoiding_with_prefix
        )
        image = super().forward_map(avoiding_with_prefix, word, lower_case_children)
        return tuple(None if part is None else Word(part.upper()) for part in image)

    def backward_map(self, avoiding_with_prefix, words, children=None):
        if children is None:
            children = self.decomposition_function(avoiding_with_prefix)
        idx = DisjointUnionStrategy.backward_map_index(words)
        assert words[idx] in children[idx].objects_of_size(len(words[idx]))
        yield Word(words[idx].lower())


def test_complement_rule_object_maps():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "abc", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    assert [child.is_empty() for child in rule.children] == [False, True, False, False]
    for size in range(6):
        assert rule.sanity_check(size)
    parent_words_seen = []
    for idx, child in enumerate(rule.children):
        reverse = rule.to_reverse_rule(idx)
        others = tuple(None for _ in range(len(reverse.children) - 1))
        for size in range(7):
            child_words = set(child.objects_of_size(size))
            for word in child_words:
                assert word.isupper()
                image = reverse.forward_map(word)
                assert image == (Word(word.lower()),) + others
                assert list(reverse.backward_map(image)) == [word]
            for word in comb_class.objects_of_size(size):
                in_child = Word(word.upper()) in child_words
                preimages = list(reverse.backward_map((word,) + others))
                assert preimages == ([Word(word.upper())] if in_child else [])
                if preimages:
                    parent_words_seen.append(word)
    assert sorted(parent_words_seen) == sorted(
        word for size in range(7) for word in comb_class.objects_of_size(size)
    )


def test_reverse_equivalence_object_maps():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "a", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    assert len(rule.non_empty_children()) == 1
    reverse = rule.to_reverse_rule(0)
    assert reverse.forward_map(Word("AAA")) == (Word("aaa"), None)
    assert list(reverse.backward_map((Word("aaa"), None))) == [Word("AAA")]


def test_quotient_rule_has_no_object_maps():
    comb_class = AvoidingWithPrefix("ab", ["aa"], "ab", False)
    rule = RemoveFrontOfPrefix()(comb_class)
    reverse = rule.to_reverse_rule(1)
    with pytest.raises(NotImplementedError):
        reverse.forward_map(Word("ba"))
    with pytest.raises(NotImplementedError):
        next(reverse.backward_map((Word("abba"), None)))


class TwoPreimagesUpperCaseExpansionStrategy(UpperCaseExpansionStrategy):
    """
    As UpperCaseExpansionStrategy, but every word of a child maps back to two
    words of the parent, as for a rule that is not bijective.
    """

    def backward_map(self, avoiding_with_prefix, words, children=None):
        word = next(super().backward_map(avoiding_with_prefix, words, children))
        yield word
        yield Word(word + "!")


def test_reverse_rule_of_a_map_that_is_not_bijective():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "a", False)
    rule = TwoPreimagesUpperCaseExpansionStrategy()(comb_class)
    reverse = rule.to_reverse_rule(0)
    with pytest.raises(NotImplementedError):
        reverse.forward_map(Word("AAA"))
    assert list(reverse.backward_map((Word("aaa"), None))) == [Word("AAA")]


def test_reverse_rule_maps_the_empty_word():
    comb_class = AvoidingWithPrefix("", ["aa"], "ab", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    reverse = rule.to_reverse_rule(0)
    empty_word = Word("")
    assert reverse.forward_map(empty_word) == (empty_word, None, None)
    assert list(reverse.backward_map((empty_word, None, None))) == [empty_word]


def test_reverse_rule_indexed_backward_map():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "abc", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    reverse = rule.to_reverse_rule(2)
    others = (None, None, None)
    assert reverse.indexed_backward_map((Word("aaab"),) + others, 0) == Word("AAAB")
    with pytest.raises(ObjectMappingError):
        reverse.indexed_backward_map((Word("aaac"),) + others, 0)


class UpperCaseStrategy(CartesianProductStrategy):
    """
    The class itself with its words in upper case: a rule with one child that
    is a Cartesian product of one factor, not a disjoint union.
    """

    def decomposition_function(self, avoiding_with_prefix):
        return (UpperCaseExpansionStrategy.upper(avoiding_with_prefix),)

    def formal_step(self):
        return "write the words in upper case"

    def forward_map(self, avoiding_with_prefix, word, children=None):
        return (Word(word.upper()),)

    def backward_map(self, avoiding_with_prefix, words, children=None):
        yield Word(words[0].lower())

    @classmethod
    def from_dict(cls, d):
        return cls()


def test_reverse_of_a_one_child_rule_that_is_not_a_disjoint_union():
    comb_class = AvoidingWithPrefix("ab", ["aa"], "ab", False)
    rule = UpperCaseStrategy()(comb_class)
    assert not isinstance(rule.constructor, DisjointUnion)
    reverse = rule.to_reverse_rule(0)
    for size in range(2, 7):
        for word in comb_class.objects_of_size(size):
            upper_case = Word(word.upper())
            assert reverse.forward_map(upper_case) == (word,)
            assert list(reverse.backward_map((word,))) == [upper_case]


class NowhereUpperCaseStrategy(UpperCaseStrategy):
    """
    As UpperCaseStrategy, but the forward map places a word in no child, as a
    faulty strategy's might.
    """

    def forward_map(self, avoiding_with_prefix, word, children=None):
        return (None,)


def test_reverse_of_a_one_child_rule_whose_forward_map_places_nothing():
    rule = NowhereUpperCaseStrategy()(AvoidingWithPrefix("ab", ["aa"], "ab", False))
    reverse = rule.to_reverse_rule(0)
    with pytest.raises(AssertionError):
        list(reverse.backward_map((Word("abab"),)))


class NoPreimageUpperCaseExpansionStrategy(UpperCaseExpansionStrategy):
    """
    As UpperCaseExpansionStrategy, but the backward map gives no word, as a
    faulty strategy's might.
    """

    def backward_map(self, avoiding_with_prefix, words, children=None):
        yield from ()


def test_reverse_rule_of_a_map_with_no_preimage():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "a", False)
    rule = NoPreimageUpperCaseExpansionStrategy()(comb_class)
    reverse = rule.to_reverse_rule(0)
    with pytest.raises(AssertionError):
        reverse.forward_map(Word("AAA"))


class DividedUnion(DisjointUnion):
    """
    A constructor that subclasses DisjointUnion, as Tilings' DivideByN does for
    rules that divide rather than add.
    """


class DividedUpperCaseExpansionStrategy(UpperCaseExpansionStrategy):
    """
    As UpperCaseExpansionStrategy, but its constructor subclasses DisjointUnion.
    """

    def constructor(self, comb_class, children=None):
        if children is None:
            children = self.decomposition_function(comb_class)
        return DividedUnion(comb_class, children)


def test_reverse_of_a_rule_whose_constructor_subclasses_disjoint_union():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "abc", False)
    rule = DividedUpperCaseExpansionStrategy()(comb_class)
    reverse = rule.to_reverse_rule(2)
    with pytest.raises(NotImplementedError):
        reverse.forward_map(Word("AAAB"))
    with pytest.raises(NotImplementedError):
        next(reverse.backward_map((Word("aaab"), None, None, None)))


class UnbuiltUpperCaseStrategy(UpperCaseStrategy):
    """
    As UpperCaseStrategy, but its constructor cannot be built, as an untracked
    fusion's cannot.
    """

    def constructor(self, comb_class, children=None):
        raise NotImplementedError("no constructor")


def test_reverse_of_a_one_child_rule_whose_constructor_cannot_be_built():
    comb_class = AvoidingWithPrefix("ab", ["aa"], "ab", False)
    reverse = UnbuiltUpperCaseStrategy()(comb_class).to_reverse_rule(0)
    for size in range(2, 7):
        for word in comb_class.objects_of_size(size):
            upper_case = Word(word.upper())
            assert reverse.forward_map(upper_case) == (word,)
            assert list(reverse.backward_map((word,))) == [upper_case]


def test_reverse_of_a_disjoint_union_with_two_non_empty_children():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "ab", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    assert [child.is_empty() for child in rule.children] == [False, True, False]
    reverse = rule.to_reverse_rule(2)
    assert list(reverse.backward_map((Word("aaa"), None, None))) == []
    assert list(reverse.backward_map((Word("aaab"), None, None))) == [Word("AAAB")]


def test_reverse_that_counts_an_empty_child():
    comb_class = AvoidingWithPrefix("aaa", ["aaaa"], "a", False)
    rule = UpperCaseExpansionStrategy()(comb_class)
    assert [child.is_empty() for child in rule.children] == [False, True]
    reverse = rule.to_reverse_rule(1)
    assert list(reverse.backward_map((Word("aaa"), None))) == []


@pytest.mark.parametrize("reverse", [False, True], ids=["forward", "reverse"])
@pytest.mark.parametrize("shared", [{"u": "u", "v": "u"}, {"v": "u", "u": "u"}])
def test_cartesian_product_shared_marker(shared, reverse):
    class MarkedProduct(RemoveFrontOfPrefix):
        def extra_parameters(self, comb_class, children=None):
            return shared, {"u": "v", "v": "u"}

    def marked_class(*parameters):
        comb_class = Mock(spec=CombinatorialClass, extra_parameters=parameters)
        comb_class.minimum_size_of_object.return_value = 0
        comb_class.get_minimum_value.return_value = 0
        comb_class.is_atom.return_value = False
        return comb_class

    parent = marked_class("u", "v")
    left = marked_class("u")
    right = marked_class("u", "v")
    x, u, v = sympy.symbols("x u v")
    p, a, b = map(sympy.Function, ["P", "A", "B"])
    functions = {parent: p(x, u, v), left: a(x, u), right: b(x, u, v)}
    rule = MarkedProduct()(parent, (left, right))
    if reverse:
        rule = rule.to_reverse_rule(0)

    assert rule.get_equation(functions.__getitem__) == sympy.Eq(
        p(x, u, v), a(x, u * v) * b(x, v, u)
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
