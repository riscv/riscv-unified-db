# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Render the configuration-dependent prose fields of the data.

A prose field is a layout template with ``{{ }}`` and ``{% %}`` tags. It can read:

- ``extensions.<Name>``: True if the configuration implements the extension.
- ``extension_queries.S_gt_1_9_1``: True if the implemented S version is greater than 1.9.1.
- ``params.<NAME>``: the parameter value of the configuration. A parameter that can exist
  but has no value is ``UNKNOWN``. It is an error to read a parameter that cannot exist.
- ``derived.has_xlen_32``, ``derived.va_size``, and ``derived.cache_block_spans_regions``.
- ``exception_code_rows`` and ``interrupt_code_rows``: one ``! number ! name`` table row
  for each code that can exist.

Values are computed only when a template reads them.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator, Mapping, Sequence
from enum import Enum
from pathlib import Path

from riscv_udb.architecture.configuration import ConfigurationKind, Presence
from riscv_udb.architecture.configured import ConfiguredArchitecture, QueryPresence
from riscv_udb.conditions.expressions import EvaluationContext, TruthValue
from riscv_udb.database.database import Record
from riscv_udb.errors import DataError, LayoutError, ObjectNotFoundError
from riscv_udb.generators.templates import Expression, For, If, parse, render
from riscv_udb.source import json_pointer
from riscv_udb.versions import ExtensionVersion, parse_version_requirements


class ProseError(DataError):
    """A prose field cannot be rendered for the configuration."""


class ParameterState(Enum):
    UNKNOWN = "unknown"


UNKNOWN = ParameterState.UNKNOWN

_ALLOWED_AST = (
    ast.Expression,
    ast.Constant,
    ast.Name,
    ast.Load,
    ast.Attribute,
    ast.BinOp,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.FloorDiv,
    ast.Mod,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.UnaryOp,
    ast.Not,
    ast.USub,
    ast.UAdd,
    ast.IfExp,
    ast.BoolOp,
    ast.And,
    ast.Or,
)


def is_prose(text: str) -> bool:
    """Return True if *text* has template tags."""
    return "{{" in text or "{%" in text


def prose_label(record: Record, path: tuple[str | int, ...]) -> str:
    """Return the source location of a field, for example ``inst/add.yaml:10:14#/description``."""
    span = record.source_at(*path)
    origin = span.label if span is not None else str(record.path)
    return origin + (json_pointer(path) if path else "")


class _Lazy(Mapping[str, object]):
    """A mapping that computes each value when it is read.

    Without *names*, every name is a key, so that the value function decides.
    """

    def __init__(self, value: Callable[[str], object], names: frozenset[str] | None = None):
        self._value = value
        self._names = names

    def __getitem__(self, name: str) -> object:
        if self._names is not None and name not in self._names:
            raise KeyError(name)
        return self._value(name)

    def __contains__(self, name: object) -> bool:
        return isinstance(name, str) and (self._names is None or name in self._names)

    def __iter__(self) -> Iterator[str]:
        return iter(self._names or ())

    def __len__(self) -> int:
        return len(self._names or ())


class _Rows(Sequence[str]):
    """Table rows that are computed when a template reads them."""

    def __init__(self, rows: Callable[[], tuple[str, ...]]):
        self._make = rows
        self._rows: tuple[str, ...] | None = None

    def _all(self) -> tuple[str, ...]:
        if self._rows is None:
            self._rows = self._make()
        return self._rows

    def __getitem__(self, index):
        return self._all()[index]

    def __len__(self) -> int:
        return len(self._all())


