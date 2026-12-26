"""Searches with symmetries in the pack."""

from comb_spec_searcher import CombinatorialSpecificationSearcher
from comb_spec_searcher.rule_db import RuleDBForgetStrategy
from comb_spec_searcher.strategies import SymmetryStrategy
from example import AvoidingWithPrefix, Word, pack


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


def test_forget_strategy_that_was_not_applied():
    """
    Only the image of the start class is worked from, so no initial strategy is applied
    to the start class. The words that one would give were never met, and the strategy
    of the start class still has to be found again.
    """
    start_class = AvoidingWithPrefix("b", ["aa"], "ab")
    to_image = ExchangeLetters("ba", ignore_parent=True, workable=True)
    searcher = CombinatorialSpecificationSearcher(
        start_class, pack.add_inferral(to_image), ruledb=RuleDBForgetStrategy()
    )
    spec = searcher.auto_search()
    assert [spec.count_objects_of_size(n) for n in range(7)] == [0, 1, 2, 3, 5, 8, 13]
