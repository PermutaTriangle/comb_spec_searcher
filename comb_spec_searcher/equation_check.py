"""Check a generating-function equation against independently enumerated terms."""

import itertools
from functools import partial
from operator import index
from typing import TYPE_CHECKING

import sympy
from sympy.core.function import AppliedUndef
from sympy.solvers.solveset import NonlinearError

from .exception import SanityCheckFailure
from .sanity_check import EnumeratedTerms

if TYPE_CHECKING:
    from .specification import CombinatorialSpecification


class EquationChecker:
    """Check individual equations and recover the root series of a specification."""

    DEFAULT_LOOKAHEAD = 16

    def __init__(
        self,
        spec: "CombinatorialSpecification",
        length: int = 5,
        *,
        terms: EnumeratedTerms | None = None,
    ):
        if length < 0:
            raise ValueError("length must be nonnegative")
        self.length = length
        self.x = sympy.Symbol("x")
        self.root = spec.root
        self.functions = {spec.get_function(cls): cls for cls in spec.rules_dict}
        self.classes = {f.func: cls for f, cls in self.functions.items()}
        self.symbols = {self.x}.union(*(f.free_symbols for f in self.functions))
        self.terms = EnumeratedTerms() if terms is None else terms
        self.series: dict = {}

    def _class_for_call(self, call):
        cls = self.classes.get(call.func)
        if cls is None:
            cls = self.root.from_genf_name(call.func.__name__)
            if cls is None:
                raise NotImplementedError(f"No class terms for {call.func}")
            self.classes[call.func] = cls
        if len(call.args) != 1 + len(cls.extra_parameters):
            raise SanityCheckFailure(f"Wrong number of arguments in {call}")
        size, *markers = call.args
        if not size.is_polynomial(self.x) or size.subs(self.x, 0) != 0:
            raise NotImplementedError(f"Unsupported size argument in {call}")
        if any(not mark.is_polynomial(self.x) for mark in markers):
            raise NotImplementedError(f"Unsupported marker argument in {call}")
        for marker, parameter in zip(markers, cls.extra_parameters):
            if marker.has(self.x) and cls.get_minimum_value(parameter) < 0:
                raise NotImplementedError(f"Negative powers of a size marker in {call}")
        return cls

    def _expand_call(self, call, degree):
        key = (call, degree)
        if key in self.series:
            return self.series[key]
        cls = self._class_for_call(call)
        size, *markers = call.args
        total = sympy.S.Zero
        for n in range(degree + 1):
            for powers, count in self.terms[cls, n].items():
                total += (
                    count
                    * size**n
                    * sympy.prod(m**k for m, k in zip(markers, powers, strict=True))
                )
        self.series[key] = total
        return total

    def _polynomial(self, expr, degree):
        calls = expr.atoms(AppliedUndef)
        substitutions = {call: self._expand_call(call, degree) for call in calls}
        value = expr.xreplace(substitutions)
        poly = value.as_poly(self.x, domain="EX")
        if poly is None:
            series = value.series(self.x, 0, degree + 1)
            poly = series.removeO().as_poly(self.x, domain="EX")
        if poly is None or poly.as_expr().has(
            sympy.nan, sympy.zoo, sympy.oo, -sympy.oo
        ):
            raise NotImplementedError(f"No ordinary series for {value}")
        return poly

    def check(self, equation, *, divisor_factors=()) -> None:
        """Compare an equation with independently enumerated class terms.

        A quotient rule can supply (denominator function, minimum size) pairs,
        including repeated factors. Raise SanityCheckFailure on a mismatch
        and NotImplementedError if the equation cannot be checked.
        """
        if equation == sympy.true:
            return
        if equation == sympy.false:
            raise SanityCheckFailure("The equation simplifies to False")
        numerator, denominator = self._fraction(equation)

        divisor_factors = tuple(divisor_factors)
        shift = sum(size for _, size in divisor_factors)
        if shift and self._check_shifted_quotient(equation, divisor_factors, shift):
            return

        valuation, leading = self._denominator_order(denominator, equation, shift)
        for condition in self._denominator_conditions(equation, denominator):
            if condition != denominator:
                self._denominator_order(condition, equation, shift)
        # Division by x**valuation consumes that many terms of the numerator.
        if (
            shift
            and valuation
            and equation.lhs in self.functions
            and not equation.rhs.has(equation.lhs)
        ):
            # Clearing the denominator multiplies the left side by a series of
            # order valuation. Its coefficients past length cannot contribute.
            numerator = numerator.xreplace(
                {equation.lhs: self._expand_call(equation.lhs, self.length)}
            )
        poly = self._polynomial(numerator, self.length + valuation)
        self._check_residual(equation, poly, valuation, leading)

    def _check_shifted_quotient(self, equation, factors, shift):
        """Check the emitted quotient using the precision needed for each factor."""
        parent, divisor = equation.rhs.as_numer_denom()
        if (
            equation.lhs not in self.functions
            or parent not in self.functions
            or divisor != sympy.prod(f for f, _ in factors)
            or equation.rhs != parent / divisor
        ):
            return False
        # Verify each supplied order against independent class terms. The
        # other factors supply the remaining powers of x in the product.
        product = self._expand_call(equation.lhs, self.length)
        leading = sympy.S.One
        for function, size in factors:
            series = self._expand_call(function, size + self.length)
            poly = series.as_poly(self.x)
            if poly.is_zero or poly.terms()[-1][0] != (size,):
                return False
            leading *= poly.nth(size)
            product *= series
        residual = product - self._expand_call(parent, self.length + shift)
        self._check_residual(equation, residual.as_poly(self.x), shift, leading)
        return True

    def _check_residual(self, equation, poly, valuation, leading):
        degree = self.length + valuation
        for n in range(degree + 1):
            difference = poly.nth(n)
            if difference != 0 and sympy.simplify(difference) != 0:
                raise SanityCheckFailure(
                    f"Equation {equation} differs at size {n - valuation}: "
                    f"lhs - rhs = {difference / leading}"
                )

    def _denominator_order(self, denominator, equation, shift):
        degree = max(self.length, shift)
        divisor = self._polynomial(denominator, degree)
        if divisor.is_zero:
            raise NotImplementedError(f"Unresolved denominator in {equation}")
        (valuation,), leading = divisor.terms()[-1]
        if valuation > degree and denominator.has(AppliedUndef):
            raise NotImplementedError(f"Unresolved denominator in {equation}")
        return valuation, leading

    def _fraction(self, equation):
        expr = equation.lhs - equation.rhs
        calls = expr.atoms(AppliedUndef)
        unknown = equation.free_symbols - self.symbols
        if unknown:
            # An unexpected marker can also reveal a malformed function call.
            for call in equation.atoms(AppliedUndef):
                if call.free_symbols & unknown:
                    self._class_for_call(call)
            raise NotImplementedError(f"Unknown symbols: {unknown}")
        numerator, denominator = expr, sympy.S.One
        if not expr.is_polynomial(self.x, *calls):
            numerator, denominator = sympy.together(expr).as_numer_denom()
            for part in (numerator, denominator):
                if calls and not part.is_polynomial(*calls):
                    raise NotImplementedError(f"Nonpolynomial function calls in {part}")
                # The function coefficients must be regular at the origin.
                coefficients = part.as_poly(*calls).coeffs() if calls else [part]
                if any(c.subs(self.x, 0).is_finite is False for c in coefficients):
                    raise NotImplementedError(f"Singular coefficient in {part}")

        return numerator, denominator

    @staticmethod
    def _unknown_coefficient(comb_class, n, unknowns):
        terms = []
        choices = (
            comb_class.possible_parameters(n) if comb_class.extra_parameters else [{}]
        )
        for parameters in choices:
            variable = sympy.Dummy()
            powers = tuple(parameters[k] for k in comb_class.extra_parameters)
            unknowns[variable] = (comb_class, n, powers)
            terms.append(
                variable
                * sympy.prod(sympy.Symbol(k) ** v for k, v in parameters.items())
            )
        return sympy.Add(*terms)

    def _coefficient_equations(self, expr, substitutions, markers, degree, named_calls):
        residual = expr.xreplace(substitutions).expand()
        order = residual.getO()
        if order is not None:
            degree = int(order.getn()) - 1
        if degree < 0:
            return
        poly = self._polynomial(residual.removeO().xreplace(named_calls), degree)
        for (n,), coefficient in poly.terms():
            if n > degree or coefficient == 0:
                continue
            if not markers:
                yield coefficient
                continue
            poly_in_markers = coefficient.as_poly(*markers, domain="EX")
            if poly_in_markers is None:
                numerator, _ = sympy.together(coefficient).as_numer_denom()
                poly_in_markers = numerator.as_poly(*markers, domain="EX")
            if poly_in_markers is None:
                raise NotImplementedError(
                    f"Nonpolynomial marker coefficient: {coefficient}"
                )
            yield from poly_in_markers.coeffs()

    def _denominator_conditions(self, equation, denominator):
        """Retain the domains of both sides, even if subtracting cancels a pole."""
        conditions = {denominator}
        for power in equation.atoms(sympy.Pow):
            if (
                power.exp.is_negative
                and power.base not in self.symbols
                and not power.base.is_number
            ):
                base, _ = sympy.together(power.base).as_numer_denom()
                conditions.add(base)
        conditions.discard(sympy.S.One)
        for condition in conditions:
            if not condition.has(AppliedUndef) and condition.is_polynomial(
                *self.symbols
            ):
                # A nonzero polynomial in the formal variables needs no pumping,
                # even when its constant term vanishes (e.g. division by x).
                if any(
                    c.is_zero is False
                    for c in condition.as_poly(*self.symbols).coeffs()
                ):
                    continue
            yield condition

    def _root_constraints(self, equations):
        residuals = []
        denominators = set()
        for eq in equations:
            if eq == sympy.false:
                raise SanityCheckFailure("The equation simplifies to False")
            if eq != sympy.true:
                numerator, denominator = self._fraction(eq)
                residuals.append(numerator)
                denominators.update(self._denominator_conditions(eq, denominator))
        for denominator in denominators:
            if (
                denominator.is_zero
                or denominator in residuals
                or -denominator in residuals
            ):
                raise SanityCheckFailure(
                    f"Zero denominator in root system: {denominator}"
                )
        return residuals, denominators

    def check_root(self, equations, *, max_lookahead: int = DEFAULT_LOOKAHEAD) -> None:
        """Recover and compare the root series, including its markers.

        Named classes supply external terms. A size-zero count may select the
        branch of an algebraic equation. On a stall, try up to max_lookahead
        additional orders for the next root coefficient or denominator witness.
        """
        max_lookahead = index(max_lookahead)
        if max_lookahead < 0:
            raise ValueError("max_lookahead must be nonnegative")
        root = next(f for f, cls in self.functions.items() if cls == self.root)
        residuals, denominators = self._root_constraints(equations)
        previous = None
        deadline = max_lookahead
        for step, (actual, unknowns, pending) in enumerate(
            self._root_approximations(root, residuals, denominators)
        ):
            missing = next(
                (
                    n
                    for n in range(self.length + 1)
                    if actual.nth(n).free_symbols.intersection(unknowns)
                ),
                None,
            )
            if missing is None and not pending:
                break
            if (
                step == 0
                and missing is not None
                and not any(expr.has(root.func) for expr in residuals)
            ):
                raise NotImplementedError(
                    f"Could not determine the root at size {missing}: "
                    "it occurs in no coefficient equation"
                )
            progress = (missing, len(pending))
            if previous != progress:
                deadline = step + max_lookahead
                previous = progress
            if step >= deadline:
                if pending:
                    raise SanityCheckFailure(
                        "Could not certify a nonzero denominator on the pumped branch: "
                        f"{', '.join(map(str, pending))} (lookahead {max_lookahead})"
                    )
                raise NotImplementedError(
                    f"Could not determine the root at size {missing} "
                    f"within the lookahead of {max_lookahead} orders"
                )
        expected = self._expand_call(root, self.length).as_poly(self.x)
        for n in range(self.length + 1):
            if sympy.simplify(actual.nth(n) - expected.nth(n)) != 0:
                raise SanityCheckFailure(
                    f"Pumped root differs at size {n}: equations give {actual.nth(n)}, "
                    f"enumeration gives {expected.nth(n)}"
                )

    def _classify_calls(self, residuals):
        """Identify internal series and assign a placeholder to each named call."""
        functions = {f.func: f for f in self.functions}
        internal = {}
        named = {}
        for call in {call for expr in residuals for call in expr.atoms(AppliedUndef)}:
            self._class_for_call(call)
            if call.func in functions:
                internal[call] = functions[call.func]
            else:
                named[call] = sympy.Dummy()
        return internal, named

    @staticmethod
    def _record_denominator_witnesses(pending, coefficients, values, unknowns):
        """One determined nonzero coefficient certifies a denominator on this branch."""
        for denominator, expr in tuple(pending.items()):
            for coefficient in coefficients(expr, markers=()):
                value = coefficient.xreplace(values)
                if not value.free_symbols.intersection(unknowns) and (
                    value.is_zero is False or value.equals(0) is False
                ):
                    del pending[denominator]
                    break

    def _minimum_degrees(self):
        minimum = {}
        for f, cls in self.functions.items():
            try:
                minimum[f] = cls.minimum_size_of_object()
            except NotImplementedError:
                minimum[f] = 0
        return minimum

    def _root_approximations(self, root, residuals, denominators):
        internal, named = self._classify_calls(itertools.chain(residuals, denominators))
        pending = {d: d.xreplace(named) for d in denominators}
        # Named ordinary series have nonnegative order. Treat them as bounded
        # coefficients while SymPy propagates the unknown internal series tails.
        if named:
            residuals = [expr.xreplace(named) for expr in residuals]
        named_calls = {symbol: call for call, symbol in named.items()}
        markers = sorted(self.symbols - {self.x}, key=str)
        prefix = dict.fromkeys(self.functions, sympy.S.Zero)
        minimum = self._minimum_degrees()

        # Classes can start in different degrees, as in H(x) = x * G(x).
        unknowns: dict = {}
        for step in itertools.count():
            degree = {f: m + step for f, m in minimum.items()}
            trial = {
                f: prefix[f]
                + self._unknown_coefficient(cls, degree[f], unknowns)
                * self.x ** degree[f]
                for f, cls in self.functions.items()
            }
            # Keep the unknown tail when a substitution or product shifts the size.
            substitutions = {
                call: trial[f].xreplace(dict(zip(f.args, call.args, strict=True)))
                + sympy.O(call.args[0] ** (degree[f] + 1), self.x)
                for call, f in internal.items()
            }
            coefficients = partial(
                self._coefficient_equations,
                substitutions=substitutions,
                degree=max(degree.values()),
                named_calls=named_calls,
            )
            constraints = [
                coefficient
                for expr in residuals
                for coefficient in coefficients(expr, markers=markers)
            ]
            values = self._solve_coefficients(constraints, unknowns)
            prefix = {f: series.xreplace(values) for f, series in trial.items()}
            unknowns = {u: term for u, term in unknowns.items() if u not in values}
            if degree[root] >= self.length:
                if pending:
                    self._record_denominator_witnesses(
                        pending, coefficients, values, unknowns
                    )
                yield prefix[root].as_poly(self.x), unknowns, pending

    @staticmethod
    def _isolate_coefficient(constraints, unknowns):
        """A nonlinear relation can still be linear in one coefficient."""
        for constraint in constraints:
            for variable in constraint.free_symbols.intersection(unknowns):
                slope = constraint.diff(variable)
                if slope.is_number and slope.is_zero is False:
                    return {variable: -constraint.xreplace({variable: 0}) / slope}
        return {}

    def _solve_coefficients(self, constraints, unknowns):
        """Solve linear constraints, then substitute their solutions into products."""
        result: dict = {}
        while constraints:
            linear, nonlinear = [], []
            for c in constraints:
                local = c.free_symbols & unknowns.keys()
                if not local:
                    if c != 0 and sympy.simplify(c) != 0:
                        raise SanityCheckFailure("Inconsistent equation coefficients")
                else:
                    try:
                        sympy.linear_eq_to_matrix([c], list(local))
                    except NonlinearError:
                        nonlinear.append(c)
                    else:
                        linear.append(c)

            values = {}
            if linear:
                variables = sorted(
                    set.union(*(c.free_symbols for c in linear)) & unknowns.keys(),
                    # Pivot on higher degrees first so an algebraic branch
                    # can still be selected from a size-zero count.
                    key=lambda u: (-unknowns[u][1], sympy.default_sort_key(u)),
                )
                solutions = sympy.linsolve(linear, variables)
                if solutions is sympy.EmptySet:
                    raise SanityCheckFailure("Inconsistent equation coefficients")
                (solution,) = solutions
                values = {
                    u: v for u, v in zip(variables, solution, strict=True) if u != v
                }
            if nonlinear and not values:
                values = self._isolate_coefficient(nonlinear, unknowns)
            if nonlinear and not values:
                # Only size-zero enumeration may select an algebraic branch.
                for u in (
                    set.union(*(c.free_symbols for c in nonlinear)) & unknowns.keys()
                ):
                    cls, n, powers = unknowns[u]
                    if n == 0:
                        values[u] = sympy.Integer(self.terms[cls, n].get(powers, 0))
                if not values:
                    raise NotImplementedError("Unresolved nonlinear coefficient system")
            result = {u: v.xreplace(values) for u, v in result.items()}
            result.update(values)
            constraints = [c.xreplace(values).expand() for c in nonlinear]
        return result
