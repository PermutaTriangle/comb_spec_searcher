"""Searches with symmetries in the pack, with and without a symmetry invariant."""

from functools import partial
from itertools import chain, permutations

import pytest

from comb_spec_searcher import (
    AtomStrategy,
    CombinatorialSpecification,
    CombinatorialSpecificationSearcher,
    StrategyPack,
)
from comb_spec_searcher.exception import NoMoreClassesToExpandError
from comb_spec_searcher.rule_db import RuleDB, RuleDBForest, RuleDBForgetStrategy
from comb_spec_searcher.strategies import (
    StrategyFactory,
    SymmetryStrategy,
    VerificationStrategy,
)
from example import (
    AvoidingWithPrefix,
    ExpansionStrategy,
    RemoveFrontOfPrefix,
    Word,
    pack,
)


class ExchangeLetters(SymmetryStrategy[AvoidingWithPrefix, Word]):
    """Exchange the letters of the alphabet for the given ones, in order."""

    def __init__(self, letters, **settings):
        self.letters = letters
        super().__init__(**settings)

    def decomposition_function(self, comb_class):
        table = str.maketrans("".join(comb_class.alphabet), self.letters)
        return (
            AvoidingWithPrefix(
                comb_class.prefix.translate(table),
                [patt.translate(table) for patt in comb_class.patterns],
                comb_class.alphabet,
                comb_class.just_prefix,
            ),
        )

    def formal_step(self):
        return f"exchange the letters for {self.letters}"

    def forward_map(self, comb_class, obj, children=None):
        table = str.maketrans("".join(comb_class.alphabet), self.letters)
        return (Word(obj.translate(table)),)

    def backward_map(self, comb_class, objs, children=None):
        table = str.maketrans(self.letters, "".join(comb_class.alphabet))
        yield Word(objs[0].translate(table))

    def __repr__(self):
        return f"{self.__class__.__name__}({self.letters!r})"

    def __str__(self):
        return self.formal_step()

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


class Exchanges(StrategyFactory[AvoidingWithPrefix]):
    """The exchanges of the letters for each of the given orders of them."""

    def __init__(self, *orders):
        self.orders = orders

    def __call__(self, comb_class):
        return map(ExchangeLetters, self.orders)

    def __repr__(self):
        return f"{self.__class__.__name__}{self.orders!r}"

    def __str__(self):
        return f"exchange the letters for {' or '.join(self.orders)}"

    @classmethod
    def from_dict(cls, d):
        return cls(*d["orders"])


def smallest_image(comb_class):
    """The smallest prefix and patterns that exchanging letters gives."""
    orders = map("".join, permutations(comb_class.alphabet))
    images = (ExchangeLetters(letters)(comb_class).children[0] for letters in orders)
    return min((image.prefix, image.patterns, image.just_prefix) for image in images)


class RecordingSearcher(CombinatorialSpecificationSearcher):
    """
    A searcher for the words over a, b and c that avoid the patterns, with exchanges
    of the letters as symmetries. It expands all there is, and records it in order.
    """

    def __init__(self, patterns, symmetries, ruledb, prefix="", strategies=pack):
        self.expanded = []
        start_class = AvoidingWithPrefix(prefix, patterns, "abc")
        symmetric_pack = strategies.add_symmetry(symmetries)
        super().__init__(start_class, symmetric_pack, ruledb=ruledb)
        with pytest.raises(NoMoreClassesToExpandError):
            while True:
                self.do_level()
        self.classes = [self.classdb.get_class(label) for label in self.classdb]

    def _expand(self, comb_class, label, strategies, inferral):
        self.expanded.append((comb_class, strategies))
        super()._expand(comb_class, label, strategies, inferral)

    def prefixes_expanded(self):
        return {comb_class.prefix for comb_class, _ in self.expanded}

    def prefixes_met(self):
        return {comb_class.prefix for comb_class in self.classes}

    def check_specification(self):
        spec = self.get_specification(minimization_time_limit=0)
        assert [spec.count_objects_of_size(n) for n in range(7)] == [
            len(list(self.start_class.objects_of_size(n))) for n in range(7)
        ]


