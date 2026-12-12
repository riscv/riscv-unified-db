# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Immutable configuration inputs, independent of architecture solving."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from os import PathLike
from pathlib import Path
from typing import Any

from ruamel.yaml.error import YAMLError

from riscv_udb.copies import plain_copy, read_only_copy
from riscv_udb.database.schema import SchemaStore
from riscv_udb.errors import DataError
from riscv_udb.resources import package_data_root
from riscv_udb.source import SourceMap, parse_yaml, synthetic_source_map
from riscv_udb.versions import Version, VersionRequirement, parse_version_requirements


class ConfigurationError(DataError):
    """A configuration input is invalid."""


class ConfigurationKind(StrEnum):
    UNCONFIGURED = "unconfigured"
    PARTIAL = "partially configured"
    FULL = "fully configured"


class Presence(StrEnum):
    MANDATORY = "mandatory"
    OPTIONAL = "optional"
    PROHIBITED = "prohibited"


@dataclass(frozen=True, slots=True)
class ExtensionSelection:
    name: str
    requirements: tuple[VersionRequirement, ...]
    presence: Presence

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name:
            raise ConfigurationError("Extension selection name must be a non-empty string")
        object.__setattr__(self, "requirements", parse_version_requirements(self.requirements))
        object.__setattr__(self, "presence", Presence(self.presence))


STANDARD_CONFIGURATIONS = ("_", "rv32", "rv64")


def bundled_configurations() -> dict[str, str]:
    """Map each bundled configuration name to its path under the package data root.

    The names are the standard configurations, then one for each profile (for example
    ``RVA23U64``).
    """
    names = {name: f"cfgs/{name}.yaml" for name in STANDARD_CONFIGURATIONS}
    profiles = package_data_root().joinpath("cfgs", "profile")
    for name in sorted(path.name for path in profiles.iterdir() if path.name.endswith(".yaml")):
        names[name.removesuffix(".yaml")] = f"cfgs/profile/{name}"
    return names


