# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Captured, immutable configured-prose inputs; no renderer or solver."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from typing import TYPE_CHECKING

from udb.architecture.configuration import Configuration, ConfigurationKind, Presence
from udb.conditions.expressions import (
    EvaluationContext,
    TruthValue,
    parse_condition,
)
from udb.database.database import Database, Record, _freeze
from udb.errors import DataError
from udb.source import SourceSpan
from udb.versions import ExtensionVersion, ExtensionVersionSet, parse_version_requirements

if TYPE_CHECKING:
    from udb.architecture.configured import ConfiguredArchitecture


class ParameterState(Enum):
    UNKNOWN = "unknown"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class CapturedFailure:
    """An upstream query failed; retain its exact class and message."""

    error_class: str
    message: str


@dataclass(frozen=True, slots=True)
class CodeRecord:
    """An exception or interrupt code, as in the ``exception_code_rows`` tables."""

    num: int
    name: str

    def __post_init__(self) -> None:
        if type(self.num) is not int or self.num < 0 or not isinstance(self.name, str):
            raise DataError("Prose code records require a nonnegative integer and string name")


@dataclass(frozen=True, slots=True)
class CapturedProse:
    """A scalar and original provenance, never a filename to reopen."""

    text: str
    source: str = "<prose>"
    path: tuple[str | int, ...] = ()
    span: SourceSpan | None = None
    source_text: str | None = field(default=None, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.text, str) or not isinstance(self.source, str):
            raise DataError("Captured prose text and source must be strings")
        if not all(type(item) in (str, int) for item in self.path):
            raise DataError("Captured prose field paths contain strings or integers")
        object.__setattr__(self, "path", tuple(self.path))

    @classmethod
    def from_record(cls, database: Database, record: Record, *path: str | int) -> CapturedProse:
        value: object = record.data
        try:
            for item in path:
                if type(item) not in (str, int) or (
                    not isinstance(value, Mapping)
                    and not (isinstance(value, tuple) and type(item) is int and item >= 0)
                ):
                    raise KeyError(item)
                value = value[item]
        except (KeyError, IndexError, TypeError) as error:
            raise DataError(f"{record.path}: invalid prose field path {path!r}") from error
        if not isinstance(value, str):
            raise DataError(f"{record.path}: prose field {path!r} is not a string")
        span = record.source_at(*path)
        original = None
        if span is not None:
            try:
                original = database.source_text(span.source, layer=span.layer)
            except DataError as error:
                raise DataError(
                    f"{span.label}: cannot capture prose field {path!r}: {error}"
                ) from error
        return cls(value, str(record.path), path, span, original)

    @property
    def label(self) -> str:
        origin = self.span.label if self.span is not None else self.source
        pointer = "/".join(str(item).replace("~", "~0").replace("/", "~1") for item in self.path)
        return origin + (f"#/{pointer}" if pointer else "")