ALL_EXCHANGES = Exchanges("acb", "bac", "bca", "cab", "cba")


@pytest.mark.parametrize("ruledb_class", [RuleDB, RuleDBForgetStrategy, RuleDBForest])
@pytest.mark.parametrize(
    "patterns, symmetries",
    [
        (["aa"], ALL_EXCHANGES),
        (["aa", "bb", "cc"], ALL_EXCHANGES),
        (["abc", "bca", "cab"], Exchanges("bca", "cab")),
        (["aab", "bba"], Exchanges("bac")),
    ],
)
def test_same_search_without_images(monkeypatch, ruledb_class, patterns, symmetries):
    """
    With an invariant, the search expands the same classes in the same order as with
    every image, stores only the classes that it meets, and looks each up once.
    """
    every_image = RecordingSearcher(patterns, symmetries, ruledb_class())
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    met_images = RecordingSearcher(patterns, symmetries, ruledb_class())
    assert met_images.expanded == every_image.expanded
    assert set(met_images.classes) < set(every_image.classes)
    assert met_images.func_calls["symmetry expand"] == len(met_images.classes)
    for comb_class in met_images.classes:
        assert met_images.classdb.is_empty(comb_class) == comb_class.is_empty()
    every_image.check_specification()
    met_images.check_specification()


def test_a_value_for_some_classes_only(monkeypatch):
    """The search makes every image of the classes that have no value."""

    def value(comb_class):
        return smallest_image(comb_class) if len(comb_class.prefix) == 1 else None

    every_image = RecordingSearcher(["aa"], ALL_EXCHANGES, RuleDB())
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", value)
    searcher = RecordingSearcher(["aa"], ALL_EXCHANGES, RuleDB())
    assert searcher.expanded == every_image.expanded
    assert set(searcher.classes) < set(every_image.classes)


def test_symmetries_given_one_by_one(monkeypatch):
    """The symmetries can be strategies of their own, and not only one factory."""
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    patterns = ["aa", "bb", "cc"]
    from_factory = RecordingSearcher(patterns, ALL_EXCHANGES, RuleDB())
    strategies = StrategyPack(
        [RemoveFrontOfPrefix()],
        [],
        [[ExpansionStrategy()]],
        [AtomStrategy()],
        "four symmetries",
        symmetries=map(ExchangeLetters, ("acb", "bac", "bca", "cab")),
    )
    one_by_one = RecordingSearcher(
        patterns, Exchanges("cba"), RuleDB(), strategies=strategies
    )
    assert one_by_one.expanded == from_factory.expanded


@pytest.mark.parametrize(
    "start, expanded, met",
    [
        ("", {"", "a", "ab"}, {"", "a", "b", "c", "aa", "ab", "ac"}),
        ("a", {"a", "ab"}, {"a", "b", "aa", "ab", "ac"}),
    ],
)
def test_an_image_is_not_expanded(monkeypatch, start, expanded, met):
    """Exchanging the letters takes the class with prefix a to those with b and c."""
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    searcher = RecordingSearcher(["aa", "bb", "cc"], ALL_EXCHANGES, RuleDB(), start)
    assert searcher.prefixes_expanded() == expanded
    assert searcher.prefixes_met() == met


def test_an_image_of_an_empty_class_is_empty(monkeypatch):
    """The class with prefix b is an image of that with prefix a, and is not asked."""
    asked = []

    def is_empty(comb_class):
        asked.append(comb_class.prefix)
        return any(patt in comb_class.prefix for patt in comb_class.patterns)

    monkeypatch.setattr(AvoidingWithPrefix, "is_empty", is_empty)
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    searcher = RecordingSearcher(["a", "b"], Exchanges("bac"), RuleDB())
    assert "a" in asked and "b" not in asked
    image = AvoidingWithPrefix("b", ["a", "b"], "abc")
    assert searcher.classdb.is_empty(image) and "b" not in asked


