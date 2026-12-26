"""Ordered dispatch from (product, subpath) to a handler.

Matching regexes against the *full* relative path would bake the localized
top-level directory name into every rule: a German export would need a parallel
rule table, and a renamed directory would silently disable every rule beneath it.

So the product is resolved first (see `products.py`, which handles aliases and
the "&" -> "_" sanitization), and rules match only the path *below* the product
directory. Those subpaths are far more stable than the directory names above them,
so one rule table covers every locale.

Rules are ordered; first match wins. A rule may map to IGNORE, which means "we
know about this file and deliberately do not want it" -- distinct from no match at
all, which means drift and is recorded as `unhandled`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Iterator

from ..model import ParseContext, Res

#: Sentinel: recognized, deliberately not parsed.
IGNORE = "IGNORE"

HandlerFn = Callable[["object", ParseContext], Iterator[Res]]


@dataclass(frozen=True)
class Rule:
    product: str
    #: Regex matched against the path below the product directory, POSIX-separated.
    #: Anchored at the start (re.match), not fullmatch, mirroring how Takeout nests.
    pattern: str
    handler: HandlerFn | str
    note: str = ""


_RULES: list[Rule] = []
_COMPILED: list[tuple[str, re.Pattern[str], HandlerFn | str]] = []


def register(*rules: Rule) -> None:
    """Append rules and recompile. Order of registration is match order."""
    _RULES.extend(rules)
    _recompile()


def _recompile() -> None:
    # Compiled once rather than per file: a full Takeout has hundreds of thousands
    # of paths, and re's internal cache is far too small for this many patterns.
    _COMPILED.clear()
    _COMPILED.extend((r.product, re.compile(r.pattern), r.handler) for r in _RULES)


def resolve(product: str | None, subpath: str) -> HandlerFn | str | None:
    """Return a handler, IGNORE, or None (no rule matched -> drift)."""
    if product is None:
        return None
    for rule_product, pattern, handler in _COMPILED:
        if rule_product == product and pattern.match(subpath):
            return handler
    return None


def rules() -> list[Rule]:
    return list(_RULES)
