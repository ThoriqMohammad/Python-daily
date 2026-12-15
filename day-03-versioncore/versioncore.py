"""Day 3: version parsing and comparison.

This module provides the version type that later days' constraint
system will compare against. A version is a sequence of numeric
components plus optional pre-release and build metadata, in the
style of PEP 440 (Python's packaging version spec) — simplified
to cover the common cases.

Examples:

    1.2.3           -> Version(1, 2, 3)
    2.0             -> Version(2, 0)
    1.0.0rc1        -> Version(1, 0, 0, pre=('rc', 1))
    1.0.0-alpha.1   -> Version(1, 0, 0, pre=('alpha', 1))

The two operations the demo provides:

  - ``Version.parse(s)``: parse a string into a Version.
  - ``Version.__lt__``: order versions for comparison.

The semantics for comparison follow PEP 440's main rules:

    - Release segments compare numerically, missing segments are 0.
    - A version with a pre-release label is less than the same
      version without one (1.0.0rc1 < 1.0.0).
    - Pre-release labels are ordered: alpha < beta < rc.
    - Build metadata is ignored for ordering (semver rules).

Copy-per-day convention: this file is self-contained. It does not
import from Day 1 or Day 2. Later days that build on Day 3 will
copy this file the same way.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable


# --- Version parsing ----------------------------------------------

# Recognized pre-release labels in order from smallest to largest.
# Anything not in this list is treated as unknown and compares
# equally to 'rc' (a simplification; PEP 440 is stricter).
_PRE_ORDER = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2, "c": 2}

# Regex capturing: major.minor.patch (each optional after first),
# optional pre-release (label + optional number), optional
# +build (ignored for ordering).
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
        release: tuple of numeric release components (e.g. (1, 2, 3)).
            Trailing zeros are stripped so ``1.0`` and ``1.0.0``
            compare equal, matching PEP 440.
        pre: optional pre-release as ``(label, number)`` — e.g.
            ``('rc', 1)`` or ``('alpha', 2)``. ``None`` means a
            final release (no pre-release suffix).
    """

    release: tuple[int, ...]
    pre: tuple[str, int] | None = None

    @classmethod
    def parse(cls, text: str) -> "Version":
        """Parse a version string.

        Args:
            text: the version string (e.g. ``"1.2.3"``,
                ``"2.0.0rc1"``).

        Returns:
            The parsed :class:`Version`.

        Raises:
            ValueError: if ``text`` is not a recognized format.
        """
        text = text.strip()
        m = _VERSION_RE.match(text)
        if not m:
            raise ValueError(f"invalid version: {text!r}")

        release_str = m.group("release")
        parts = [int(p) for p in release_str.split(".")]
        # Strip trailing zeros (1.0 == 1.0.0)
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

    # ---- comparison ----

    def _compare_key(self) -> tuple:
        """Return a sortable key.

        This is what ``__lt__`` uses. The key layout:

        (release, is_final, pre_key)

        - ``release`` compares numerically, missing components as 0.
        - ``is_final``: 0 for a pre-release, 1 for a final release.
          So a pre-release sorts before its corresponding final
          (``1.0.0rc1 < 1.0.0``).
        - ``pre_key``: ``(order, number)`` for pre-releases. The
          order maps alpha < beta < rc. For finals this is unused
          (they all have ``is_final=1`` and no pre_key).
        """
        # Pad the shorter release tuple to the same length as the
        # longer one, so 1.0 == 1.0.0 compares equal.
        release = self.release
        is_final = 1 if self.pre is None else 0
        if self.pre is None:
            pre_key = (0, 0)   # ignored when is_final=1
        else:
            label, number = self.pre
            order = _PRE_ORDER.get(label, _PRE_ORDER["rc"])
            pre_key = (order, number)
        return (release, is_final, pre_key)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Version):
            return NotImplemented
        # Align release tuple lengths for comparison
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


# --- Convenience functions ----------------------------------------


def parse_version(text: str) -> Version:
    """Convenience wrapper around :meth:`Version.parse`."""
    return Version.parse(text)


def compare_versions(a: str, b: str) -> int:
    """Compare two version strings.

    Returns -1 if ``a < b``, 0 if ``a == b``, +1 if ``a > b``.
    """
    va = Version.parse(a)
    vb = Version.parse(b)
    if va < vb:
        return -1
    if vb < va:
        return 1
    return 0


def sort_versions(versions: Iterable[str]) -> list[str]:
    """Sort version strings in ascending order."""
    return sorted(versions, key=Version.parse)