def test_symmetry_that_is_not_its_own_inverse(monkeypatch):
    """
    The one symmetry takes a to b, b to c and c to a. The class with prefix b is joined
    to the one with prefix a by the symmetry of a, and the one with prefix c by its own.
    """
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    searcher = RecordingSearcher(["ab", "bc", "ca"], Exchanges("bca"), RuleDB())
    first, *others = (
        searcher.classdb.get_label(
            AvoidingWithPrefix(prefix, ["ab", "bc", "ca"], "abc")
        )
        for prefix in "abc"
    )
    assert all(searcher.ruledb.are_equivalent(first, other) for other in others)
    assert not {"b", "c"} & searcher.prefixes_expanded()
    searcher.check_specification()


@pytest.mark.parametrize("prefix", ["", "ab"])
def test_classes_that_share_a_value_but_are_no_images(monkeypatch, prefix):
    """
    Only the symmetries join classes, however many share a value. An image is found
    also when it is neither the first nor the last of them that was met.
    """
    patterns, symmetries = ["aba", "bab"], Exchanges("bac")
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    images_share = RecordingSearcher(patterns, symmetries, RuleDB(), prefix)
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", lambda self: 0)
    all_share = RecordingSearcher(patterns, symmetries, RuleDB(), prefix)
    assert all_share.expanded == images_share.expanded
    assert all_share.classes == images_share.classes
    all_share.check_specification()


class RulesFor(StrategyFactory[AvoidingWithPrefix]):
    """
    Give the words with one prefix the rules by which a strategy takes apart the words
    with other prefixes. These give their rules too, but may not be expanded.
    """

    def __init__(self, prefix, strategy, *others):
        self.prefix = prefix
        self.strategy = strategy
        self.others = others

    def __call__(self, comb_class):
        if comb_class.prefix in (self.prefix, *self.others):
            for prefix in self.others:
                words = AvoidingWithPrefix(prefix, comb_class.patterns, "abc")
                yield self.strategy(words)

    def __repr__(self):
        return f"{self.__class__.__name__}{(self.prefix, self.strategy, *self.others)}"

    def __str__(self):
        return f"for prefix {self.prefix} and {self.others}, {self.strategy}"

    @classmethod
    def from_dict(cls, d):
        raise NotImplementedError


@pytest.mark.parametrize(
    "ruledb_class",
    [RuleDB, RuleDBForgetStrategy, RuleDBForest, partial(RuleDBForest, reverse=False)],
)
@pytest.mark.parametrize("invariant", [smallest_image, lambda comb_class: 0])
@pytest.mark.parametrize("image_is_first", [True, False])
def test_image_that_is_only_a_parent(
    monkeypatch, ruledb_class, invariant, image_is_first
):
    """
    The class with prefix b is no child of a rule, so it is not met. But it has a rule,
    which its image with prefix a needs, whether the rule or the image comes first.
    """
    remove_c = RulesFor("ca", RemoveFrontOfPrefix(), "ca")
    others = "cc", "b", "b"  # one that is no image, and one with its rule given twice
    if image_is_first:
        order = [remove_c], [], [[RulesFor("a", ExpansionStrategy(), *others)]]
    else:
        order = [RulesFor("ca", ExpansionStrategy(), *others)], [], [[remove_c]]
    strategies = StrategyPack(*order, [AtomStrategy()], "rules of others")
    patterns = ["aa", "ab", "ac", "ba", "bb", "bc"]

    def search():
        symmetries, ruledb = Exchanges("bac"), ruledb_class()
        return RecordingSearcher(patterns, symmetries, ruledb, "ca", strategies)

    every_image = search()
    every_image.check_specification()
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", invariant)
    met_images = search()
    met_images.check_specification()
    assert met_images.expanded == every_image.expanded
    parents = list(chain(*met_images.parents_by_symmetry_invariant.values()))
    assert not met_images.symmetry_expanded.intersection(parents)
    prefixes = [met_images.classdb.get_class(label).prefix for label in parents]
    assert prefixes == ["cc", "b"]