class ProseRenderer:
    """Render prose fields for one configured architecture."""

    def __init__(self, architecture: ConfiguredArchitecture) -> None:
        configuration = architecture.configuration
        if configuration.kind is ConfigurationKind.PARTIAL and (
            not configuration.additional_extensions
            or any(item.presence is Presence.PROHIBITED for item in configuration.extensions)
        ):
            raise DataError(
                f"{configuration.name}: prose needs a partial configuration that allows additional"
                " extensions and prohibits none"
            )
        self._architecture = architecture
        database = architecture.database
        self._catalog = {extension.name: extension.version_set for extension in database.extensions}
        self._implemented = self._implemented_versions()
        full = configuration.kind is ConfigurationKind.FULL
        self._context = EvaluationContext(
            extensions={
                name: versions[0].version
                for name, versions in self._implemented.items()
                if len(versions) == 1
            },
            parameters=configuration.params,
            version_sets=self._catalog,
            closed_world_extensions=full,
            closed_world_parameters=full,
            xlen=configuration.mxlen,
        )
        self._label = ""
        self._values = {
            "extensions": _Lazy(self.extension),
            "extension_queries": _Lazy(
                lambda name: self.extension("S", "> 1.9.1"), frozenset({"S_gt_1_9_1"})
            ),
            "params": _Lazy(self.parameter),
            "derived": _Lazy(lambda name: _DERIVED[name](self), frozenset(_DERIVED)),
            "exception_code_rows": _Rows(lambda: self._code_rows(database.exception_codes)),
            "interrupt_code_rows": _Rows(lambda: self._code_rows(database.interrupt_codes)),
        }

    def render(self, text: str, label: str) -> str:
        """Render the prose *text*. *label* names the field in error messages."""
        self._label = label
        source = Path(label)
        try:
            nodes = parse(text, source)
            _check_expressions(nodes, source)
            return render(nodes, self._values, source)
        except ProseError:
            raise
        except (DataError, RecursionError, TypeError, ValueError) as error:
            raise ProseError(f"{label}: {error}") from error

    def error(self, message: str) -> ProseError:
        return ProseError(f"{self._label}: {message}")

    def extension(self, name: str, requirement: str | None = None) -> bool:
        """Return True if the configuration implements *name*, with *requirement* if given."""
        versions = self._implemented.get(name, ())
        if not versions:
            return self._required(name, requirement)
        if requirement is None:
            return True
        requirements = parse_version_requirements(requirement)
        matches = [
            all(req.matches(item.version, versions=self._catalog.get(name)) for req in requirements)
            for item in versions
        ]
        partial = self._architecture.configuration.kind is ConfigurationKind.PARTIAL
        return all(matches) if partial else any(matches)

    def _required(self, name: str, requirement: str | None) -> bool:
        """Return True if the configuration's requirements make *name* mandatory."""
        configuration = self._architecture.configuration
        if configuration.requirements is True or name not in self._catalog:
            return False
        presence = self._architecture.extension_presence(name, requirement)
        return presence is QueryPresence.MANDATORY

    def parameter(self, name: str) -> object:
        params = self._architecture.configuration.params
        if name in params:
            return params[name]
        if not self.parameter_can_exist(name):
            raise self.error(f"parameter {name} is unavailable in prose configuration")
        return UNKNOWN

    def parameter_can_exist(self, name: str) -> bool:
        if name in self._architecture.configuration.params:
            return True
        try:
            record = self._architecture.database.parameter(name)
        except ObjectNotFoundError:
            return False
        return self._possible(record)

    def integer_parameter(self, name: str) -> int:
        value = self.parameter(name)
        if type(value) is not int:
            raise self.error(f"parameter {name} must be an integer; got {value!r}")
        return value

    def _possible(self, record: Record) -> bool:
        condition = record.defined_by
        if condition.has_unresolved:
            raise DataError(f"{record.path}: unresolved IDL in prose input condition")
        if self._architecture.configuration.requirements is not True:
            # Requirements can rule records out, so ask the solver.
            presence = self._architecture.condition_presence(condition)
            return presence is not QueryPresence.ABSENT
        return condition.evaluate(self._context) is not TruthValue.FALSE

    def _code_rows(self, codes) -> tuple[str, ...]:
        possible = (code for code in codes if self._possible(code))
        return tuple(
            f"! {code.number} ! {code.name}" for code in sorted(possible, key=lambda c: c.number)
        )

    def _implemented_versions(self) -> dict[str, tuple[ExtensionVersion, ...]]:
        configuration = self._architecture.configuration
        implemented = {}
        for selection in configuration.extensions:
            if selection.presence is not Presence.MANDATORY:
                continue
            versions = self._catalog.get(selection.name)
            if versions is None:
                raise DataError(f"No extension {selection.name!r} for prose configuration")
            matching = tuple(
                version
                for version in versions
                if all(
                    req.matches(version.version, versions=versions)
                    for req in selection.requirements
                )
            )
            if not matching or (
                configuration.kind is ConfigurationKind.FULL and len(matching) != 1
            ):
                raise DataError(f"Non-concrete prose extension selection {selection.name!r}")
            implemented[selection.name] = matching
        return implemented


