"""Inspect or validate an LHM dashboard payload offline."""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import TextIO

from pydantic import ValidationError

from .viz import CONTRACT_ID, VizPayload, committed_schema

_MAX_CHARS = 2_000_000


class InputError(ValueError):
    """An input problem whose message does not contain record values."""


def _finite_number(text: str) -> float:
    number = float(text)
    if not math.isfinite(number):
        raise InputError("numeric values must be finite")
    return number


def _unique_object(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result: dict[str, object] = {}
    for key, value in pairs:
        if key in result:
            raise InputError("JSON objects must not have duplicate keys")
        result[key] = value
    return result


def _read(path: str, stdin: TextIO) -> str:
    if path == "-":
        data = stdin.read(_MAX_CHARS + 1)
    else:
        with Path(path).open(encoding="utf-8-sig") as stream:
            data = stream.read(_MAX_CHARS + 1)
    if len(data) > _MAX_CHARS:
        raise InputError(f"payload exceeds the {_MAX_CHARS}-character limit")
    return data


def _validate(raw: str) -> None:
    # Check ambiguity and non-finite numbers without printing values; JSON mode
    # keeps wire-format timestamps and arrays valid for datetime/tuple fields.
    try:
        json.loads(
            raw,
            object_pairs_hook=_unique_object,
            parse_constant=_finite_number,
            parse_float=_finite_number,
        )
    except json.JSONDecodeError as exc:
        raise InputError(f"invalid JSON at line {exc.lineno}, column {exc.colno}") from None
    except RecursionError:
        raise InputError("JSON nesting is too deep") from None
    except InputError:
        raise
    except ValueError:
        raise InputError("unsupported JSON numeric value") from None

    VizPayload.model_validate_json(raw, strict=True)


def run(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    stderr: TextIO | None = None,
) -> int:
    """Return 0 for success, 1 for invalid input and 2 for usage errors."""
    stdin = sys.stdin if stdin is None else stdin
    stdout = sys.stdout if stdout is None else stdout
    stderr = sys.stderr if stderr is None else stderr
    parser = argparse.ArgumentParser(
        prog="python -m syntropy.lhm.contracts",
        description="Inspect the shipped dashboard contract or validate payloads offline.",
    )
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("schema", help="Print the canonical bundled JSON schema.")
    validate = commands.add_parser("validate", help="Check one payload per file; use - for stdin.")
    validate.add_argument("files", nargs="+", metavar="FILE")
    args = parser.parse_args(argv)
    if args.command == "schema":
        stdout.write(committed_schema())
        return 0

    if args.files.count("-") > 1:
        stderr.write("stdin (-) can only be read once\n")
        return 2

    failure = False
    for index, path in enumerate(args.files, start=1):
        try:
            _validate(_read(path, stdin))
        except (OSError, UnicodeError):
            stderr.write(f"input {index}: could not read UTF-8 JSON\n")
        except InputError as exc:
            stderr.write(f"input {index}: {exc}\n")
        except ValidationError as exc:
            # Pydantic's full diagnostic can contain the input or its values.
            errors = exc.errors(include_input=False, include_context=False, include_url=False)
            for error in errors:
                location = ".".join(str(part) for part in error["loc"]) or "<root>"
                stderr.write(f"input {index}: {location}: {error['type']}\n")
        else:
            stdout.write(f"input {index}: valid {CONTRACT_ID} shape\n")
            continue
        failure = True
    return int(failure)


if __name__ == "__main__":
    raise SystemExit(run())
