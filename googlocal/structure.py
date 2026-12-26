"""Locate the Takeout root(s) inside whatever directory the user points at.

Real exports are nested inconsistently: modern ones are `Takeout/<Product>/`,
old ones are `Takeout/<email>-<date>/<Product>/`, multi-part zips extract to
sibling trees, and one Takeout root can be nested inside another. Rather
than require the caller to know which shape they have, search for directories that look
like a root and report all of them.

A directory looks like a root when several of its immediate children resolve to
distinct known products -- one match is a coincidence, several is a Takeout.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .products import product_for_dir

# One matching child proves nothing (any folder may be called "Drive"). Three
# distinct products in one directory is not an accident.
MIN_PRODUCTS = 3
MAX_DEPTH = 4


@dataclass(frozen=True)
class Root:
    path: Path
    products: frozenset[str]

    @property
    def n_products(self) -> int:
        return len(self.products)


def _products_in(d: Path) -> frozenset[str]:
    found = set()
    try:
        with os.scandir(d) as it:
            for e in it:
                if e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                    p = product_for_dir(e.name)
                    if p:
                        found.add(p)
    except (PermissionError, OSError):
        pass
    return frozenset(found)


def _is_google_takeout_dir(d: Path, products: frozenset[str]) -> bool:
    """Google's own marks, for exports too small for the three-product rule.

    MIN_PRODUCTS guards a SEARCH: any folder may be called "Drive". On its own it
    would also refuse every one- and two-product export. A directory named exactly
    "Takeout" that holds Google's own archive_browser.html and at least one product
    directory is not an accident.
    """
    if d.name != "Takeout" or len(products) < 1:
        return False
    if (d / "archive_browser.html").is_file():
        return True
    # Small exports can come without archive_browser.html. So the other mark:
    # every entry is a product directory Google names. One unknown entry and it is
    # not taken as a root.
    try:
        entries = [e for e in os.scandir(d) if not e.name.startswith(".")]
    except OSError:
        return False
    return bool(entries) and all(e.is_dir(follow_symlinks=False) and product_for_dir(e.name)
                                 for e in entries)


def find_roots(start: Path, max_depth: int = MAX_DEPTH) -> list[Root]:
    """Breadth-first search for Takeout roots, shallowest first.

    Descent stops at each match: a root's own product directories are not
    themselves candidate roots, which keeps `Drive/` or `Photos/` from being
    reported twice.
    """
    start = start.resolve()
    out: list[Root] = []
    queue: list[tuple[Path, int]] = [(start, 0)]

    while queue:
        d, depth = queue.pop(0)
        products = _products_in(d)
        if len(products) >= MIN_PRODUCTS or _is_google_takeout_dir(d, products):
            out.append(Root(path=d, products=products))
            continue  # do not descend into a root's own product dirs
        if depth < max_depth:
            try:
                with os.scandir(d) as it:
                    for e in sorted(it, key=lambda x: x.name):
                        if e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                            queue.append((Path(e.path), depth + 1))
            except (PermissionError, OSError):
                pass
    return out