_MODE_XLENS = (("S", "SXLEN"), ("U", "UXLEN"), ("H", "VSXLEN"), ("H", "VUXLEN"))


def _has_xlen_32(renderer: ProseRenderer) -> bool:
    configuration = renderer._architecture.configuration
    if configuration.mxlen != 64:
        return True
    full = configuration.kind is ConfigurationKind.FULL
    for extension, name in _MODE_XLENS:
        if not renderer.extension(extension):
            if full:
                continue
            return True
        value = renderer.parameter(name)
        if value is UNKNOWN:
            return True
        if not isinstance(value, Sequence) or isinstance(value, str):
            raise renderer.error(f"parameter {name} must be a list of widths; got {value!r}")
        if 32 in value:
            return True
    return False


def _va_size(renderer: ProseRenderer) -> int:
    if renderer.extension("Sv57"):
        return 57
    return 48 if renderer.extension("Sv48") else 39


def _cache_block_spans_regions(renderer: ProseRenderer) -> bool:
    """Return True if a cache block can be larger than a PMP or PMA region.

    Without PMP entries, only PMA regions apply. Without all values, the result is True.
    """
    names = ["CACHE_BLOCK_SIZE", "PMA_GRANULARITY"]
    if renderer.parameter_can_exist("PMP_GRANULARITY"):
        names.append("PMP_GRANULARITY")
    if any(renderer.parameter(name) is UNKNOWN for name in names):
        return True
    block, *granularities = (renderer.integer_parameter(name) for name in names)
    if block <= 0:
        raise renderer.error(f"parameter CACHE_BLOCK_SIZE must be positive; got {block}")
    return block.bit_length() - 1 > min(granularities)


_DERIVED: dict[str, Callable[[ProseRenderer], object]] = {
    "has_xlen_32": _has_xlen_32,
    "va_size": _va_size,
    "cache_block_spans_regions": _cache_block_spans_regions,
}


def _check_expressions(nodes, source: Path) -> None:
    """Reject unsupported expressions, also in branches that are not active."""
    for node in nodes:
        expressions: list[str] = []
        if isinstance(node, Expression):
            expressions.append(node.value)
        elif isinstance(node, If):
            for condition, body in node.branches:
                if condition is not None:
                    expressions.append(condition)
                _check_expressions(body, source)
        elif isinstance(node, For):
            expressions.append(node.values)
            _check_expressions(node.body, source)
        for expression in expressions:
            try:
                tree = ast.parse(expression, mode="eval")
            except (SyntaxError, RecursionError) as error:
                raise LayoutError(f"{source}: invalid prose expression {expression!r}") from error
            if any(
                not isinstance(part, _ALLOWED_AST)
                or (isinstance(part, ast.Attribute) and part.attr.startswith("_"))
                or (isinstance(part, ast.Constant) and type(part.value) not in (int, bool, str))
                for part in ast.walk(tree)
            ):
                raise LayoutError(f"{source}: unsupported prose expression {expression!r}")
