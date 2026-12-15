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
        parts = [int(p
