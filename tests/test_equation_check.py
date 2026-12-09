from collections import Counter
from unittest.mock import Mock, patch

import pytest
import sympy

from comb_spec_searcher.equation_check import EquationChecker
from comb_spec_searcher.exception import SanityCheckFailure
from comb_spec_searcher.utils import sympy_expr_to_maple


def test_marker_substitution():
    x, a, b = sympy.symbols("x a b")
    f, g = map(sympy.Function, ("F_0", "F_1"))
    parent = Mock(extra_parameters=("a", "b"))
    child = Mock(extra_parameters=("a",))
    parent.get_terms.side_effect = lambda n: Counter({(n, n): 1})
    child.get_terms.side_effect = lambda n: Counter({(n,): 1})
    spec = Mock(rules_dict={parent: None, child: None})
    spec.get_function.side_effect = {parent: f(x, a, b), child: g(x, a)}.__getitem__
    checker = EquationChecker(spec, length=2)
    checker.check(sympy.Eq(f(x, a, b), g(x, a * b)))
    with pytest.raises(SanityCheckFailure, match="size 1"):
        checker.check(sympy.Eq(f(x, a, b), g(x, b)))
    assert child.get_terms.call_count == 3


def test_division_and_unknown_function():
    x = sympy.Symbol("x")
    f = sympy.Function("F_0")(x)
    cls = Mock(extra_parameters=())
    cls.get_terms.side_effect = lambda n: Counter({(): int(n >= 2)})
    spec = Mock(rules_dict={cls: None})
    spec.root.from_genf_name.return_value = None
    spec.get_function.return_value = f
    checker = EquationChecker(spec, length=3)
    checker.check(sympy.Eq(f / x**2, 1 / (1 - x)))
    with pytest.raises(SanityCheckFailure, match="size 3"):
        checker.check(sympy.Eq(f / x**2, 1 + x + x**2))
    with pytest.raises(NotImplementedError, match="NOTIMPLEMENTED"):
        checker.check(sympy.Eq(f, sympy.Function("NOTIMPLEMENTED")(x)))


def test_named_class():
    x, k = sympy.symbols("x k")
    f = sympy.Function("F_0")(x, k)
    g = sympy.Function("G")
    marked = Mock(extra_parameters=("k",))
    marked.get_terms.side_effect = lambda n: Counter({(n,): n + 1})
    ordinary = Mock(extra_parameters=())
    ordinary.get_terms.side_effect = lambda n: Counter({(): n + 1})
    marked.from_genf_name.return_value = ordinary
    spec = Mock(root=marked, rules_dict={marked: None})
    spec.get_function.return_value = f
    checker = EquationChecker(spec, length=3)
    checker.check(sympy.Eq(f, g(x * k)))
    with pytest.raises(SanityCheckFailure, match="size 1"):
        checker.check(sympy.Eq(f, g(x)))
    marked.from_genf_name.assert_called_once_with("G")


def test_named_function_maple_export():
    x, k = sympy.symbols("x k_0")
    f = sympy.Function("F_Av(1234,1324)")
    assert sympy_expr_to_maple(f(x)) == "F[Av(1234,1324), x]"
    assert sympy_expr_to_maple(f(x * k)) == "F[Av(1234,1324), x, k[0]]"


def test_pump_marked_system():
    x, k = sympy.symbols("x k")
    f, g = map(sympy.Function, ("F", "G"))
    root = Mock(extra_parameters=("k",))
    child = Mock(extra_parameters=("k",))
    spec = Mock(root=root, rules_dict={root: None, child: None})
    spec.get_function.side_effect = {root: f(x, k), child: g(x, k)}.__getitem__
    for cls in (root, child):
        cls.minimum_size_of_object.return_value = 0
        cls.possible_parameters.side_effect = lambda n: ({"k": i} for i in range(n + 1))
    counts = [1, 2, 8, 40]
    root.get_terms.side_effect = lambda n: Counter({(n,): counts[n]})
    equations = [
        sympy.Eq(f(x, k), g(k * x, 1)),
        sympy.Eq(g(x, k), (1 - sympy.sqrt(1 - 8 * k * x)) / (4 * k * x)),
    ]
    checker = EquationChecker(spec, length=3)
    checker.check_root(equations)
    child.get_terms.assert_not_called()
    with pytest.raises(SanityCheckFailure, match="size 1"):
        checker.check_root([sympy.Eq(f(x, k), g(x, 1)), equations[1]])


