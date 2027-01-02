"""
A combinatorial specification is a set rules of the form a -> b1, ..., bk
where each of the bi appear exactly once on the left hand side of some rule.
"""

import sys
from copy import copy
from functools import reduce
from operator import mul
from typing import (
    Any,
    Callable,
    Dict,
    Generic,
    Iterable,
    Iterator,
    List,
    NamedTuple,
    Optional,
    Set,
    Tuple,
    Union,
)

import sympy
from logzero import logger
from sympy import Eq, Expr, Function, Number, solve, var
from sympy.core.function import AppliedUndef

from comb_spec_searcher.class_queue import DefaultQueue
from comb_spec_searcher.exception import SpecificationNotFound
from comb_spec_searcher.typing import (
    CombinatorialClassType,
    CombinatorialObjectType,
    Objects,
    Terms,
)

from .combinatorial_class import CombinatorialClass, CombinatorialObject
from .equation_check import EquationChecker
from .exception import (
    IncorrectGeneratingFunctionError,
    InvalidOperationError,
    TaylorExpansionError,
)
from .isomorphism import Bijection, Isomorphism
from .specification_drawer import SpecificationDrawer
from .strategies import (
    EmptyStrategy,
    EquivalencePathRule,
    Rule,
    StrategyPack,
    VerificationRule,
    VerificationStrategy,
)
from .strategies.rule import AbstractRule
from .utils import (
    RecursionLimit,
    maple_equations,
    pretty_print_equations,
    taylor_expand,
)

__all__ = ("CombinatorialSpecification", "Derivation")


# A class and an object of it; and what chooses the images of an object under a
# rule that cannot map it forward (CombinatorialSpecification.derivation)
DerivationKey = Tuple[CombinatorialClassType, CombinatorialObjectType]
ImagesChooser = Callable[
    [Rule, CombinatorialObjectType], Tuple[Optional[CombinatorialObjectType], ...]
]


class Derivation(NamedTuple):
    """
    The derivation of an object of a combinatorial class in a specification:
    the rule that the specification applies to the class, and the derivations
    of the objects that the rule's forward map sends the object to, or that
    choose_images chooses (CombinatorialSpecification.derivation).

    The children line up with the rule's children: the entry at an index is the
    derivation in the rule's child at that index, or None if the object maps to
    nothing there. A derivation ends at a verification rule. Its children, if
    it names any, as a verification relying on another class can, get None.

    Each node keeps its object: for a rule that is not bijective, such as a
    fusion, the children's objects need not determine it.
    """

    comb_class: CombinatorialClass
    rule: AbstractRule
    obj: CombinatorialObject
    children: Tuple[Optional["Derivation"], ...]


# Random sampling descends through the rules, a few frames deep for each rule it
# passes, and passes no rule twice without the size it samples dropping.
SAMPLING_FRAMES_PER_RULE = 3


def _unknowns_in(expression: Expr) -> Set[str]:
    """Return what no expansion can check in the expression.

    That is its symbols but x, and its functions that sympy does not define, such as
    the placeholder NOTIMPLEMENTED of a rule with no equation.

    Examples:
        >>> x, named = sympy.Symbol("x"), sympy.Symbol("F_named(x)")
        >>> placeholder = sympy.Function("NOTIMPLEMENTED")(x)
        >>> sorted(_unknowns_in(named / (1 - x) + placeholder))
        ['F_named(x)', 'NOTIMPLEMENTED(x)']
        >>> _unknowns_in(1 / (1 - x))
        set()
    """
    symbols_but_x = {
        str(symbol) for symbol in expression.free_symbols if symbol.name != "x"
    }
    undefined_functions = {str(function) for function in expression.atoms(AppliedUndef)}
    return symbols_but_x | undefined_functions


