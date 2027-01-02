"""Tests for the generating function that a specification solves its equations for.

When the root's solution holds something no expansion can check, as the placeholder
of a rule with no equation, or a function named by a symbol, the generating function
cannot be found, and get_genf raises NotImplementedError, as its callers expect. A
solution in x alone that is not the counts still raises
IncorrectGeneratingFunctionError. The specifications are of the words of example.py."""

import re

import pytest
import sympy

import comb_spec_searcher.specification as specification_module
from comb_spec_searcher import (
    AtomStrategy,
    CombinatorialSpecification,
    CombinatorialSpecificationSearcher,
    DisjointUnion,
    StrategyPack,
    VerificationStrategy,
)
from comb_spec_searcher.exception import IncorrectGeneratingFunctionError
from example import AvoidingWithPrefix, ExpansionStrategy, RemoveFrontOfPrefix, pack

WORDS = AvoidingWithPrefix("", ["aa"], ["a", "b"])
WORDS_STARTING_WITH_A = AvoidingWithPrefix("a", ["aa"], ["a", "b"])


class UnequatedUnion(DisjointUnion):
    """A disjoint union with no equation."""

    def get_equation(self, lhs_func, rhs_funcs):
        raise NotImplementedError("the union has no equation")


class UnequatedExpansion(ExpansionStrategy):
    """The expansion of example.py, into a union with no equation."""

    def constructor(self, comb_class, children=None):
        if children is None:
            children = self.decomposition_function(comb_class)
        return UnequatedUnion(
            comb_class,
            children,
            extra_parameters=self.extra_parameters(comb_class, children),
        )


class VerificationByFunction(VerificationStrategy):
    """Verifies the words that start with a, with the generating function it is made
    with, and counts them by brute force."""

    def __init__(self, generating_function):
        self.generating_function = generating_function
        super().__init__()

    def verified(self, comb_class):
        return comb_class == WORDS_STARTING_WITH_A

    def formal_step(self):
        return f"the words that start with a, as {self.generating_function}"

    def from_dict(self, d):
        raise NotImplementedError

    def get_terms(self, comb_class, n):
        return comb_class.get_terms(n)

    def get_genf(self, comb_class, funcs=None):
        return self.generating_function


def search(strategy_pack: StrategyPack) -> CombinatorialSpecification:
    """The specification for the words that the strategy pack finds."""
    return CombinatorialSpecificationSearcher(WORDS, strategy_pack).auto_search()


def verified_by(generating_function) -> CombinatorialSpecification:
    """The specification for the words, with those that start with a verified by the
    given generating function."""
    verification = VerificationByFunction(generating_function)
    specification = search(pack.add_verification(verification))
    rule = specification.get_rule(WORDS_STARTING_WITH_A)
    assert isinstance(rule.strategy, VerificationByFunction)
    return specification


def test_a_rule_with_no_equation_raises_not_implemented():
    """The root's rule has no equation, so its equation is the placeholder
    NOTIMPLEMENTED(x), which stays in the root's solution: the generating function is
    not found, rather than wrong."""
    specification = search(
        StrategyPack(
            initial_strats=[RemoveFrontOfPrefix()],
            inferral_strats=[],
            expansion_strats=[[UnequatedExpansion()]],
            ver_strats=[AtomStrategy()],
            name="The pack of example.py, with an expansion that has no equation",
        )
    )
    with pytest.raises(NotImplementedError, match="NOTIMPLEMENTED"):
        specification.get_genf()


def test_a_named_function_raises_not_implemented():
    """A verified class whose equation names a function, as Tilings names one that is
    not algebraic, puts the name in the root's solution, which no expansion can
    check."""
    specification = verified_by(sympy.Symbol("F_named(x)"))
    with pytest.raises(NotImplementedError, match=r"F_named\(x\)"):
        specification.get_genf()


def test_a_wrong_equation_raises_incorrect_generating_function():
    """A verified class with a wrong generating function in x alone gives the root a
    solution in x alone that is not its counts."""
    x = sympy.Symbol("x")
    specification = verified_by(1 / (1 - x))
    with pytest.raises(IncorrectGeneratingFunctionError):
        specification.get_genf()


def specification_and_root():
    """The specification for the words, by the pack of example.py, and its root's
    function."""
    specification = search(pack)
    return specification, specification.get_function(specification.root)


def test_a_solution_without_the_root_raises_not_implemented(monkeypatch):
    """A solution that gives the root no value cannot be checked, and the error names
    the root."""
    specification, root = specification_and_root()
    monkeypatch.setattr(specification_module, "solve", lambda *args, **kwargs: [{}])
    with pytest.raises(NotImplementedError, match=re.escape(str(root))):
        specification.get_genf()


def test_the_error_names_every_unknown(monkeypatch):
    """The error lists what the root's solutions hold, in order, and says why it is
    raised."""
    specification, root = specification_and_root()
    x = sympy.Symbol("x")
    unknowns = sympy.Symbol("F_named(x)") + sympy.Function("NOTIMPLEMENTED")(x)
    monkeypatch.setattr(
        specification_module, "solve", lambda *args, **kwargs: [{root: unknowns}]
    )
    message = (
        "Can't find the generating function, as the solutions for the root hold "
        "F_named(x), NOTIMPLEMENTED(x), which no expansion can check."
    )
    with pytest.raises(NotImplementedError, match=re.escape(message)):
        specification.get_genf()


def test_the_error_names_both_reasons(monkeypatch):
    """A solution that gives the root no value, then one that holds an unknown: both
    are set aside, and the error names both, joined by ", and"."""
    specification, root = specification_and_root()
    x = sympy.Symbol("x")
    value_with_an_unknown = sympy.Symbol("F_named(x)") / (1 - x)
    monkeypatch.setattr(
        specification_module,
        "solve",
        lambda *args, **kwargs: [{}, {root: value_with_an_unknown}],
    )
    message = (
        "Can't find the generating function, as the solutions for the root hold "
        "F_named(x), which no expansion can check, and a solution gives the root, "
        f"{root}, no value."
    )
    with pytest.raises(NotImplementedError, match=re.escape(message)):
        specification.get_genf()


def test_a_solution_that_is_the_counts_is_found_after_one_with_unknowns(monkeypatch):
    """A solution that holds an unknown is set aside, and the next, in x alone and the
    counts, is returned."""
    specification, root = specification_and_root()
    x = sympy.Symbol("x")
    generating_function = (1 + x) / (1 - x - x**2)
    solutions = [
        {root: sympy.Symbol("F_named(x)") / (1 - x)},
        {root: generating_function},
    ]
    monkeypatch.setattr(
        specification_module, "solve", lambda *args, **kwargs: solutions
    )
    assert sympy.simplify(specification.get_genf() - generating_function) == 0