@dataclass(frozen=True, slots=True)
class ProseInputs:
    """Explicit projection of a configuration for text generation.

    Extension facts distinguish known implementation from symbolic possibility.
    Captured failures are raised only if a template consumes that input.
    """

    configuration: str
    parameters: Mapping[str, object] = field(default_factory=dict)
    extensions: Mapping[str, bool] = field(default_factory=dict)
    possible_xlens: tuple[int, ...] | CapturedFailure = (32, 64)
    exception_codes: tuple[CodeRecord, ...] | CapturedFailure = ()
    interrupt_codes: tuple[CodeRecord, ...] | CapturedFailure = ()
    selected_versions: Mapping[str, tuple[ExtensionVersion, ...]] = field(default_factory=dict)
    kind: ConfigurationKind = ConfigurationKind.UNCONFIGURED
    configuration_source: str | None = field(default=None, repr=False)
    parameter_sources: Mapping[str, SourceSpan] = field(default_factory=dict, repr=False)
    version_sets: Mapping[str, ExtensionVersionSet] = field(default_factory=dict, repr=False)

    def __post_init__(self) -> None:
        if not isinstance(self.configuration, str):
            raise DataError("Prose configuration label must be a string")
        if not all(isinstance(key, str) for key in self.parameters):
            raise DataError("Prose parameter names must be strings")
        for value in self.parameters.values():
            if (
                type(value) not in (str, int, bool, type(None))
                and not isinstance(value, ParameterState)
                and not (
                    isinstance(value, Sequence)
                    and not isinstance(value, str | bytes)
                    and all(type(item) in (str, int, bool) for item in value)
                )
            ):
                raise DataError("Prose parameters must be captured scalars, flat arrays, or states")
        if not all(
            isinstance(key, str) and type(value) is bool for key, value in self.extensions.items()
        ):
            raise DataError("Prose extension facts must be named booleans")
        object.__setattr__(self, "parameters", _freeze(self.parameters))
        object.__setattr__(self, "extensions", _freeze(self.extensions))
        object.__setattr__(self, "selected_versions", _freeze(self.selected_versions))
        object.__setattr__(self, "parameter_sources", _freeze(self.parameter_sources))
        object.__setattr__(self, "version_sets", _freeze(self.version_sets))
        object.__setattr__(self, "kind", ConfigurationKind(self.kind))
        for name in ("exception_codes", "interrupt_codes"):
            value = getattr(self, name)
            if not isinstance(value, CapturedFailure):
                if not isinstance(value, Sequence) or any(
                    not isinstance(code, CodeRecord) for code in value
                ):
                    raise DataError(f"{name} must contain typed CodeRecord inputs")
                if len(value) > 1024:
                    raise DataError(f"{name} exceeds 1024 records")
                object.__setattr__(self, name, tuple(sorted(value, key=lambda code: code.num)))
        if not isinstance(self.possible_xlens, CapturedFailure):
            if not isinstance(self.possible_xlens, Sequence) or any(
                type(width) is not int or width not in (32, 64) for width in self.possible_xlens
            ):
                raise DataError("Possible XLENs must be a sequence of 32 and/or 64")
            object.__setattr__(self, "possible_xlens", tuple(self.possible_xlens))

    def extension(self, name: str, requirement: str | None = None) -> bool:
        key = name + (f"@{requirement}" if requirement else "")
        if key in self.extensions:
            return self.extensions[key]
        versions = self.selected_versions.get(name, ())
        if not versions:
            if requirement is not None and self.extensions.get(name) is True:
                raise DataError(f"Missing captured version predicate {key!r}")
            return False
        if requirement is None:
            return True
        requirements = parse_version_requirements(requirement)
        matches = [
            all(
                req.matches(version.version, versions=self.version_sets.get(name))
                for req in requirements
            )
            for version in versions
        ]
        return all(matches) if self.kind is ConfigurationKind.PARTIAL else any(matches)

    @classmethod
    def from_architecture(cls, architecture: ConfiguredArchitecture) -> ProseInputs:
        """Project declarations, not global satisfiability; prose is not validation."""
        return cls.from_database(architecture.database, architecture.configuration)

    @classmethod
    def from_database(cls, database: Database, configuration: Configuration) -> ProseInputs:
        """Capture source conditions with existing version/condition machinery.

        Deliberately does not validate architectural consistency or infer additional
        implemented extensions. Call the existing architecture checker separately.
        """
        if configuration.kind is ConfigurationKind.PARTIAL and (
            configuration.requirements is not True
            or not configuration.additional_extensions
            or any(
                selection.presence is Presence.PROHIBITED for selection in configuration.extensions
            )
        ):
            raise DataError(
                "Restricted partial configurations require explicitly captured prose "
                "parameter/code availability; declaration-only projection is insufficient"
            )
        catalog = {extension.name: extension.version_set for extension in database.extensions}
        selected: dict[str, tuple[ExtensionVersion, ...]] = {}
        prohibited: set[str] = set()
        for selection in configuration.extensions:
            if selection.presence is Presence.PROHIBITED:
                prohibited.add(selection.name)
            elif selection.presence is Presence.MANDATORY:
                versions = catalog.get(selection.name)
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
                selected[selection.name] = matching
        full = configuration.kind is ConfigurationKind.FULL
        context = EvaluationContext(
            extensions={
                name: versions[0].version
                for name, versions in selected.items()
                if len(versions) == 1
            },
            parameters=configuration.params,
            version_sets=catalog,
            closed_world_extensions=full,
            closed_world_parameters=full,
            xlen=configuration.mxlen,
        )

        def available(record: Record) -> bool:
            condition = parse_condition(record.data.get("definedBy", True))
            if condition.has_unresolved:
                raise DataError(f"{record.path}: unresolved IDL in prose input condition")
            # Existing evaluator handles constants, versions, parameters and XLEN.
            return condition.evaluate(context) is not TruthValue.FALSE

        parameters = {}
        parameter_sources = {}
        for parameter in database.objects("parameter"):
            if parameter.name in configuration.params:
                parameters[parameter.name] = configuration.params[parameter.name]
                span = configuration.sources.at("params", parameter.name)
            else:
                parameters[parameter.name] = (
                    ParameterState.UNKNOWN if available(parameter) else ParameterState.UNAVAILABLE
                )
                span = parameter.source_at("definedBy")
            if span is not None:
                parameter_sources[parameter.name] = span

        def codes(kind: str) -> tuple[CodeRecord, ...]:
            return tuple(
                CodeRecord(record.data["num"], record.name)
                for record in database.objects(kind)
                if available(record)
            )

        mxlen = configuration.mxlen
        widths: tuple[int, ...] | CapturedFailure = (32, 64) if mxlen is None else (mxlen,)
        if mxlen == 64:
            for extension, parameter in (
                ("S", "SXLEN"),
                ("U", "UXLEN"),
                ("H", "VSXLEN"),
                ("H", "VUXLEN"),
            ):
                if extension in prohibited or (full and extension not in selected):
                    continue
                if not full and (
                    extension not in selected or parameter not in configuration.params
                ):
                    widths = (32, 64)
                    break
                value = configuration.params.get(parameter)
                if value is None:
                    widths = CapturedFailure("NoMethodError", "undefined method 'size' for nil")
                    break
                if not isinstance(value, Sequence) or isinstance(value, str | bytes):
                    widths = CapturedFailure("TypeError", f"{parameter} must be a width sequence")
                    break
                if len(value) > 1:
                    widths = (32, 64)
                    break
        return cls(
            configuration.name,
            parameters,
            possible_xlens=widths,
            exception_codes=codes("exception_code"),
            interrupt_codes=codes("interrupt_code"),
            selected_versions=selected,
            kind=configuration.kind,
            configuration_source=configuration.source_text,
            parameter_sources=parameter_sources,
            version_sets=catalog,
        )