class CombinatorialSpecification(
    Generic[CombinatorialClassType, CombinatorialObjectType]
):
    """
    A combinatorial specification is a set rules of the form a -> b1, ..., bk
    where each of the bi appear exactly once on the left hand side of some
    rule.
    """

    def __init__(
        self,
        root: CombinatorialClassType,
        rules: Iterable[AbstractRule[CombinatorialClassType, CombinatorialObjectType]],
        group_equiv: bool = True,
    ):
        self.root = root
        self.rules_dict = {rule.comb_class: rule for rule in rules}
        self._class_to_label: Dict[CombinatorialClassType, int] = {}
        self._label_to_class: Dict[int, CombinatorialClassType] = {}
        if group_equiv:
            self._group_equiv_in_path()
        self._set_subrules()
        self._enforce_labels()

    def _enforce_labels(self) -> None:
        """
        Traverses the spec in a DFS order from the root and calls self.get_label on
        each to assign labels to each node.
        """
        done = set()
        todo = [self.root]

        while todo:
            class_to_process = todo.pop()
            self.get_label(class_to_process)
            done.add(class_to_process)
            children = self.rules_dict[class_to_process].children
            todo.extend([child for child in children[::-1] if child not in done])

    def _set_subrules(self) -> None:
        """Tells the subrules which children's recurrence methods it should use."""
        for rule in list(self):  # list as we lazily assign empty rules
            rule.set_subrecs(self.get_rule)

    def _group_equiv_in_path(self) -> None:
        """
        Group chain of equivalence rules of the specification into equivalence paths.
        """
        self._ungroup_equiv_path()
        not_hidden_classes = {self.root}
        for rule in self:
            if rule.is_equivalence():
                continue
            not_hidden_classes.add(rule.comb_class)
            not_hidden_classes.update(rule.children)
        # Creating paths
        comb_class_stack = [self.root]
        visited: Set[CombinatorialClassType] = set()
        path_rules: List[Rule] = []
        eqv_path_rules: Dict[CombinatorialClassType, EquivalencePathRule] = {}
        while comb_class_stack:
            if path_rules and path_rules[-1].children[0] in not_hidden_classes:
                new_rule: EquivalencePathRule = EquivalencePathRule(path_rules)
                eqv_path_rules[new_rule.comb_class] = new_rule
                path_rules.clear()
            comb_class = comb_class_stack.pop()
            if comb_class in not_hidden_classes and comb_class in visited:
                continue
            visited.add(comb_class)
            rule = self.get_rule(comb_class)
            comb_class_stack.extend(rule.children)
            if rule.is_equivalence() and not isinstance(rule, EquivalencePathRule):
                assert isinstance(rule, Rule)
                assert not path_rules or path_rules[-1].children[0] == rule.comb_class
                path_rules.append(rule)
        # Clearing the equivalences and replacing by paths
        self.rules_dict = {
            comb_class: rule
            for comb_class, rule in self.rules_dict.items()
            if comb_class in not_hidden_classes
        }
        self.rules_dict.update(eqv_path_rules)
        assert self._is_valid_spec()

    def _ungroup_equiv_path(self) -> None:
        """
        Remove the equiv path and replacing only with normal rules.
        """
        new_rules: Dict[CombinatorialClassType, Rule] = {}
        for rule in self:
            if not isinstance(rule, EquivalencePathRule):
                continue
            for r in rule.rules:
                new_rules[r.comb_class] = r
        self.rules_dict.update(new_rules)

    def expand_verified(
        self,
    ) -> "CombinatorialSpecification[CombinatorialClassType, CombinatorialObjectType]":
        """
        Will expand all verified classes with respect to the strategy packs
        given by the VerificationStrategies.
        """
        new_spec = self
        while True:
            try:
                class_to_expand = next(new_spec.unexpanded_verified_classes())
            except StopIteration:
                return new_spec
            rule = new_spec.rules_dict[class_to_expand]
            assert isinstance(rule, VerificationRule)
            pack = rule.pack()
            classes_to_expand = set()
            for cc in new_spec.unexpanded_verified_classes():
                other_rule = new_spec.rules_dict[cc]
                if isinstance(other_rule, VerificationRule):
                    if rule.pack() == other_rule.pack():
                        classes_to_expand.add(cc)
            try:
                logger.info(
                    "Expanding with %s on \n%s\nand %s other classes",
                    pack.name,
                    class_to_expand,
                    len(classes_to_expand) - 1,
                )
                new_spec = new_spec.expand_comb_classes(
                    classes_to_expand,
                    pack,
                    reverse=False,
                    continue_expanding_verified=False,
                )
            except SpecificationNotFound:
                logger.info("Specification NOT detected. Allowing reverse rules")
                new_spec = new_spec.expand_comb_classes(
                    classes_to_expand,
                    pack,
                    reverse=True,
                    continue_expanding_verified=True,
                )

    def unexpanded_verified_classes(self) -> Iterator[CombinatorialClassType]:
        """
        Returns the verified classes so you can determine which classes still
        need to be expanded.
        """
        for comb_class, rule in self.rules_dict.items():
            if isinstance(rule, VerificationRule):
                try:
                    rule.pack()
                except InvalidOperationError:
                    continue
                yield comb_class

    def expand_comb_class(
        self,
        comb_class: Union[int, CombinatorialClassType],
        pack: StrategyPack,
        reverse: bool,
        continue_expanding_verified: bool,
        max_expansion_time: Optional[float] = None,
    ) -> "CombinatorialSpecification[CombinatorialClassType, CombinatorialObjectType]":
        return self.expand_comb_classes(
            [comb_class], pack, reverse, continue_expanding_verified, max_expansion_time
        )

    def expand_comb_classes(
        self,
        comb_classes: Iterable[Union[int, CombinatorialClassType]],
        pack: StrategyPack,
        reverse: bool,
        continue_expanding_verified: bool,
        max_expansion_time: Optional[float] = None,
    ) -> "CombinatorialSpecification[CombinatorialClassType, CombinatorialObjectType]":
        """
        Will try to expand a particular class with respect to the given strategy pack.

        If reverse is set to True, will allow to use reverse rule in the expansion.

        If continue continue_expanding_verified is set to True then the css will keep
        working on verified classes when performing the search.
        """
        # pylint: disable=import-outside-toplevel
        from .comb_spec_searcher import CombinatorialSpecificationSearcher
        from .rule_db import RuleDBForest

        classes_to_expand: set[CombinatorialClassType] = set(
            (self.get_comb_class(cc) if isinstance(cc, int) else cc)
            for cc in comb_classes
        )
        spec_rules: List[AbstractRule] = []
        for cc, rule in self.rules_dict.items():
            if isinstance(rule, VerificationRule) and cc in classes_to_expand:
                continue
            if isinstance(rule, EquivalencePathRule):
                spec_rules.extend(map(copy, rule.rules))
            else:
                spec_rules.append(copy(rule))

        ruledb = RuleDBForest(reverse=False, rule_cache=spec_rules)
        css = CombinatorialSpecificationSearcher(
            self.root,
            pack,
            ruledb=ruledb,
            debug=False,
            expand_verified=continue_expanding_verified,
            # The search never meets the classes of these rules, so invariants would
            # not show that a class is an image of one of them
            every_symmetric_image=True,
        )
        # Set before the rules are added, as their empty classes are stopped in it
        css.classqueue = DefaultQueue(css.strategy_pack)
        for rule in spec_rules:
            ruledb.add(
                css.classdb.get_label(rule.comb_class),
                tuple(map(css.classdb.get_label, rule.children)),
                rule,
            )
        ruledb.reverse = reverse
        for comb_class in classes_to_expand:
            label_to_expand = css.classdb.get_label(comb_class)
            css.classqueue.add(label_to_expand)
            css.try_verify(comb_class, label_to_expand)
        logger.info(css.run_information())
        try:
            # pylint: disable=protected-access
            new_spec_rules = css._auto_search_rules(
                max_expansion_time=max_expansion_time
            )
        except SpecificationNotFound as e:
            raise SpecificationNotFound("Expansion unsuccessful") from e
        new_spec = CombinatorialSpecification(self.root, new_spec_rules)
        return new_spec

    def _is_valid_spec(self) -> bool:
        """Checks that each class is on a left hand side."""
        comb_classes = set()
        for rule in self:
            comb_classes.add(rule.comb_class)
            comb_classes.update(rule.children)
        return self.root in comb_classes and all(
            c in self.rules_dict or c.is_empty() for c in comb_classes
        )

    def get_rule(
        self, comb_class: Union[int, CombinatorialClassType]
    ) -> AbstractRule[CombinatorialClassType, CombinatorialObjectType]:
        """Return the rule with comb class on the left."""
        if isinstance(comb_class, int):
            comb_class = self.get_comb_class(comb_class)
        if comb_class not in self.rules_dict:
            assert (
                comb_class.is_empty()
            ), f"rule not in the spec and not empty\n{comb_class}"
            empty_strat: EmptyStrategy[
                CombinatorialClassType, CombinatorialObjectType
            ] = EmptyStrategy()
            self.rules_dict[comb_class] = empty_strat(comb_class)
        return self.rules_dict[comb_class]

    def comb_classes(self) -> Set[CombinatorialClassType]:
        """
        Return a set containing all the combinatorial classes of the specification.
        """
        res: Set[CombinatorialClassType] = set()
        for rule in self:
            res.update(rule.children)
            res.add(rule.comb_class)
            if isinstance(rule, EquivalencePathRule):
                for parent, _ in rule.eqv_path_rules():
                    res.add(parent)
        return res

    @property
    def root_rule(
        self,
    ) -> AbstractRule[CombinatorialClassType, CombinatorialObjectType]:
        """Return the rule of the root comb class."""
        return self.rules_dict[self.root]

    def get_label(self, comb_class: CombinatorialClassType) -> int:
        """Return a unique label for the comb class."""
        res = self._class_to_label.get(comb_class)
        if res is None:
            res = len(self._class_to_label)
            self._class_to_label[comb_class] = res
            self._label_to_class[res] = comb_class
        return res

    def get_comb_class(self, label: int) -> CombinatorialClassType:
        """Return the comb class associated to the unique label."""
        try:
            comb_class = self._label_to_class[label]
        except KeyError as e:
            raise InvalidOperationError(
                f"The label {label} does not correspond to a tiling"
                " in the specification."
            ) from e
        return comb_class

    def get_function(self, comb_class: CombinatorialClassType) -> Any:
        """
        Return a sympy function for the comb class, using the label it is
        assigned.
        """
        return comb_class.get_function(self.get_label)

    def get_equations(self) -> Iterator[Eq]:
        """
        Yield all equations on the (ordinary) generating function that the
        rules of the specification imply.
        """
        for _, equation in self.get_equations_with_labels():
            yield equation

    def get_equations_with_labels(self) -> Iterator[tuple[int, Eq]]:
        """Yield each equation with the label of the rule that produced it."""
        funcs: Dict[CombinatorialClass, Function] = {
            comb_class: self.get_function(comb_class)
            for comb_class, rule in self.rules_dict.items()
            if not isinstance(rule, VerificationRule)
        }
        for _, rule in sorted(
            self.rules_dict.items(), key=lambda x: self.get_label(x[0])
        ):
            try:
                if isinstance(rule, VerificationRule):
                    eq = rule.get_equation(self.get_function, funcs)
                else:
                    eq = rule.get_equation(self.get_function)
                if not isinstance(eq, bool):
                    yield self.get_label(rule.comb_class), eq
            except NotImplementedError as e:
                logger.info(
                    "can't find generating function for the rule %s -> %s. Reason: %s"
                    "The rule was:\n%s",
                    self.get_label(rule.comb_class),
                    tuple(self.get_label(child) for child in rule.children),
                    e,
                    rule,
                )
                x = var("x")
                yield self.get_label(rule.comb_class), Eq(
                    self.get_function(rule.comb_class),
                    sympy.Function("NOTIMPLEMENTED")(x),
                )

    def number_of_cvs(self):
        """Return the number of catalytic variables used."""
        return max(
            len(comb_class.extra_parameters) for comb_class in self.comb_classes()
        )

    def get_initial_conditions(self, check: int = 6) -> List[Expr]:
        """
        Compute the initial conditions of the root class. It will use the
        `count_objects_of_size` method if implemented, else resort to
        the method on the `initial_conditions` method on `CombinatorialClass.
        """
        logger.info("Computing initial conditions")
        try:
            return [
                sum(
                    Number(self.count_objects_of_size(n=n, **parameters))
                    * reduce(mul, [var(k) ** val for k, val in parameters.items()], 1)
                    for parameters in self.root.possible_parameters(n)
                )
                for n in range(check + 1)
            ]
        except NotImplementedError as e:
            logger.info(
                "Reverting to generating objects from root for initial "
                "conditions due to:\nNotImplementedError: %s",
                e,
            )
        return self.root.initial_conditions(check)

    def get_genf(self, check: int = 6) -> Any:
        """Return the generating function of the root class.

        Solve the specification's equations, and return the solution whose expansion
        is the root's counts to size check. Raise NotImplementedError if it cannot be
        found: if the specification has catalytic variables, or if no solution is the
        counts and one holds something no expansion can check, such as the
        placeholder of a rule with no equation or a function named by a symbol, or
        gives the root no value. Otherwise, raise IncorrectGeneratingFunctionError if
        no solution is the counts: if every solution is in x alone and none expands
        to them, none can be expanded, or the equations have none.

        Examples:
            >>> from comb_spec_searcher import CombinatorialSpecificationSearcher
            >>> from example import AvoidingWithPrefix, pack
            >>> words = AvoidingWithPrefix("", ["aa"], ["a", "b"])
            >>> searcher = CombinatorialSpecificationSearcher(words, pack)
            >>> searcher.auto_search().get_genf()
            (-x - 1)/(x**2 + x - 1)
        """
        # TODO: consider what to do if multiple variables.
        eqs = tuple(self.get_equations())
        root_func = self.get_function(self.root)
        logger.info("Computing initial conditions")
        initial_conditions = self.get_initial_conditions(check)
        logger.info(pretty_print_equations(root_func, initial_conditions, eqs))
        if self.number_of_cvs() > 0:
            raise NotImplementedError(
                "Can't compute generating function for a specification with "
                "catalytic variables."
            )
        logger.info("Solving...")
        solutions = solve(
            eqs,
            {
                f
                for eq in eqs
                for f in eq.atoms(Function)
                if self.root.from_genf_name(f.func.__name__) is None
            },
            dict=True,
            cubics=False,
            quartics=False,
            quintics=False,
        )
        unknowns: Set[str] = set()
        root_left_unsolved = False
        for solution in solutions:
            genf = solution.get(root_func)
            if genf is None:
                # A solution that gives the root no value has nothing to check.
                root_left_unsolved = True
                continue
            genf_unknowns = _unknowns_in(genf)
            if genf_unknowns:
                # No expansion can check a solution that holds unknowns.
                unknowns.update(genf_unknowns)
                continue
            logger.info("Checking initial conditions for: %s", genf)
            try:
                expansion = taylor_expand(genf, check)
            except TaylorExpansionError:
                continue
            if expansion == initial_conditions:
                return sympy.simplify(genf)
        reasons: List[str] = []
        if unknowns:
            reasons.append(
                f"the solutions for the root hold {', '.join(sorted(unknowns))}, "
                "which no expansion can check"
            )
        if root_left_unsolved:
            reasons.append(f"a solution gives the root, {root_func}, no value")
        if reasons:
            raise NotImplementedError(
                f"Can't find the generating function, as {', and '.join(reasons)}."
            )
        raise IncorrectGeneratingFunctionError(
            "Failed to compute the generating function for the specification."
        )

    def get_maple_equations(self, check: int = 6) -> str:
        """
        Convert the systems of equations to version that can be copy pasted to maple.
        """
        eqs = tuple(self.get_equations())
        root_func = self.get_function(self.root)
        initial_conditions = self.get_initial_conditions(check)
        maple_eqs = maple_equations(root_func, initial_conditions, eqs)
        return maple_eqs

    def get_pretty_equations(self, check: int = 6) -> str:
        """
        Convert the systems of equations to a more readable format.
        """
        eqs = tuple(self.get_equations())
        root_func = self.get_function(self.root)
        initial_conditions = self.get_initial_conditions(check)
        return pretty_print_equations(root_func, initial_conditions, eqs)

    def count_objects_of_size(self, n: int, **parameters) -> int:
        """
        Return the number of objects with the given parameters.
        Note, 'n' is reserved for the size of the object.
        """
        limit = n * self.number_of_rules()
        with RecursionLimit(limit):
            return self.root_rule.count_objects_of_size(n, **parameters)

    def get_terms(self, n: int) -> Terms:
        """
        Return the terms for given n.
        """
        return self.root_rule.get_terms(n)

    def get_objects(self, n: int) -> Objects:
        """
        Return the objects for given n.
        """
        return self.root_rule.get_objects(n)

    def generate_objects_of_size(
        self, n: int, **parameters
    ) -> Iterator[CombinatorialObjectType]:
        """
        Return the objects with the given parameters.
        Note, 'n' is reserved for the size of the object.
        """
        yield from self.root_rule.generate_objects_of_size(n, **parameters)

    def random_sample_object_of_size(
        self, n: int, **parameters: int
    ) -> CombinatorialObjectType:
        """Return a uniformly random object of size n with the given parameters.

        The object is drawn by the recursive method, which descends through the
        rules, so the recursion limit is raised by a few frames for each rule and size
        while it draws. Raise an InvalidOperationError if the root has no such
        objects.

        Examples:
            >>> from comb_spec_searcher import CombinatorialSpecificationSearcher
            >>> from example import AvoidingWithPrefix, pack
            >>> words = AvoidingWithPrefix("", [], ["a"])
            >>> searcher = CombinatorialSpecificationSearcher(words, pack)
            >>> specification = searcher.auto_search()
            >>> specification.random_sample_object_of_size(5)
            'aaaaa'
            >>> len(specification.random_sample_object_of_size(600))
            600
        """
        limit = (
            sys.getrecursionlimit()
            + SAMPLING_FRAMES_PER_RULE * (n + 1) * self.number_of_rules()
        )
        with RecursionLimit(limit):
            if self.count_objects_of_size(n, **parameters) > 0:
                return self.root_rule.random_sample_object_of_size(n, **parameters)
            raise InvalidOperationError(
                "The root does not contain objects of this size"
            )

    def derivation(
        self,
        obj: CombinatorialObjectType,
        comb_class: Optional[CombinatorialClassType] = None,
        choose_images: Optional[ImagesChooser[CombinatorialObjectType]] = None,
        cache: Optional[
            Dict[
                DerivationKey[CombinatorialClassType, CombinatorialObjectType],
                Derivation,
            ]
        ] = None,
    ) -> Derivation:
        """
        Return the derivation of obj, an object of comb_class (the root if none
        is given): the rule of the class, and the derivations of the objects
        that the rule's forward map sends obj to, down to the verification
        rules. The objects must be hashable. Derivation is imported from
        comb_spec_searcher.specification.

        A rule whose forward map raises NotImplementedError, as the reverse of
        a Cartesian product (counted by division) or of a fusion does, does
        not determine the images: choose_images(rule, obj) chooses them if it
        is given, and otherwise the error is raised. It must give one image for
        each of the rule's children, None where the object does not reach, and
        images that the rule's backward map takes back to the object, which is
        not checked. For the reverse of a Cartesian product, give the other
        children their smallest objects: larger ones can bring the derivation
        back to where it is, or make it go on without end.

        A dictionary given as cache keeps the derivations found, by class and
        object, for later calls: use it only with this specification and the
        same choose_images. A derivation shares the node of a class and an
        object reached more than once, so walking it as a tree, or comparing
        derivations made apart, can take time exponential in its depth.

        Raise an InvalidOperationError if comb_class has no rule in the
        specification (as a class inside an equivalence path has none), if a
        rule gives fewer images than it has children, or if the derivation
        comes back to a class and an object that it is still following, as it
        can in a specification whose counting is circular.
        """
        if comb_class is None:
            comb_class = self.root
        elif comb_class not in self.rules_dict and not comb_class.is_empty():
            raise InvalidOperationError(
                f"The specification has no rule for the class\n{comb_class}"
            )
        derivations: Dict[
            DerivationKey[CombinatorialClassType, CombinatorialObjectType],
            Derivation,
        ]
        derivations = {} if cache is None else cache
        in_progress: Dict[
            DerivationKey[CombinatorialClassType, CombinatorialObjectType],
            Tuple[AbstractRule, Tuple[Optional[CombinatorialObjectType], ...]],
        ] = {}
        stack: List[DerivationKey[CombinatorialClassType, CombinatorialObjectType]]
        stack = [(comb_class, obj)]
        # Depth first, with a stack rather than recursion, as a derivation can be
        # deeper than Python's recursion limit.
        while stack:
            key = stack[-1]
            current_class, current_obj = key
            if key in derivations:  # made already, in another branch or call
                stack.pop()
            elif key in in_progress:  # back on top, with its children's made
                stack.pop()
                rule, images = in_progress.pop(key)
                derivations[key] = Derivation(
                    current_class,
                    rule,
                    current_obj,
                    tuple(
                        None if image is None else derivations[(child, image)]
                        for child, image in zip(rule.children, images)
                    ),
                )
            else:  # first on top: follow it into its children
                rule = self.get_rule(current_class)
                if isinstance(rule, VerificationRule):
                    images = tuple(None for _ in rule.children)
                else:
                    assert isinstance(rule, Rule)
                    images = self._images(rule, current_obj, choose_images)
                in_progress[key] = (rule, images)
                for child, image in zip(rule.children, images):
                    if image is None:
                        continue
                    if (child, image) in in_progress:
                        raise InvalidOperationError(
                            "The derivation comes back to the object "
                            f"{image} of the class\n{child}"
                        )
                    stack.append((child, image))
        return derivations[(comb_class, obj)]

    @staticmethod
    def _images(
        rule: Rule,
        obj: CombinatorialObjectType,
        choose_images: Optional[ImagesChooser[CombinatorialObjectType]],
    ) -> Tuple[Optional[CombinatorialObjectType], ...]:
        """
        Return the images of the object under the rule's forward map, or those
        that choose_images chooses where the rule cannot map it forward, one
        for each of the rule's children. Images past the children may be None,
        as some forward maps give, and are dropped.
        """
        try:
            images = tuple(rule.forward_map(obj))
        except NotImplementedError:
            if choose_images is None:
                raise
            images = tuple(choose_images(rule, obj))
        number_of_children = len(rule.children)
        if len(images) < number_of_children or any(
            image is not None for image in images[number_of_children:]
        ):
            raise InvalidOperationError(
                f"{len(images)} images for the {number_of_children} children of "
                f"the rule {rule.formal_step}"
            )
        return images[:number_of_children]

    def number_of_rules(self) -> int:
        return len(self.rules_dict)

    def sanity_check(self, length: int = 5, *, check_equations: bool = False) -> bool:
        """Sanity check each rule of the specification up to the given length.

        Return True if they pass, and False if a nonempty class is on no rule's left
        side. Raise a SanityCheckFailure if a rule fails. A rule whose count cannot be
        checked, as when it cannot count, is skipped: a warning names it, with the
        reason, and the check goes on with the other rules.

        With check_equations, check each equation against class terms and pump
        the root from the system. Return False if either equation check is
        unavailable. A mismatch raises SanityCheckFailure.

        Examples:
            >>> from comb_spec_searcher import CombinatorialSpecificationSearcher
            >>> from example import AvoidingWithPrefix, pack
            >>> words = AvoidingWithPrefix("", ["aa"], ["a", "b"])
            >>> searcher = CombinatorialSpecificationSearcher(words, pack)
            >>> searcher.auto_search().sanity_check(4)
            True
        """
        if not self._is_valid_spec():
            return False

        for rule in self:
            try:
                for n in range(length + 1):
                    if not rule.sanity_check(n):
                        return False
            except (NotImplementedError, SpecificationNotFound) as error:
                logger.warning(
                    "Can't sanity check the rule %s -> %s, which is\n%s\nReason: %s",
                    self.get_label(rule.comb_class),
                    tuple(self.get_label(child) for child in rule.children),
                    rule,
                    error,
                )

        if check_equations:
            checker = EquationChecker(self, length)
            equations = tuple(self.get_equations_with_labels())
            complete = True
            for label, equation in equations:
                try:
                    checker.check(equation)
                except NotImplementedError as exc:
                    complete = False
                    logger.warning("Skipping equation for rule %s: %s", label, exc)
            try:
                checker.check_root(equation for _, equation in equations)
            except NotImplementedError as exc:
                logger.warning("Cannot pump the root equations: %s", exc)
                return False
            return complete

        return True

    def get_bijection_to(
        self, other: "CombinatorialSpecification"
    ) -> Optional[Bijection]:
        """Get bijection from self to other."""
        return Bijection.construct(self, other)

    def are_isomorphic(self, other: "CombinatorialSpecification") -> bool:
        """Check if self is isomorphic to other."""
        return Isomorphism.check(self, other)

    def show(
        self, levels_shown: int = 0, levels_expand: int = 0, verbose: bool = False
    ) -> None:
        """
        Displays a tree representing this object in the web browser
        OTHER INPUT:
            - 'levels_shown': number of levels displayed at the start.
            If 0 then the whole tree is displayed
            - 'levels_expand': number of levels displayed after expanding a node.
            If 0 then the rest of the tree is displayed
            - 'verbose': displays formal step below the node
            and json representation in tooltips
        """
        sd = SpecificationDrawer(
            self,
            levels_shown=levels_shown,
            levels_expand=levels_expand,
            verbose=verbose,
        )
        sd.show()

    def share(
        self, levels_shown: int = 0, levels_expand: int = 0, verbose: bool = False
    ) -> None:
        """
        Uploads the html representation of the specification to a sharing website and
        display the link to the file.

        INPUT:
            - 'levels_shown': number of levels displayed at the start.
            If 0 then the whole tree is displayed
            - 'levels_expand': number of levels displayed after expanding a node.
            If 0 then the rest of the tree is displayed
            - 'verbose': displays formal step below the node
            and json representation in tooltips
        """
        sd = SpecificationDrawer(
            self,
            levels_shown=levels_shown,
            levels_expand=levels_expand,
            verbose=verbose,
        )
        file_url = sd.share()
        print(f"The specification is available at {file_url}.")

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, CombinatorialSpecification):
            return NotImplemented
        return bool(self.root == other.root and self.rules_dict == other.rules_dict)

    def __str__(self) -> str:
        res = f"A combinatorial specification with {self.number_of_rules()} rules."
        rules_dict = copy(self.rules_dict)

        def update_res(comb_class: CombinatorialClassType, res: str) -> str:
            try:
                rule = rules_dict.pop(comb_class)
            except KeyError:
                assert comb_class in self.rules_dict or comb_class.is_empty()
                return res
            if isinstance(rule, EquivalencePathRule):
                child_label = self.get_label(rule.comb_class)
                child_eqv_label = self.get_label(rule.children[0])
                labels = f"{child_label} = {child_eqv_label}\n"
                res += f"\n{'-' * (len(labels) - 1)}\n"
                res += labels
                res += str(rule)
                try:
                    rule = rules_dict.pop(rule.children[0])
                except KeyError:
                    assert comb_class in self.rules_dict
                    return res
            start_label = self.get_label(rule.comb_class)
            end_labels = tuple(self.get_label(c) for c in rule.children)
            labels = f"{start_label} -> {end_labels}\n"
            res += f"\n{'-' * (len(labels) - 1)}\n"
            res += labels
            res += str(rule)
            for child in rule.children:
                res = update_res(child, res)
            return res

        res = update_res(self.root, res)
        assert not rules_dict
        return res + "\n"

    def __iter__(
        self,
    ) -> Iterator[AbstractRule[CombinatorialClassType, CombinatorialObjectType]]:
        yield from self.rules_dict.values()

    def equations_string(self) -> str:
        """
        Return a convenient to read string version of the equations returned by
        'get_equations' method.
        """
        res = ""
        for eq in sorted(
            self.get_equations(),
            key=lambda eq: int(str(eq.lhs).split("_")[1].split("(")[0]),
        ):
            res += f"\n{eq.lhs} = {eq.rhs}"
        return res

    # JSON methods

    def to_jsonable(self) -> dict:
        """Return a JSON serializable dictionary for the specification."""
        return {
            "root": self.root.to_jsonable(),
            "rules": [rule.to_jsonable() for rule in self],
        }

    @classmethod
    def from_dict(cls, d):
        """
        Return the specification with the dictionary outputter by the
        'to_jsonable' method
        """
        d = copy(d)
        root = CombinatorialClass.from_dict(d.pop("root"))
        rules = [AbstractRule.from_dict(rule_dict) for rule_dict in d.pop("rules")]
        return CombinatorialSpecification(root, rules, group_equiv=False)


class AlreadyVerified(VerificationStrategy[CombinatorialClass, CombinatorialObject]):
    def __init__(self, verfied_comb_classes: Iterable[CombinatorialClass]):
        self.verified_classes = frozenset(verfied_comb_classes)
        super().__init__()

    def verified(self, comb_class: CombinatorialClass) -> bool:
        return comb_class in self.verified_classes

    def formal_step(self) -> str:
        return "already verified"

    def to_jsonable(self) -> dict:
        d: dict = super().to_jsonable()
        d["comb_classes"] = [c.to_jsonable() for c in self.verified_classes]
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "AlreadyVerified":
        return cls([CombinatorialClass.from_dict(c) for c in d["comb_classes"]])
