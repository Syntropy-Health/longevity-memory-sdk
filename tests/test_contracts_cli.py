"""Exercise the installed-style contracts CLI using only synthetic fixtures."""
from __future__ import annotations

import io
import json
from importlib import resources
from pathlib import Path
import subprocess
import sys
from typing import Any

import pytest

from syntropy.lhm.contracts.__main__ import run
from syntropy.lhm.contracts.viz import committed_schema

FIXTURES = resources.files("syntropy.lhm.contracts").joinpath("fixtures")


def fixture(group: str, name: str) -> str:
    return FIXTURES.joinpath(group, name).read_text(encoding="utf-8")


def invoke(*args: str, data: str = "") -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    status = run(args, stdin=io.StringIO(data), stdout=out, stderr=err)
    return status, out.getvalue(), err.getvalue()


@pytest.mark.parametrize("name", ["trend-card.json", "no-regimen-extra-field.json"])
def test_fixture_and_forward_compatibility(name: str) -> None:
    status, out, err = invoke("validate", "-", data=fixture("valid", name))
    assert status == 0
    assert out == "input 1: valid lhm-viz/v1 shape\n"
    assert not err


@pytest.mark.parametrize(
    ("name", "location"),
    [
        ("wrong-contract.json", "contract"),
        ("missing-rx-bit.json", "rx_input"),
        ("empty-caveats.json", "caveats"),
        ("bad-confidence.json", "confidence"),
    ],
)
def test_invalid_fixtures_fail_without_showing_values(name: str, location: str) -> None:
    status, out, err = invoke("validate", "-", data=fixture("invalid", name))
    assert status == 1
    assert not out
    assert f"input 1: {location}:" in err


@pytest.mark.parametrize("text", ['{"x": 0, "x": 1}', '{"x": NaN}', '{"x": 1e309}', '{"x":'])
def test_rejects_ambiguous_or_invalid_json(text: str) -> None:
    status, out, err = invoke("validate", "-", data=text)
    assert status == 1
    assert not out
    assert "input 1:" in err


def test_rejects_numbers_above_the_parser_limit_without_showing_value() -> None:
    status, out, err = invoke("validate", "-", data='{"x": ' + "7" * 10_000 + "}")
    assert status == 1
    assert not out
    assert "unsupported JSON numeric value" in err
    assert "77777777" not in err


def test_batch_returns_failure_and_does_not_echo_filename_or_payload(tmp_path: Path) -> None:
    valid = tmp_path / "valid.json"
    private = tmp_path / "private-filename.json"
    valid.write_text(fixture("valid", "trend-card.json"), encoding="utf-8")
    data: dict[str, Any] = json.loads(valid.read_text(encoding="utf-8"))
    data["series"][0]["value"] = "sensitive-record-value"
    private.write_text(json.dumps(data), encoding="utf-8")

    status, out, err = invoke("validate", str(valid), str(private))
    assert status == 1
    assert out.startswith("input 1:")
    assert "input 2: series.0.value:" in err
    assert "private-filename" not in err
    assert "sensitive-record-value" not in err


def test_cli_module_outputs_exact_shipped_schema() -> None:
    process = subprocess.run(
        [sys.executable, "-m", "syntropy.lhm.contracts", "schema"],
        capture_output=True, text=True, check=True,
    )
    assert process.stdout == committed_schema()
    assert not process.stderr


def test_stdin_can_only_be_used_once() -> None:
    status, out, err = invoke("validate", "-", "-")
    assert status == 2
    assert not out
    assert "only be read once" in err
