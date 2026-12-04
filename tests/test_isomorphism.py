"""Tests for Isomorphism, the check that two specifications have the same tree of
rules up to the order of each rule's children.

The specifications here are built from small tables of disjoint unions and Cartesian
products of two atoms, of sizes 1 and 2."""

from typing import Dict, Iterator, List, Optional, Tuple

from comb_spec_searcher import (
    AtomStrategy,
    CartesianProductStrategy,
    CombinatorialClass,
    CombinatorialObject,
    CombinatorialSpecification,
    DisjointUnionStrategy,
)
from comb_spec_searcher.isomorphism import Bijection, Isomorphism


class Word(str, CombinatorialObject):
    """A word of x's, whose size is its length."""

    def size(self) -> int:
        return len(self)


class Node(CombinatorialClass[Word]):
    """A class named by its row in a table, or an atom of size 1 or 2."""

    def __init__(self, name: str, atom_size: Optional[int] = None) -> None:
        self.name = name
        self.atom_size = atom_size

    def is_empty(self) -> bool:
        return False

    def is_atom(self) -> bool:
        return self.atom_size is not None

    def minimum_size_of_object(self) -> int:
        return 1 if self.atom_size is None else self.atom_size

    def objects_of_size(self, n: int, **parameters: int) -> Iterator[Word]:
        if n == self.atom_size:
            yield Word("x" * n)

    def to_jsonable(self) -> dict:
        jsonable = super().to_jsonable()
        jsonable.update(name=self.name, atom_size=self.atom_size)
        return jsonable

    @classmethod
    def from_dict(cls, d: dict) -> "Node":
        return cls(d["name"], d["atom_size"])

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Node) and (self.name, self.atom_size) == (
            other.name,
            other.atom_size,
        )

    def __hash__(self) -> int:
        return hash((self.name, self.atom_size))

    def __repr__(self) -> str:
        return f"Node({self.name!r}, {self.atom_size})"

    def __str__(self) -> str:
        return repr(self)


ATOM_1, ATOM_2 = Node("a1", 1), Node("a2", 2)

# Each row is a rule: a disjoint union ("+") or a Cartesian product ("x") of children.
Table = Dict[str, Tuple[str, List[Node]]]


class TableUnion(DisjointUnionStrategy[Node, Word]):
    """The disjoint unions of a table."""

    def __init__(self, table: Table) -> None:
        super().__init__()
        self.table = table

    def decomposition_function(self, comb_class: Node) -> Optional[Tuple[Node, ...]]:
        kind, children = self.table.get(comb_class.name, ("", []))
        return tuple(children) if kind == "+" else None

    def formal_step(self) -> str:
        return "a disjoint union from the table"

    def forward_map(self, comb_class, obj, children=None):
        raise NotImplementedError

    @classmethod
    def from_dict(cls, d: dict) -> "TableUnion":
        raise NotImplementedError


class TableProduct(CartesianProductStrategy[Node, Word]):
    """The Cartesian products of a table."""

    def __init__(self, table: Table) -> None:
        super().__init__()
        self.table = table

    def decomposition_function(self, comb_class: Node) -> Optional[Tuple[Node, ...]]:
        kind, children = self.table.get(comb_class.name, ("", []))
        return tuple(children) if kind == "x" else None

    def formal_step(self) -> str:
        return "a Cartesian product from the table"

    def backward_map(self, comb_class, objs, children=None):
        raise NotImplementedError

    def forward_map(self, comb_class, obj, children=None):
        raise NotImplementedError

    @classmethod
    def from_dict(cls, d: dict) -> "TableProduct":
        raise NotImplementedError


def specification(table: Table, root: str) -> CombinatorialSpecification:
    """The specification of the table's rules and the two atoms."""
    union, product = TableUnion(table), TableProduct(table)
    rules = [
        (union if kind == "+" else product)(Node(name))
        for name, (kind, _) in table.items()
    ]
    rules += [AtomStrategy()(ATOM_1), AtomStrategy()(ATOM_2)]
    return CombinatorialSpecification(Node(root), rules)


def reversed_copy(table: Table, prefix: str) -> Table:
    """The table with each class renamed and each rule's children reversed."""

    def rename(node: Node) -> Node:
        return node if node.is_atom() else Node(prefix + node.name)

    return {
        prefix + name: (kind, [rename(child) for child in reversed(children)])
        for name, (kind, children) in table.items()
    }


# T1 = P1 + X1, P1 = C1 + a1, C1 = a1 x P1, X1 = D1 + E, D1 = a1 x Y0, Y0 = F1 + a1,
# F1 = a1 x X1 and E = a2 + a1.
FIRST_TABLE: Table = {
    "T1": ("+", [Node("P1"), Node("X1")]),
    "P1": ("+", [Node("C1"), ATOM_1]),
    "C1": ("x", [ATOM_1, Node("P1")]),
    "X1": ("+", [Node("D1"), Node("E")]),
    "D1": ("x", [ATOM_1, Node("Y0")]),
    "Y0": ("+", [Node("F1"), ATOM_1]),
    "F1": ("x", [ATOM_1, Node("X1")]),
    "E": ("+", [ATOM_2, ATOM_1]),
}

# T2 = Q1 + Q0, Q1 = D + E, D = a1 x Q0, Q0 = F + a1, F = a1 x Q1 and E = a2 + a1.
SECOND_TABLE: Table = {
    "T2": ("+", [Node("Q1"), Node("Q0")]),
    "Q1": ("+", [Node("D"), Node("E")]),
    "D": ("x", [ATOM_1, Node("Q0")]),
    "Q0": ("+", [Node("F"), ATOM_1]),
    "F": ("x", [ATOM_1, Node("Q1")]),
    "E": ("+", [ATOM_2, ATOM_1]),
}


