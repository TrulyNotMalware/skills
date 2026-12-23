"""Run with: python3 -m pytest scripts/test_check_cves.py"""
import importlib.util
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest


def load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_cves", Path(__file__).with_name("check-cves.py"))
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cves = load()


def entry(spec: str, patched: str | None) -> dict[str, Any]:
    return {"vulnerable_version_range": spec, "patched_versions": patched}


@pytest.mark.parametrize(
    ("version", "spec", "expected"),
    [
        ("8.0.0.Beta2", ">=8.0.0.Alpha1,<8.0.0.CR2", True),
        ("8.0.0.CR2", ">=8.0.0.Alpha1,<8.0.0.CR2", False),
        ("4.2.22.Final", ">= 4.2.0.Final, <= 4.2.21.Final", False),
        ("2.13.0", "==2.13.0", True),
        ("2.13", "2.13.0", True),
        ("3.1.4", "3.0.0 - 3.1.3", False),
        ("1.2.4", "==1.2.*", None),
        ("1.2.4", "all", None),
        ("4.2.22.Final", "4.1.91.Final =< 4.1.117.Final", None),
    ],
)
def test_range(version: str, spec: str, expected: bool | None) -> None:
    assert cves.affected(version, spec) is expected


@pytest.mark.parametrize(
    ("version", "entries", "expected"),
    [
        ("1.2.4", [entry("<1.2.1", "1.2.1"), entry(">=1.2.3, <1.2.6", "1.2.6")], True),
        ("4.2.22", [entry(">=4.1.0", "4.1.140"), entry(">=4.2.0, <=4.2.19", "4.2.20")], False),
        ("4.2.22", [entry(">=4.1.0", "4.1.140")], None),
        ("4.2.22", [entry(">=4.2.12", "4.2.18")], False),
        ("42.7.15", [entry("<=42.7.15", None)], True),
        ("1.0", [entry(">=0.5", None)], True),
    ],
)
def test_verdict(version: str, entries: list[dict[str, Any]], expected: bool | None) -> None:
    assert cves.verdict(version, entries)[0] is expected


def test_group_or_artifact_alone_names_the_package() -> None:
    names = cves.spellings("org.postgresql:postgresql", [])
    assert {cves.normal("org.postgresql"), "postgresql"} <= names


def test_unknown_version_suffix_is_an_error() -> None:
    with pytest.raises(ValueError, match="nightly"):
        cves.parse("1.2.3-nightly")
