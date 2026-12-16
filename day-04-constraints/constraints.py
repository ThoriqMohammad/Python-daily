"""Day 4: version constraint parsing and satisfaction.

This module builds on Day 3's ``Version`` type to add
constraints: the "pkg >= 1.2, < 2.0" expressions that a
dependency resolver needs to check against candidate versions.

The two core operations:

  - ``Constraint.parse(s)``: parse a constraint expression
    (one or more comma-separated comparators) into a
    ``Constraint`` object.
  - ``Constraint.satisfied_by(version)``: check whether a
    given ``Version`` satisfies the constraint.

The supported comparator syntax:

    >= 1.2      version >= 1.2
    > 1.2       version > 1.2
    <= 1.2      version <= 1.2
    < 1.2       version < 1.2
    == 1.2      version == 1.2
    != 1.2      version != 1.2
    (none)      bare "1.2" is treated as "== 1.2"

Multiple comparators separated by commas mean "AND":

    >= 1.2, < 2.0      version >= 1.2 AND version < 2.0

Empty string means "unconstrained" (matches any version).

Copy-per-day convention: this file is self-contained. It
includes a copy of Day 3's ``Version`` class (which itself
includes Day 1's code) so the folder can be imported and
tested on its own.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


# --- Day 3 code (copied verbatim; do not modify here) ------------


_PRE_ORDER = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2, "c": 2}

_VERSION_RE = re.compile(
    r"^(?P<release>\d+(?:\.\d+)*)"
    r"(?:[.\-]?(?P<prelabel>alpha|beta|rc|a|b|c)(?:[.\-]?(?P<prenum>\d+))?)?"
    r"(?:\+.*)?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Version:
    """A parsed version.

    Attributes:
        release: tuple of numeric release components.
        pre: optional pre-release as (label, number).
    """

    release: tuple[int, ...]
    pre: tuple[str, int] | None = None

    @classmethod
    def parse(cls, text: str) -> "Version":
        """Parse a version string.

        Args:
            text: the version string.

        Returns:
            The parsed Version.

        Raises:
            ValueError: if text is not a recognized format.
        """
        text = text.strip()
        m = _VERSION_RE.match(text)
        if not m:
            raise ValueError(f"invalid version: {text!r}")

        release_str = m.group("release")
        parts = [int(p) for p in release_str.split(".")]
        while len(parts) > 1 and parts[-1] == 0:
            parts.pop()
        release = tuple(parts)

        prelabel = m.group("prelabel")
        if prelabel:
            label = prelabel.lower()
            number = int(m.group("prenum") or 0)
            pre = (label, number)
        else:
            pre = None

        return cls(release=release, pre=pre)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        a = self.release
        b = other.release
        n = max(len(a), len(b))
        a_pad = a + (0,) * (n - len(a))
        b_pad = b + (0,) * (n - len(b))
        ka = (a_pad, 1 if self.pre is None else 0,
              0 if self.pre is None else _PRE_ORDER.get(self.pre[0], 99),
              0 if self.pre is None else self.pre[1])
        kb = (b_pad, 1 if other.pre is None else 0,
              0 if other.pre is None else _PRE_ORDER.get(other.pre[0], 99),
              0 if other.pre is None else other.pre[1])
        return ka < kb

    def __le__(self, other: object) -> bool:
        return self == other or self < other

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        return other < self

    def __ge__(self, other: object) -> bool:
        return self == other or self > other

    def __str__(self) -> str:
        s = ".".join(str(p) for p in self.release)
        if self.pre is not None:
            label, number = self.pre
            s += f"{label}{number}"
        return s


# --- Day 4 additions ---------------------------------------------


class ConstraintError(Exception):
    """Raised when a constraint expression cannot be parsed."""


# Recognized comparator operators, in the order they should be
# tried during parsing (longest first, so ">=" matches before ">").
_OPERATORS = (">=", "<=", "==", "!=", ">", "<")


@dataclass(frozen=True)
class _Comparator:
    """One comparison in a constraint.

    Attributes:
        op: one of ">=", "<=", "==", "!=", ">", "<".
        version: the version to compare against.
    """

    op: str
    version: Version

    def matches(self, v: Version) -> bool:
        """Return True if v satisfies this single comparator."""
        if self.op == ">=":
            return v >= self.version
        if self.op == "<=":
            return v <= self.version
        if self.op == "==":
            return v == self.version
        if self.op == "!=":
            return v != self.version
        if self.op == ">":
            return v > self.version
        if self.op == "<":
            return v < self.version
        raise ValueError(f"unknown operator: {self.op!r}")

    def __str__(self) -> str:
        return f"{self.op} {self.version}"


@dataclass(frozen=True)
class Constraint:
    """A version constraint: zero or more comparators, ANDed together.

    Attributes:
        comparators: tuple of _Comparator objects. Empty means
            "matches any version" (the constraint is unconstrained).
    """

    comparators: tuple[_Comparator, ...] = ()

    @classmethod
    def parse(cls, text: str) -> "Constraint":
        """Parse a constraint expression.

        Format: one or more comma-separated comparators.
        Each comparator is ``<op><version>`` where ``<op>`` is
        one of ``>=``, ``<=``, ``==``, ``!=``, ``>``, ``<``
        (whitespace allowed between operator and version).
        A bare version with no operator means ``==``.

        An empty string (or whitespace) means "unconstrained".

        Args:
            text: the constraint expression.

        Returns:
            The parsed Constraint.

        Raises:
            ConstraintError: if any comparator is malformed.
        """
        text = text.strip()
        if not text:
            return cls(comparators=())

        comparators: list[_Comparator] = []
        # Split on commas; each piece is one comparator.
        for piece in text.split(","):
            piece = piece.strip()
            if not piece:
                continue
            comp = _parse_one_comparator(piece)
            comparators.append(comp)

        return cls(comparators=tuple(comparators))

    def satisfied_by(self, version: Version) -> bool:
        """Return True if ``version`` satisfies all comparators.

        All comparators must match (logical AND). An empty
        constraint matches any version.
        """
        return all(c.matches(version) for c in self.comparators)

    def __str__(self) -> str:
        if not self.comparators:
            return "(any)"
        return ", ".join(str(c) for c in self.comparators)


def _parse_one_comparator(text: str) -> _Comparator:
    """Parse a single comparator like ">= 1.2" or "== 3.0.0"."""
    text = text.strip()
    if not text:
        raise ConstraintError("empty comparator")

    # Find the operator (must be at the start)
    op = None
    version_str = text
    for candidate in _OPERATORS:
        if text.startswith(candidate):
            op = candidate
            version_str = text[len(candidate):].strip()
            break

    if op is None:
        # No operator: bare version means "==".
        op = "=="
        version_str = text

    try:
        version = Version.parse(version_str)
    except ValueError as e:
        raise ConstraintError(
            f"invalid version in comparator {text!r}: {e}"
        ) from e

    return _Comparator(op=op, version=version)