def test_pump_selects_algebraic_branch():
    x = sympy.Symbol("x")
    f = sympy.Function("F")(x)
    root = Mock(extra_parameters=())
    root.minimum_size_of_object.return_value = 0
    counts = [1, 1, 2, 5, 14]
    root.get_terms.side_effect = lambda n: Counter({(): counts[n]})
    spec = Mock(root=root, rules_dict={root: None})
    spec.get_function.return_value = f
    checker = EquationChecker(spec, length=4)
    checker.check_root([sympy.Eq(f**2 - f, x * f**3)])


def test_pump_undetermined_root():
    x = sympy.Symbol("x")
    f = sympy.Function("F")(x)
    root = Mock(extra_parameters=())
    root.minimum_size_of_object.return_value = 0
    spec = Mock(root=root, rules_dict={root: None})
    spec.get_function.return_value = f
    checker = EquationChecker(spec, length=2)
    checker.check(sympy.Eq(f, f))
    with pytest.raises(NotImplementedError, match="determine"):
        checker.check_root([sympy.Eq(f, f)])


@pytest.mark.parametrize("constant", [0, 1])
def test_pump_named_class_and_shifted_equation(constant):
    x = sympy.Symbol("x")
    f, h, named = (sympy.Function(name)(x) for name in ("F", "H", "Named"))
    root, child, known = (Mock(extra_parameters=()) for _ in range(3))
    root.minimum_size_of_object.return_value = 0
    child.minimum_size_of_object.return_value = int(constant == 0)
    root.from_genf_name.return_value = known
    root.get_terms.side_effect = known.get_terms.side_effect = lambda n: Counter(
        {(): n + 1}
    )
    spec = Mock(root=root, rules_dict={root: None, child: None})
    spec.get_function.side_effect = {root: f, child: h}.__getitem__
    checker = EquationChecker(spec, length=3)
    checker.check_root(
        [sympy.Eq(h, constant + x * f), sympy.Eq(h, constant + x * named)]
    )
    child.get_terms.assert_not_called()


def test_pump_allows_free_auxiliary_series():
    x = sympy.Symbol("x")
    f, g = (sympy.Function(name)(x) for name in ("F", "G"))
    root, child = (Mock(extra_parameters=()) for _ in range(2))
    for cls in (root, child):
        cls.minimum_size_of_object.return_value = 0
    root.get_terms.side_effect = lambda n: Counter({(): n + 1})
    spec = Mock(root=root, rules_dict={root: None, child: None})
    spec.get_function.side_effect = {root: f, child: g}.__getitem__
    checker = EquationChecker(spec, length=3)
    checker.check_root([sympy.Eq(f, 1 / (1 - x) ** 2), sympy.Eq(g, g)])


def test_pump_delayed_product():
    x = sympy.Symbol("x")
    f, g, h = (sympy.Function(name)(x) for name in ("F", "G", "H"))
    root, child, auxiliary = (Mock(extra_parameters=()) for _ in range(3))
    root.minimum_size_of_object.return_value = 2
    child.minimum_size_of_object.return_value = 1
    auxiliary.minimum_size_of_object.return_value = 0
    root.get_terms.side_effect = lambda n: Counter({(): max(n - 1, 0)})
    spec = Mock(root=root, rules_dict={root: None, child: None, auxiliary: None})
    spec.get_function.side_effect = {root: f, child: g, auxiliary: h}.__getitem__
    checker = EquationChecker(spec, length=6)
    checker.check_root(
        [sympy.Eq(f, g**2), sympy.Eq(h, 1 + x * g), sympy.Eq(h, 1 + x**2 / (1 - x))]
    )
    child.get_terms.assert_not_called()
    auxiliary.get_terms.assert_not_called()


@pytest.mark.parametrize("size", [0, 1, 5])
def test_pump_named_factor(size):
    x = sympy.Symbol("x")
    f, named = (sympy.Function(name)(x) for name in ("F", "Named"))
    root, known = Mock(extra_parameters=()), Mock(extra_parameters=())
    root.minimum_size_of_object.return_value = 0
    root.from_genf_name.return_value = known
    root.get_terms.side_effect = lambda n: Counter({(): 2 ** (n - 1) if n else 1})

    def terms(n):
        assert n <= size
        return Counter({(): 1})

    known.get_terms.side_effect = terms
    spec = Mock(root=root, rules_dict={root: None})
    spec.get_function.return_value = f
    checker = EquationChecker(spec, length=size)
    checker.check_root([sympy.Eq(f, 1 + x * named * f)])
    if size:
        with pytest.raises(SanityCheckFailure, match="size 1"):
            checker.check_root([sympy.Eq(f, 1 + 2 * x * named * f)])


