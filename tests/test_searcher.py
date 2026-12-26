import pytest

from comb_spec_searcher import CombinatorialSpecificationSearcher
from comb_spec_searcher.bijection import ParallelInfo
from comb_spec_searcher.exception import (
    NoMoreClassesToExpandError,
    SpecificationNotFound,
)
from comb_spec_searcher.rule_db import RuleDB, RuleDBForgetStrategy
from comb_spec_searcher.strategies import SymmetryStrategy
from example import AvoidingWithPrefix, Word, pack


class SwapLetters(SymmetryStrategy[AvoidingWithPrefix, Word]):
    """
    Swap the letters a and b in the prefix, the patterns and the words.

    With `one_way`, a rule goes from the class to its image only, and the image is
    expanded too. A class and its image are then joined by a cycle of two rules.
    """

    def __init__(self, one_way: bool = False):
        self.one_way = one_way
        super().__init__(workable=one_way)

    @staticmethod
    def swap(word):
        return Word(word.translate(str.maketrans("ab", "ba")))

    def decomposition_function(self, comb_class):
        return (
            AvoidingWithPrefix(
                self.swap(comb_class.prefix),
                [self.swap(patt) for patt in comb_class.patterns],
                comb_class.alphabet,
                comb_class.just_prefix,
            ),
        )

    def is_two_way(self, comb_class):
        return not self.one_way

    def formal_step(self):
        return "swap the letters a and b"

    def forward_map(self, comb_class, obj, children=None):
        return (self.swap(obj),)

    def backward_map(self, comb_class, objs, children=None):
        yield self.swap(objs[0])

    def __repr__(self):
        return f"{self.__class__.__name__}(one_way={self.one_way})"

    def __str__(self):
        return self.formal_step()

    @classmethod
    def from_dict(cls, d):
        return cls(**d)


@pytest.mark.timeout(5)
def test_do_level():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["aabb", "bbbbab"], alphabet)
    searcher = CombinatorialSpecificationSearcher(start_class, pack)
    with pytest.raises(NoMoreClassesToExpandError):
        while True:
            searcher.do_level()
    assert all(searcher.classqueue.queue_sizes)


def test_no_spec_exception():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["aabb", "bbbbab"], alphabet)
    searcher = CombinatorialSpecificationSearcher(start_class, pack)
    for _ in range(2):
        searcher.do_level()
    assert not searcher.ruledb.has_specification()
    with pytest.raises(SpecificationNotFound):
        searcher.get_specification()
    with pytest.raises(SpecificationNotFound):
        searcher.ruledb.get_specification_rules()


def test_iterative():
    alphabet = ["a", "b"]
    start_class = AvoidingWithPrefix("", ["a"], alphabet)
    it_pack = pack.make_iterative("iterative")
    searcher = CombinatorialSpecificationSearcher(start_class, it_pack)
    searcher.auto_search()


@pytest.mark.parametrize("ruledb_class", [RuleDB, RuleDBForgetStrategy])
def test_first_answer_after_a_cycle_joins_the_root(ruledb_class):
    """
    Two one-way rules join the root to its image, once the database is asked for a
    specification. That first answer already has to be right.
    """
    start_class = AvoidingWithPrefix("", ["aa"], ["a", "b"])
    one_way_pack = pack.add_expansion([SwapLetters(one_way=True)])
    searcher = CombinatorialSpecificationSearcher(
        start_class, one_way_pack, ruledb=ruledb_class()
    )
    with pytest.raises(NoMoreClassesToExpandError):
        while True:
            searcher.do_level()
    spec = searcher.get_specification(minimization_time_limit=0)
    assert [spec.count_objects_of_size(n) for n in range(7)] == [1, 2, 3, 5, 8, 13, 21]


@pytest.mark.parametrize("ruledb_class", [RuleDB, RuleDBForgetStrategy])
def test_iterative_with_a_symmetry(ruledb_class):
    """
    The rules of an iterative specification may use the root, also when a symmetry
    makes the root equivalent to another class.
    """
    start_class = AvoidingWithPrefix("", ["a"], ["a", "b"])
    it_pack = pack.add_symmetry(SwapLetters()).make_iterative("iterative")
    searcher = CombinatorialSpecificationSearcher(
        start_class, it_pack, ruledb=ruledb_class()
    )
    spec = searcher.auto_search()
    assert [spec.count_objects_of_size(n) for n in range(7)] == [1] * 7
    assert searcher.ruledb.equivdb[searcher.start_label] != searcher.start_label


def test_parallel_info_after_a_cycle_joins_the_root():
    """
    The search finds a specification in its first level, and the additional level
    then makes the root equivalent to its image.
    """
    start_class = AvoidingWithPrefix("", ["a"], ["a", "b"])
    one_way_pack = pack.add_expansion([SwapLetters(one_way=True)])
    searcher = CombinatorialSpecificationSearcher(start_class, one_way_pack)
    info = ParallelInfo(searcher, additional_levels=1)
    assert info.root_eq_label in info.eq_label_rules
    assert info.root_class == start_class


@pytest.mark.parametrize("ruledb_class", [RuleDB, RuleDBForgetStrategy])
def test_iterative_after_a_cycle_joins_the_root(ruledb_class):
    """
    The iterative search asks for the label of the root once the cycles of one-way
    rules are connected, which joins the root to its image here.
    """
    start_class = AvoidingWithPrefix("", ["a"], ["a", "b"])
    it_pack = pack.add_expansion([SwapLetters(one_way=True)]).make_iterative("it")
    searcher = CombinatorialSpecificationSearcher(
        start_class, it_pack, ruledb=ruledb_class()
    )
    with pytest.raises(NoMoreClassesToExpandError):
        while True:
            searcher.do_level()
    spec = searcher.get_specification()
    assert [spec.count_objects_of_size(n) for n in range(7)] == [1] * 7


def test_iterative_without_an_iterative_specification():
    """The rules have a specification, but none whose only cycles use the root."""
    start_class = AvoidingWithPrefix("", ["ab"], ["a", "b"])
    CombinatorialSpecificationSearcher(start_class, pack).auto_search()
    it_pack = pack.make_iterative("iterative")
    with pytest.raises(SpecificationNotFound):
        CombinatorialSpecificationSearcher(start_class, it_pack).auto_search()