@dataclass(frozen=True, slots=True, init=False)
class Configuration:
    """A validated configuration declaration; satisfiability is a separate step.

    All filesystem inputs are explicit. ``arch_overlay`` and ``compatible``
    are retained declarations; opening a config never follows either implicitly.
    """

    name: str
    kind: ConfigurationKind
    extensions: tuple[ExtensionSelection, ...]
    params: Mapping[str, Any]
    requirements: Any
    additional_extensions: bool
    sources: SourceMap = field(repr=False, compare=False)
    source_text: str | None = field(repr=False, compare=False)
    _data: Mapping[str, Any] = field(repr=False)
    _package_document: Path | None = field(repr=False, compare=False)

    def __init__(
        self,
        data: Mapping[str, Any],
        *,
        source: str | SourceMap = "<configuration>",
        source_text: str | None = None,
        schema_store: SchemaStore | None = None,
    ) -> None:
        if not isinstance(data, Mapping):
            raise ConfigurationError(f"{source}: configuration must be a mapping")
        if source_text is not None and not isinstance(source_text, str):
            raise ConfigurationError("Configuration source_text must be a string or None")
        sources = source if isinstance(source, SourceMap) else synthetic_source_map(source, data)
        copied = plain_copy(data)

        def fail(message: str, *path: str | int) -> None:
            span = sources.nearest(*path)
            location = span.label if span is not None else sources.document
            raise ConfigurationError(f"{location}: {message}")

        # Also accept [name, exact-version] pairs in full configs.
        implemented = copied.get("implemented_extensions")
        if isinstance(implemented, list):
            copied["implemented_extensions"] = [
                {"name": item[0], "version": item[1]}
                if isinstance(item, list) and len(item) == 2
                else item
                for item in implemented
            ]
        try:
            store = schema_store or SchemaStore(package_data_root().joinpath("spec", "schemas"))
            store.validate(copied, source=sources)
        except DataError as error:
            raise ConfigurationError(str(error)) from error
        kind = ConfigurationKind(copied["type"])
        params = copied.get("params", {})
        for name, value in params.items():
            if not isinstance(name, str) or not name:
                fail("parameter names must be non-empty strings", "params")
            if not _parameter_value(value):
                fail(
                    "parameter value must be an integer, boolean, string, or flat array",
                    "params",
                    name,
                )
        if "MXLEN" in params and (
            type(params["MXLEN"]) is not int or params["MXLEN"] not in (32, 64)
        ):
            fail("MXLEN must be 32 or 64", "params", "MXLEN")
        if kind is ConfigurationKind.FULL and "MXLEN" not in params:
            fail("fully configured architectures require MXLEN", "params")

        selections: list[ExtensionSelection] = []
        groups = (
            (("implemented_extensions", Presence.MANDATORY),)
            if kind is ConfigurationKind.FULL
            else (
                ("mandatory_extensions", Presence.MANDATORY),
                ("non_mandatory_extensions", Presence.OPTIONAL),
                ("prohibited_extensions", Presence.PROHIBITED),
            )
        )
        for key, presence in groups:
            seen: set[str] = set()
            for index, item in enumerate(copied.get(key, [])):
                name = item["name"]
                if name in seen:
                    fail(f"duplicate extension {name!r} in {key}", key, index)
                seen.add(name)
                try:
                    if kind is ConfigurationKind.FULL:
                        text = item["version"].strip()
                        version = Version.parse(text[1:].strip() if text.startswith("=") else text)
                        requirements = parse_version_requirements(f"= {version}")
                    else:
                        requirements = parse_version_requirements(item.get("version"))
                except (ValueError, TypeError) as error:
                    fail(str(error), key, index, "version")
                selections.append(ExtensionSelection(name, requirements, presence))

        object.__setattr__(self, "name", copied["name"])
        object.__setattr__(self, "kind", kind)
        object.__setattr__(self, "extensions", tuple(selections))
        object.__setattr__(self, "params", read_only_copy(params))
        object.__setattr__(self, "requirements", read_only_copy(copied.get("requirements", True)))
        object.__setattr__(
            self,
            "additional_extensions",
            kind is not ConfigurationKind.FULL and copied.get("additional_extensions", True),
        )
        object.__setattr__(self, "sources", sources)
        object.__setattr__(self, "source_text", source_text)
        object.__setattr__(self, "_data", read_only_copy(copied))
        object.__setattr__(self, "_package_document", None)

    @classmethod
    def from_yaml(
        cls, text: str, *, source: str = "<configuration>", schema_store: SchemaStore | None = None
    ) -> Configuration:
        try:
            parsed = parse_yaml(text, source=source)
            return cls(
                parsed.value,
                source=parsed.sources,
                source_text=text,
                schema_store=schema_store,
            )
        except DataError as error:
            raise ConfigurationError(str(error)) from error
        except (YAMLError, ValueError) as error:
            raise ConfigurationError(f"{source}: cannot parse configuration: {error}") from error

    @classmethod
    def load(
        cls, source: str | PathLike[str], *, schema_store: SchemaStore | None = None
    ) -> Configuration:
        """Load a bundled configuration (``_``, ``rv32``, ``rv64``, or a profile name such as
        ``RVA23U64``) or a configuration file."""
        bundled = bundled_configurations().get(source) if isinstance(source, str) else None
        if bundled is not None:
            return cls._from_package(bundled)
        path = Path(source)
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise ConfigurationError(f"{path}: cannot read configuration: {error}") from error
        return cls.from_yaml(text, source=str(path), schema_store=schema_store)

    @property
    def mxlen(self) -> int | None:
        """Declared or necessarily inferred machine width, otherwise unknown."""
        explicit = self.params.get("MXLEN")
        if explicit is not None:
            return explicit
        for name in ("UXLEN", "SXLEN", "VSXLEN", "VUXLEN"):
            value = self.params.get(name)
            if value == 64 or (isinstance(value, tuple) and 64 in value):
                return 64
        return 64 if _requires_64(self.requirements) else None

    @property
    def overlay(self) -> str | None:
        return self._data.get("arch_overlay")

    @property
    def compatible(self) -> tuple[str, ...]:
        value = self._data.get("compatible", ())
        return (value,) if isinstance(value, str) else tuple(value)

    def load_compatible(
        self, pointer: str, *, schema_store: SchemaStore | None = None
    ) -> Configuration:
        """Load the configuration that the ``compatible`` *pointer* names.

        A pointer is the name of a configuration under ``cfgs/`` (for example
        ``profile/RVA23U64``) or a path to a configuration file. A path must end in ``.yaml``
        or ``.yml``, be absolute, or start with ``./`` or ``../``; a relative path is taken
        from the directory of this configuration's file.
        """
        root = package_data_root()
        path = Path(pointer)
        parts = pointer.split("/")
        is_file_name = pointer.endswith((".yaml", ".yml"))
        if (
            not is_file_name
            and not path.is_absolute()
            and all(part not in ("", ".", "..") for part in parts)
        ):
            named = root.joinpath("cfgs", *parts[:-1], f"{parts[-1]}.yaml")
            if named.is_file():
                return Configuration._from_package(
                    f"cfgs/{pointer}.yaml", schema_store=schema_store
                )
        if not (is_file_name or path.is_absolute() or pointer.startswith(("./", "../"))):
            raise ConfigurationError(
                f"cannot resolve compatible pointer {pointer!r}: it is not a configuration under"
                " cfgs/ and not a file path (a .yaml or .yml name, an absolute path, or a path"
                " that starts with ./ or ../)"
            )
        if not path.is_absolute():
            path = self.document_path().parent / path
        return Configuration.load(path, schema_store=schema_store)

    @classmethod
    def _from_package(
        cls, relative: str, *, schema_store: SchemaStore | None = None
    ) -> Configuration:
        """Load the bundled configuration file *relative* to the package data root."""
        packaged = package_data_root().joinpath(relative)
        configuration = cls.from_yaml(
            packaged.read_text(encoding="utf-8"), source=relative, schema_store=schema_store
        )
        object.__setattr__(configuration, "_package_document", Path(str(packaged)))
        return configuration

    def document_path(self) -> Path:
        """Return the file this configuration came from.

        A bundled configuration (loaded by name) uses its file in the package, even when the
        working directory has a file at the same relative path. Any other configuration uses
        its source path as given.
        """
        if self._package_document is not None:
            return self._package_document
        return Path(self.sources.document)

    def to_dict(self) -> dict[str, Any]:
        return plain_copy(self._data)


def _parameter_value(value: Any) -> bool:
    return type(value) in (str, int, bool) or (
        isinstance(value, list) and all(type(item) in (str, int, bool) for item in value)
    )


def _requires_64(condition: Any) -> bool:
    if not isinstance(condition, Mapping):
        return False
    if "allOf" in condition:
        return any(_requires_64(child) for child in condition["allOf"])
    if "anyOf" in condition:
        children = condition["anyOf"]
        return bool(children) and all(_requires_64(child) for child in children)
    if "param" in condition:
        return _requires_64(condition["param"])
    return condition.get("name") in ("UXLEN", "SXLEN", "VSXLEN", "VUXLEN") and (
        condition.get("equal") == 64 or condition.get("includes") == 64
    )