def test_every_parent_is_joined_to_its_image(monkeypatch):
    """Two classes that are only parents, with prefixes b and c, have the image a."""
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    expand = RulesFor("ca", ExpansionStrategy(), "b", "c")
    remove_c = RulesFor("ca", RemoveFrontOfPrefix(), "ca")
    strategies = StrategyPack([expand], [], [[remove_c]], [AtomStrategy()], "others")
    patterns = ["aa", "bb", "cc"]
    searcher = RecordingSearcher(patterns, ALL_EXCHANGES, RuleDB(), "ca", strategies)
    first, *others = (
        searcher.classdb.get_label(AvoidingWithPrefix(prefix, patterns, "abc"))
        for prefix in "abc"
    )
    assert first in searcher.symmetry_expanded
    assert not searcher.symmetry_expanded.intersection(others)
    assert all(searcher.ruledb.are_equivalent(first, other) for other in others)


def test_a_parent_that_is_met_later_is_expanded(monkeypatch):
    """
    The class with prefix a has a rule before it is met. It is expanded like any other
    class, also when one that shares its value, but is no image of it, is met later.
    """
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", lambda self: 0)
    a_before_start = RulesFor("", ExpansionStrategy(), "a", "")
    strategies = StrategyPack(
        [RemoveFrontOfPrefix(), a_before_start],
        [],
        [[ExpansionStrategy()]],
        [AtomStrategy()],
        "the rule of a first",
    )
    patterns, symmetries = ["aa", "bb"], Exchanges("bac")
    searcher = RecordingSearcher(patterns, symmetries, RuleDB(), "", strategies)
    assert {"a", "c"} <= searcher.prefixes_expanded()
    assert "b" not in searcher.prefixes_expanded()
    searcher.check_specification()


def test_a_symmetry_of_another_class_joins_nothing(monkeypatch):
    """
    The symmetries give every class the rule that takes the prefix b to the prefix a.
    It joins these two classes, and no other class to the one with prefix a.
    """

    class OneRule(Exchanges):
        def __call__(self, comb_class):
            yield ExchangeLetters("bac")(AvoidingWithPrefix("b", ["aa", "bb"], "abc"))

    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", lambda self: 0)
    searcher = RecordingSearcher(["aa", "bb"], OneRule(), RuleDB())
    assert "a" in searcher.prefixes_expanded()
    assert "b" not in searcher.prefixes_expanded()
    searcher.check_specification()


def test_forest_without_reverse_rules(monkeypatch):
    """
    The class that is not expanded gets its counts from the image that is, also when
    the forest does not add the reverse of a rule.
    """
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    ruledb = RuleDBForest(reverse=False)
    searcher = RecordingSearcher(["aa", "bb"], Exchanges("bac"), ruledb)
    searcher.check_specification()


@pytest.mark.parametrize("invariant", [lambda comb_class: None, smallest_image])
def test_forest_without_reverse_rules_when_the_image_has_the_rule(
    monkeypatch, invariant
):
    """
    The class with prefix a is met before its image with prefix b, but it has no rule
    of its own. So it gets its counts from the image.
    """
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", invariant)
    first = RulesFor("", ExpansionStrategy(), "")
    second = RulesFor("a", ExpansionStrategy(), "b")
    strategies = StrategyPack([first], [], [[second]], [AtomStrategy()], "others")
    patterns = ["aa", "ab", "ba", "bb", "c"]
    ruledb = RuleDBForest(reverse=False)
    searcher = RecordingSearcher(patterns, Exchanges("bac"), ruledb, "", strategies)
    searcher.check_specification()


@pytest.mark.parametrize(
    "letters, counts",
    [("ba", [0, 1, 2, 3, 5, 8, 13]), ("acb", [0, 1, 3, 8, 22, 60, 164])],
)
def test_forget_strategy_that_was_not_applied(letters, counts):
    """
    Only the image of the start class is worked from, so no initial strategy is applied
    to the start class. With two letters, no words that one would give were met. With
    three, only some were. The strategy of the start class still has to be found again.
    """
    start_class = AvoidingWithPrefix("b", ["aa"], sorted(letters))
    to_image = ExchangeLetters(letters, ignore_parent=True, workable=True)
    searcher = CombinatorialSpecificationSearcher(
        start_class, pack.add_inferral(to_image), ruledb=RuleDBForgetStrategy()
    )
    spec = searcher.auto_search()
    assert [spec.count_objects_of_size(n) for n in range(7)] == counts


