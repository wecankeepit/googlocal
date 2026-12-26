"""Every JSON key the parsers meet is declared in known_fields.toml, so that a field
Google adds is noticed.

Checked against the invented sample. To check a real archive too:

    GOOGLOCAL_CHECK=/path/to/Takeout pytest tests/test_known_fields.py
"""
import json
import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import SAMPLE

import googlocal

DECLARED = tomllib.loads((Path(googlocal.__file__).parent / "known_fields.toml").read_text("utf-8"))
REAL = os.environ.get("GOOGLOCAL_CHECK")


@pytest.fixture(scope="module")
def invented(tmp_path_factory):
    folder = tmp_path_factory.mktemp("fields")
    subprocess.run([sys.executable, str(SAMPLE), str(folder)], check=True, capture_output=True)
    return folder / "Takeout"


def _keys(value, path=""):
    if isinstance(value, dict):
        for k, v in value.items():
            here = f"{path}.{k}" if path else k
            yield here
            yield from _keys(v, here)
    elif isinstance(value, list):
        for v in value:
            yield from _keys(v, path + "[]")


def _check(product, root):
    files = list(root.glob(DECLARED[product]["glob"]))
    if not files:
        pytest.skip(f"no file matches {DECLARED[product]['glob']}")
    seen = {k for f in files for k in _keys(json.loads(f.read_text("utf-8")))}
    known = {*DECLARED[product].get("captured", {}), *DECLARED[product].get("ignored", {})}
    assert seen and not sorted(seen - known), "declare each as captured or ignored, and say why"


@pytest.mark.parametrize("product", DECLARED)
def test_every_field_of_the_sample_is_declared(product, invented):
    _check(product, invented)


@pytest.mark.skipif(not REAL, reason="GOOGLOCAL_CHECK names no archive")
@pytest.mark.parametrize("product", DECLARED)
def test_every_field_of_a_real_archive_is_declared(product):
    _check(product, Path(REAL))


@pytest.mark.parametrize("product", DECLARED)
def test_a_field_is_declared_once_and_with_its_reason(product):
    captured, ignored = (DECLARED[product].get(k, {}) for k in ("captured", "ignored"))
    assert not set(captured) & set(ignored)
    assert all(v.strip() for v in (*captured.values(), *ignored.values()))