@pytest.mark.parametrize("reverse", [False, True])
def test_pump_keeps_constant_for_branch_selection(reverse):
    x = sympy.Symbol("x")
    f, g = (sympy.Function(name)(x) for name in ("F", "G"))
    root, child = Mock(extra_parameters=()), Mock(extra_parameters=())
    root.minimum_size_of_object.return_value = 0
    child.minimum_size_of_object.return_value = 1
    root.get_terms.side_effect = lambda n: Counter({(): 1})
    classes = [child, root] if reverse else [root, child]
    spec = Mock(root=root, rules_dict=dict.fromkeys(classes))
    spec.get_function.side_effect = {root: f, child: g}.__getitem__
    checker = EquationChecker(spec, length=5)
    checker.check_root([sympy.Eq(g, x * f), sympy.Eq(f**2, (1 - x) ** -2)])
    with pytest.raises(SanityCheckFailure, match="size 1"):
        checker.check_root([sympy.Eq(g, x * f), sympy.Eq(f**2, (1 - 2 * x) ** -2)])
    child.get_terms.assert_not_called()


@pytest.mark.parametrize("args", [(), (sympy.Symbol("x"), 1), sympy.symbols("x u")])
def test_wrong_function_arity(args):
    x = sympy.Symbol("x")
    f = sympy.Function("F")
    root = Mock(extra_parameters=())
    spec = Mock(root=root, rules_dict={root: None})
    spec.get_function.return_value = f(x)
    equation = sympy.Eq(f(x), f(*args))
    checker = EquationChecker(spec, length=2)
    root.get_terms.side_effect = lambda n: Counter({(): 1})
    with pytest.raises(SanityCheckFailure, match="Wrong number of arguments"):
        checker.check(equation)
    with pytest.raises(SanityCheckFailure, match="Wrong number of arguments"):
        checker.check_root([equation])


def ordinary_checker(length, *classes):
    """Build a small specification with independent reference counts for its root."""
    functions = {}
    for name, counts in classes:
        cls = Mock(extra_parameters=())
        cls.minimum_size_of_object.return_value = 0
        if counts is not None:
            cls.get_terms.side_effect = lambda n, counts=counts: Counter(
                {(): counts(n)}
            )
        else:
            cls.get_terms.side_effect = AssertionError("Unexpected call to get_terms")
        functions[cls] = sympy.Function(name)(sympy.Symbol("x"))
    root = next(iter(functions))
    spec = Mock(root=root, rules_dict=dict.fromkeys(functions))
    spec.get_function.side_effect = functions.__getitem__
    return EquationChecker(spec, length), tuple(functions.values())


def test_root_rejects_zero_denominator_on_selected_branch():
    checker, (f, g) = ordinary_checker(5, ("F", lambda n: int(n == 0)), ("G", None))
    rows = [sympy.Eq(f, (g - 1) / (f - 1)), sympy.Eq(g, 1)]
    with pytest.raises(SanityCheckFailure, match="denominator"):
        checker.check_root(rows)
    valid, _ = ordinary_checker(5, ("F", lambda n: 0), ("G", None))
    valid.check_root(rows)


def test_root_allows_denominator_of_positive_valuation():
    x = sympy.Symbol("x")
    checker, (f, g) = ordinary_checker(3, ("F", lambda n: 1), ("G", None))
    checker.check_root([sympy.Eq(f, x / (g - 1)), sympy.Eq(g, 1 + x * (1 - x))])
    checker.check_root([sympy.Eq(f / x, 1 / (x * (1 - x)))])
    list(checker.functions.values())[1].get_terms.assert_not_called()


def test_root_checks_denominator_even_if_terms_cancel():
    def unit(n):
        return int(n == 0)

    checker, (f, g) = ordinary_checker(3, ("F", unit), ("G", unit))
    eq = sympy.Eq(f + 1 / (g - 1), 1 + 1 / (g - 1))
    with pytest.raises(NotImplementedError, match="denominator"):
        checker.check(eq)
    with pytest.raises(SanityCheckFailure, match="Zero denominator"):
        checker.check_root([eq, sympy.Eq(g, 1)])
    pole = 1 / (g - sympy.Symbol("undeclared"))
    eq = sympy.Eq(f + pole, 1 + pole)
    with pytest.raises(NotImplementedError, match="Unknown symbols"):
        checker.check_root([eq, sympy.Eq(g, 1)])