def test_forget_strategy_passes_over_an_image_not_met(monkeypatch):
    """The first images that the factory gives were not met, and a later one was."""
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", smallest_image)
    symmetries = Exchanges("cba", "acb", "cab", "bca", "bac")
    searcher = RecordingSearcher(["aa"], symmetries, RuleDBForgetStrategy(), "c")
    searcher.check_specification()


class ExpandLater(VerificationStrategy[AvoidingWithPrefix, Word]):
    """Verify the words that it is applied to, which are to be expanded later."""

    def verified(self, comb_class):
        return True

    def formal_step(self):
        return "to be expanded"

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


def test_an_expansion_makes_every_image(monkeypatch):
    """
    The words with prefix b are expanded, and lead to those with prefix ba. These have
    no strategy, and get their counts from their image with prefix ab. That one has its
    rule from the specification, so the search never meets it and must not use a value.
    """
    asked = []

    def value(comb_class):
        asked.append(comb_class)
        return smallest_image(comb_class)

    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", value)
    root, *others = (
        AvoidingWithPrefix(prefix, ["aa", "bb", "c"], "abc")
        for prefix in ("", "a", "ab", "b")
    )
    strategies = ExpansionStrategy(), RemoveFrontOfPrefix(), ExpandLater()
    rules = [ExpansionStrategy()(root)]
    rules.extend(strategy(other) for strategy, other in zip(strategies, others))
    children = {child for rule in rules for child in rule.children}
    rules.extend(AtomStrategy()(child) for child in children if child.is_atom())
    expansions = StrategyPack(
        [RulesFor("b", ExpansionStrategy(), "b")],
        [],
        [],
        [AtomStrategy()],
        "expansions",
        symmetries=[Exchanges("bac")],
    )
    spec = CombinatorialSpecification(root, rules)
    spec = spec.expand_comb_class(others[-1], expansions, False, False)
    assert [spec.count_objects_of_size(n) for n in range(7)] == [1, 2, 2, 2, 2, 2, 2]
    assert not asked


class VerifiedBy(VerificationStrategy[AvoidingWithPrefix, Word]):
    """Verify the words with each of the given prefixes by those with some others."""

    def __init__(self, others):
        self.others = others
        super().__init__(ignore_parent=False)

    def decomposition_function(self, comb_class):
        if not self.verified(comb_class):
            return None
        return tuple(
            AvoidingWithPrefix(prefix, comb_class.patterns, comb_class.alphabet)
            for prefix in self.others[comb_class.prefix]
        )

    def shifts(self, comb_class, children=None):
        return (0,) * len(self.others[comb_class.prefix])

    def verified(self, comb_class):
        return not comb_class.just_prefix and comb_class.prefix in self.others

    def formal_step(self):
        return "verified by others"

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@pytest.mark.parametrize("invariant", [smallest_image, lambda comb_class: 0])
def test_a_root_that_verification_leads_back_to(monkeypatch, invariant):
    """
    The root, with prefix a, is verified by the words with prefixes ab and b, and those
    with ab by the root. So it is met before its image b, and once more after it. That
    must not join it to b and stop it, as b is stopped already.
    """
    strategies = StrategyPack(
        [RemoveFrontOfPrefix()],
        [],
        [[ExpansionStrategy()]],
        [AtomStrategy(), VerifiedBy({"a": ("ab", "b"), "ab": "a"})],
        "a root that is met twice",
    )
    arguments = ["aa", "bb", "cc"], ALL_EXCHANGES
    every_image = RecordingSearcher(*arguments, RuleDBForest(), "a", strategies)
    monkeypatch.setattr(AvoidingWithPrefix, "symmetry_invariant", invariant)
    searcher = RecordingSearcher(*arguments, RuleDBForest(), "a", strategies)
    assert searcher.expanded == every_image.expanded
    assert "a" in searcher.prefixes_expanded()
    searcher.check_specification()