def test_counts_of_the_two_specifications_differ():
    """The two tables count differently from size 3 on."""
    first = specification(FIRST_TABLE, "T1")
    second = specification(SECOND_TABLE, "T2")
    first_counts = [first.count_objects_of_size(size) for size in range(9)]
    second_counts = [second.count_objects_of_size(size) for size in range(9)]
    assert first_counts == [0, 2, 3, 2, 3, 2, 3, 2, 3]
    assert second_counts == [0, 2, 3, 3, 3, 3, 3, 3, 3]


def test_check_forgets_matches_that_assumed_a_failed_pair():
    """While (T1, T2) is checked, (P1, Q1) is assumed to match, and on that
    assumption (C1, F), (P1, Q0) and (C1, D) match. (P1, Q1) then fails, so those
    matches must be forgotten: P1 has one object of size 3, and Q0 has two."""
    first = specification(FIRST_TABLE, "T1")
    second = specification(SECOND_TABLE, "T2")
    assert not Isomorphism.check(first, second)
    assert not Isomorphism.check(second, first)
    assert Bijection.construct(first, second) is None
    assert not first.are_isomorphic(second)


def test_check_matches_a_specification_with_its_children_reversed():
    """A copy with each class renamed and each rule's children reversed is
    isomorphic to the original, though the check first tries wrong pairings of
    children and has to back out of them."""
    for table, root in ((FIRST_TABLE, "T1"), (SECOND_TABLE, "T2")):
        spec = specification(table, root)
        other = specification(reversed_copy(table, "r"), "r" + root)
        assert Isomorphism.check(spec, spec)
        assert Isomorphism.check(spec, other)
        assert Isomorphism.check(other, spec)


class IsomorphismWithData(Isomorphism):
    """An Isomorphism that stores index data for every pair whose rules match.

    Tilings' FusionIsomorphism stores its index data in the same place, for a fusion
    that matches only in reverse. It also matches atoms by the path it walks, which
    this class does not model."""

    def _constructor_match(self, rule1, rule2, curr1, curr2):
        if not super()._constructor_match(rule1, rule2, curr1, curr2):
            return False
        self._index_data[(curr1, curr2)] = True
        return True


def pairings_are_matches(
    isomorphism: Isomorphism,
    first: CombinatorialSpecification,
    second: CombinatorialSpecification,
) -> bool:
    """Whether each pair of children that get_order() pairs is in get_order() too, or
    is two atoms.

    It reads the children from the rules, so it holds only for specifications with no
    equivalence rule and no empty child, as here: get_order() is keyed by the ends of
    equivalence paths, and its orders index only the nonempty children."""
    order_map = isomorphism.get_order()
    for (class1, class2), child_order in order_map.items():
        children1 = first.rules_dict[class1].children
        children2 = second.rules_dict[class2].children
        for index2, index1 in enumerate(child_order):
            child1, child2 = children1[index1], children2[index2]
            both_atoms = child1.is_atom() and child2.is_atom()
            if (child1, child2) not in order_map and not both_atoms:
                return False
    return True


# P0 = P1 + P3 + P2, P1 = a2 x a1, P2 = P0 x a2 and P3 = a1 x a1. The second table is
# the first renamed, with its root's children in another order: Q0 = Q1 + Q2 + Q3.
UNION_OF_THREE: Table = {
    "P0": ("+", [Node("P1"), Node("P3"), Node("P2")]),
    "P1": ("x", [ATOM_2, ATOM_1]),
    "P2": ("x", [Node("P0"), ATOM_2]),
    "P3": ("x", [ATOM_1, ATOM_1]),
}
UNION_OF_THREE_REORDERED: Table = {
    "Q0": ("+", [Node("Q1"), Node("Q2"), Node("Q3")]),
    "Q1": ("x", [ATOM_2, ATOM_1]),
    "Q2": ("x", [Node("Q0"), ATOM_2]),
    "Q3": ("x", [ATOM_1, ATOM_1]),
}


def test_check_keeps_the_matches_from_before_a_failed_pair():
    """While (P0, Q0) is checked, (P1, Q1) matches, then (P3, Q2) fails, storing
    nothing, and (P3, Q3) and (P2, Q2) match. The failure forgets only what was stored
    while (P3, Q2) was checked, so get_order() keeps (P1, Q1), which the pairing of
    (P0, Q0) names."""
    first = specification(UNION_OF_THREE, "P0")
    second = specification(UNION_OF_THREE_REORDERED, "Q0")
    isomorphism = Isomorphism(first, second)
    assert isomorphism.are_isomorphic()
    assert pairings_are_matches(isomorphism, first, second)


def test_check_keeps_get_order_whole_when_it_backs_out():
    """Backing out of a wrong pairing of children forgets only the matches that
    rested on it: get_order() still holds every pair that its pairings name, which
    Bijection maps through, and get_order_data() holds data only for pairs in
    get_order()."""
    for table, root in ((FIRST_TABLE, "T1"), (SECOND_TABLE, "T2")):
        spec = specification(table, root)
        other = specification(reversed_copy(table, "r"), "r" + root)
        for first, second in ((spec, other), (other, spec)):
            isomorphism = IsomorphismWithData(first, second)
            assert isomorphism.are_isomorphic()
            assert pairings_are_matches(isomorphism, first, second)
            assert set(isomorphism.get_order_data()) <= set(isomorphism.get_order())