def test_delayed_root_uses_only_needed_orders():
    x = sympy.Symbol("x")
    checker, (f, g) = ordinary_checker(5, ("F", lambda n: 1), ("G", None))
    equations = [sympy.Eq(g, 1 + x**8 * f), sympy.Eq(g, 1 + x**8 / (1 - x))]
    with pytest.raises(NotImplementedError, match="size 0"):
        checker.check_root(equations, max_lookahead=1)
    root, child = checker.functions.values()
    # Record the actual orders so a slowdown on already-resolved systems is visible.
    with patch.object(
        checker, "_unknown_coefficient", wraps=checker._unknown_coefficient
    ) as coefficients:
        checker.check_root(equations)
        assert max(call.args[1] for call in coefficients.call_args_list) == 13
        coefficients.reset_mock()
        checker.check_root([sympy.Eq(f, 1 / (1 - x)), sympy.Eq(g, f)])
        assert max(call.args[1] for call in coefficients.call_args_list) == 5
    assert max(c.args[0] for c in root.get_terms.call_args_list) == 5
    child.get_terms.assert_not_called()
    with pytest.raises(SanityCheckFailure, match="size 5"):
        checker.check_root([equations[0], sympy.Eq(g, 1 + x**8 / (1 - x) + x**13)])


def test_root_waits_for_denominator_witness():
    x = sympy.Symbol("x")
    checker, (f, g) = ordinary_checker(3, ("F", lambda n: int(n == 0)), ("G", None))
    equation = sympy.Eq(f + 1 / (g - 1), 1 + 1 / (g - 1))
    with pytest.raises(SanityCheckFailure, match="certify a nonzero denominator"):
        checker.check_root([equation, sympy.Eq(g, 1 + x**8)], max_lookahead=4)
    checker.check_root([equation, sympy.Eq(g, 1 + x**8)], max_lookahead=5)
    with pytest.raises(SanityCheckFailure, match="certify a nonzero denominator"):
        checker.check_root([equation], max_lookahead=1)
    list(checker.functions.values())[1].get_terms.assert_not_called()


def test_unresolved_root_stops_at_configured_limit():
    checker, (f, g) = ordinary_checker(2, ("F", lambda n: 1), ("G", None))
    with patch.object(
        checker, "_solve_coefficients", wraps=checker._solve_coefficients
    ) as solve:
        with pytest.raises(NotImplementedError, match="size 0.*lookahead of 3"):
            checker.check_root([sympy.Eq(f, g)], max_lookahead=3)
        assert solve.call_count == 6  # initial degrees 0..2, then three extra orders
    with pytest.raises(ValueError, match="max_lookahead"):
        checker.check_root([], max_lookahead=-1)


def test_shifted_quotient_uses_each_factors_order():
    # F = P / (Q**2 * R) with orders 2, 2 and 3 in the denominator.
    x = sympy.Symbol("x")
    checker, (f, p, q, r) = ordinary_checker(
        4,
        ("F", lambda n: 1),
        ("P", lambda n: int(n >= 7)),
        ("Q", lambda n: int(n == 2)),
        ("R", lambda n: int(n == 3)),
    )
    factors = ((q, 2), (q, 2), (r, 3))
    eq = sympy.Eq(f, p / (q**2 * r))
    checker.check(eq, divisor_factors=iter(factors))
    for cls, last_size in zip(checker.functions.values(), (4, 11, 6, 7), strict=True):
        assert [call.args[0] for call in cls.get_terms.call_args_list] == list(
            range(last_size + 1)
        )
    # A shift is a precision hint. It cannot make a wrong or undefined equation pass.
    with pytest.raises(SanityCheckFailure, match="size 4"):
        checker.check(sympy.Eq(f, eq.rhs + x**4), divisor_factors=factors)
    with pytest.raises(NotImplementedError, match="denominator"):
        checker.check(sympy.Eq(f, p / (q - x**2)), divisor_factors=factors)


def test_shift_cannot_certify_an_empty_divisor():
    checker, (f, p, q) = ordinary_checker(
        2, ("F", lambda n: 1), ("P", lambda n: 0), ("Q", lambda n: 0)
    )
    with pytest.raises(NotImplementedError, match="denominator"):
        checker.check(sympy.Eq(f, p / q), divisor_factors=((q, 6),))
