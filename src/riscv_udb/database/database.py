# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""UnifiedDB records and the databases that hold them.

``Database`` is the public, resolved database: overlays are applied and ``$inherits`` is
expanded. ``SourceDatabase`` reads the source YAML tree. Only repository tools use it.
"""

from __future__ import annotations

import threading
from collections.abc import Iterator, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from functools import cached_property
from importlib import metadata
from os import PathLike
from pathlib import Path, PurePosixPath
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from ruamel.yaml.error import YAMLError

from riscv_udb.copies import plain_copy, read_only_copy
from riscv_udb.database.references import Reference, ResolvedNode, classify_reference
from riscv_udb.database.resolver import YamlResolver
from riscv_udb.database.schema import SchemaError, SchemaStore
from riscv_udb.errors import (
    DataError,
    ObjectNotFoundError,
    ReferenceError,
    ResolutionError,
    UnknownKindError,
)
from riscv_udb.resources import package_data_root
from riscv_udb.source import (
    IdlSourceProvider,
    ParsedYaml,
    SourceMap,
    SourceSpan,
    SourceText,
    merge_patch_with_sources,
    parse_yaml,
)
from riscv_udb.versions import ExtensionVersion, ExtensionVersionSet, VersionLike

if TYPE_CHECKING:
    from riscv_udb.architecture.configuration import Configuration
    from riscv_udb.architecture.configured import ConfiguredArchitecture
    from riscv_udb.conditions.expressions import Condition
    from riscv_udb.progress import ProgressCallback

_KIND_DIRECTORIES = {
    "csr": "csr",
    "exception_code": "exception_code",
    "extension": "ext",
    "instruction": "inst",
    "interrupt_code": "interrupt_code",
    "parameter": "param",
    "profile": "profile",
    "profile family": "profile_family",
    "profile release": "profile_release",
    "register_file": "register_file",
}

_ALIASES = {
    "csrs": "csr",
    "ext": "extension",
    "extensions": "extension",
    "inst": "instruction",
    "instructions": "instruction",
    "params": "parameter",
    "parameters": "parameter",
    "profiles": "profile",
    "profile_families": "profile family",
    "profile_family": "profile family",
    "profile_release": "profile release",
    "profile_releases": "profile release",
}


@dataclass(frozen=True, slots=True)
class Record(Mapping[Any, Any]):
    """One top-level UDB YAML document.

    The typed properties cover the fields that most kinds share. Mapping access gives every
    field of the YAML document.
    """

    name: str
    kind: str
    path: PurePosixPath
    data: Mapping[Any, Any] = field(repr=False)
    sources: SourceMap | None = field(default=None, repr=False, compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.data, Mapping):
            raise DataError("Record data must be a mapping")
        if self.data.get("name") != self.name:
            raise DataError(
                f"Record name {self.name!r} does not match data name {self.data.get('name')!r}"
            )
        if self.data.get("kind") != self.kind:
            raise DataError(
                f"Record kind {self.kind!r} does not match data kind {self.data.get('kind')!r}"
            )
        object.__setattr__(self, "data", read_only_copy(self.data))

    def __getitem__(self, key: Any) -> Any:
        return self.data[key]

    def __iter__(self) -> Iterator[Any]:
        return iter(self.data)

    def __len__(self) -> int:
        return len(self.data)

    def to_dict(self) -> dict[Any, Any]:
        """Return a copy of this record's YAML data as plain dicts and lists."""
        return plain_copy(self.data)

    def source_at(self, *path: str | int) -> SourceSpan | None:
        """Return the exact original YAML span defining a field."""
        return None if self.sources is None else self.sources.at(*path)

    @property
    def long_name(self) -> str | None:
        """The human-readable name, if the record has one."""
        value = self.data.get("long_name")
        return value if isinstance(value, str) else None

    @property
    def description(self) -> str | None:
        """The AsciiDoc description, if the record has a single text description."""
        value = self.data.get("description")
        return value if isinstance(value, str) else None


class _Defined(Record):
    """A record with a ``definedBy`` condition."""

    @property
    def defined_by(self) -> Condition:
        """The condition under which this record exists."""
        from riscv_udb.conditions.expressions import parse_condition

        value = self.data.get("definedBy", True)
        if isinstance(value, str):
            value = {"extension": {"name": value}}
        return parse_condition(value)


class Extension(Record):
    """An extension."""

    @property
    def version_set(self) -> ExtensionVersionSet:
        """Return this extension's immutable, numerically ordered releases."""
        values = self.data.get("versions")
        if not isinstance(values, Sequence) or isinstance(values, str | bytes):
            raise DataError(f"Extension {self.name!r} has no valid versions sequence")
        try:
            return ExtensionVersionSet.from_metadata(self.name, values)
        except (TypeError, ValueError) as error:
            raise DataError(
                f"Extension {self.name!r} has invalid version metadata: {error}"
            ) from error

    @property
    def versions(self) -> tuple[ExtensionVersion, ...]:
        return self.version_set.versions

    def version(self, value: VersionLike) -> ExtensionVersion:
        """Return an exact release by version."""
        try:
            result = self.version_set.get(value)
        except (TypeError, ValueError) as error:
            raise ObjectNotFoundError(
                f"Invalid version {value!r} requested for extension {self.name!r}"
            ) from error
        if result is None:
            raise ObjectNotFoundError(f"Extension {self.name!r} has no version {value!r}")
        return result

    def compatible_versions(self, value: VersionLike) -> tuple[ExtensionVersion, ...]:
        """Return releases compatible with the requested version boundary."""
        return self.version_set.compatible_versions(value)

    @property
    def ratified_versions(self) -> tuple[ExtensionVersion, ...]:
        return tuple(version for version in self.versions if version.state == "ratified")

    @property
    def min_version(self) -> ExtensionVersion:
        if not self.versions:
            raise DataError(f"Extension {self.name!r} has no versions")
        return self.versions[0]

    @property
    def max_version(self) -> ExtensionVersion:
        if not self.versions:
            raise DataError(f"Extension {self.name!r} has no versions")
        return self.versions[-1]

    @property
    def min_ratified_version(self) -> ExtensionVersion | None:
        return self.ratified_versions[0] if self.ratified_versions else None


class Instruction(_Defined):
    """An instruction."""


class Csr(_Defined):
    """A control and status register."""


class Parameter(_Defined):
    """An architecture parameter."""

    @property
    def schema(self) -> Mapping[str, Any]:
        """The JSON Schema of the parameter value."""
        return self.data["schema"]


class _Code(_Defined):
    @property
    def number(self) -> int:
        return self.data["num"]

    @property
    def display_name(self) -> str:
        return self.data["display_name"]


class ExceptionCode(_Code):
    """A synchronous exception code."""


class InterruptCode(_Code):
    """An interrupt code."""


class RegisterFile(_Defined):
    """An architectural register file, for example the integer registers."""


class Profile(Record):
    """A profile."""


class ProfileFamily(Record):
    """A profile family."""


class ProfileRelease(Record):
    """A profile release."""


_RECORD_TYPES: dict[str, type[Record]] = {
    "csr": Csr,
    "exception_code": ExceptionCode,
    "extension": Extension,
    "instruction": Instruction,
    "interrupt_code": InterruptCode,
    "parameter": Parameter,
    "profile": Profile,
    "profile family": ProfileFamily,
    "profile release": ProfileRelease,
    "register_file": RegisterFile,
}


_bundled: Database | None = None
_bundled_lock = threading.Lock()


class _Records:
    """Record queries shared by the source and resolved databases."""

    def __init__(self, *, schemas_root: Any | None = None) -> None:
        self._schemas_root = schemas_root
        self._objects: dict[str, tuple[Record, ...]] = {}
        self._object_maps: dict[str, Mapping[str, Record]] = {}

    @property
    def schemas_root(self) -> Any | None:
        """The schema resource or path associated with this database, if any."""
        return self._schemas_root

    @property
    def kinds(self) -> tuple[str, ...]:
        return tuple(sorted(_KIND_DIRECTORIES))

    def objects(self, kind: str | None = None) -> tuple[Record, ...]:
        """Return records of *kind*, or every record when *kind* is omitted."""
        if kind is None:
            return tuple(obj for known_kind in self.kinds for obj in self.objects(known_kind))

        canonical_kind = self._canonical_kind(kind)
        if canonical_kind not in self._objects:
            self._load_kind(canonical_kind)
        return self._objects[canonical_kind]

    def get(self, kind: str, name: str) -> Record:
        """Return a named record, raising a descriptive error when absent."""
        canonical_kind = self._canonical_kind(kind)
        if canonical_kind not in self._object_maps:
            self._load_kind(canonical_kind)
        try:
            return self._object_maps[canonical_kind][name]
        except KeyError as error:
            raise ObjectNotFoundError(f"No {canonical_kind!r} object named {name!r}") from error

    @property
    def extensions(self) -> tuple[Extension, ...]:
        return self.objects("extension")  # type: ignore[return-value]

    @property
    def instructions(self) -> tuple[Instruction, ...]:
        return self.objects("instruction")  # type: ignore[return-value]

    @property
    def csrs(self) -> tuple[Csr, ...]:
        return self.objects("csr")  # type: ignore[return-value]

    @property
    def parameters(self) -> tuple[Parameter, ...]:
        return self.objects("parameter")  # type: ignore[return-value]

    @property
    def exception_codes(self) -> tuple[ExceptionCode, ...]:
        return self.objects("exception_code")  # type: ignore[return-value]

    @property
    def interrupt_codes(self) -> tuple[InterruptCode, ...]:
        return self.objects("interrupt_code")  # type: ignore[return-value]

    @property
    def register_files(self) -> tuple[RegisterFile, ...]:
        return self.objects("register_file")  # type: ignore[return-value]

    @property
    def profiles(self) -> tuple[Profile, ...]:
        return self.objects("profile")  # type: ignore[return-value]

    @property
    def profile_families(self) -> tuple[ProfileFamily, ...]:
        return self.objects("profile family")  # type: ignore[return-value]

    @property
    def profile_releases(self) -> tuple[ProfileRelease, ...]:
        return self.objects("profile release")  # type: ignore[return-value]

    def extension(self, name: str) -> Extension:
        return self.get("extension", name)  # type: ignore[return-value]

    def instruction(self, name: str) -> Instruction:
        return self.get("instruction", name)  # type: ignore[return-value]

    def csr(self, name: str) -> Csr:
        return self.get("csr", name)  # type: ignore[return-value]

    def parameter(self, name: str) -> Parameter:
        return self.get("parameter", name)  # type: ignore[return-value]

    def exception_code(self, name: str) -> ExceptionCode:
        return self.get("exception_code", name)  # type: ignore[return-value]

    def interrupt_code(self, name: str) -> InterruptCode:
        return self.get("interrupt_code", name)  # type: ignore[return-value]

    def register_file(self, name: str) -> RegisterFile:
        return self.get("register_file", name)  # type: ignore[return-value]

    def profile(self, name: str) -> Profile:
        return self.get("profile", name)  # type: ignore[return-value]

    def profile_family(self, name: str) -> ProfileFamily:
        return self.get("profile family", name)  # type: ignore[return-value]

    def profile_release(self, name: str) -> ProfileRelease:
        return self.get("profile release", name)  # type: ignore[return-value]

    def _canonical_kind(self, kind: str) -> str:
        normalized = kind.strip().lower().replace("-", "_")
        normalized = _ALIASES.get(normalized, normalized)
        if normalized not in _KIND_DIRECTORIES:
            available = ", ".join(self.kinds)
            raise UnknownKindError(f"Unknown object kind {kind!r}; available kinds: {available}")
        return normalized

    @staticmethod
    def _record_from_data(
        data: Mapping[Any, Any],
        relative_path: PurePosixPath,
        *,
        expected_kind: str,
        sources: SourceMap | None = None,
    ) -> Record:
        name = data.get("name")
        kind = data.get("kind")
        if not isinstance(name, str) or not name:
            raise DataError(f"UDB document {relative_path} has no non-empty string 'name'")
        if not isinstance(kind, str) or not kind:
            raise DataError(f"UDB document {relative_path} has no non-empty string 'kind'")
        if kind != expected_kind:
            raise DataError(
                f"UDB document {relative_path} declares kind {kind!r}; "
                f"expected {expected_kind!r} for its directory"
            )
        if PurePosixPath(relative_path).stem != name:
            raise DataError(
                f"UDB document {relative_path} declares name {name!r}; "
                "the name must match its filename"
            )

        record_type = _RECORD_TYPES.get(kind, Record)
        try:
            return record_type(name=name, kind=kind, path=relative_path, data=data, sources=sources)
        except DataError as error:
            raise DataError(f"Cannot load UDB YAML document {relative_path}: {error}") from error

    def _load_kind(self, kind: str) -> None:
        raise NotImplementedError


class SourceDatabase(_Records):
    """The source YAML tree before overlays and inheritance. Only repository tools use it."""

    def __init__(self, isa_root: Any, *, schemas_root: Any | None = None) -> None:
        super().__init__(schemas_root=schemas_root)
        self._isa_root = isa_root

    @classmethod
    def bundled(cls) -> Self:
        """Open the standard ISA and schemas from the checkout or the installed wheel."""
        try:
            data_root = package_data_root()
        except metadata.PackageNotFoundError as error:
            raise DataError("The installed riscv-udb distribution could not be located") from error
        isa_root = data_root.joinpath("spec", "std", "isa")
        if not isa_root.is_dir():
            raise DataError(f"Bundled ISA data directory is missing: {isa_root}")
        schemas_root = data_root.joinpath("spec", "schemas")
        return cls(isa_root, schemas_root=schemas_root if schemas_root.is_dir() else None)

    @classmethod
    def from_path(cls, path: str | Path, *, schemas_path: str | Path | None = None) -> Self:
        """Open a source ISA directory without resolving or modifying its YAML."""
        isa_root = Path(path).resolve()
        if not isa_root.is_dir():
            raise DataError(f"ISA data directory does not exist: {isa_root}")
        schema_root = Path(schemas_path).resolve() if schemas_path is not None else None
        if schema_root is not None and not schema_root.is_dir():
            raise DataError(f"Schema directory does not exist: {schema_root}")
        return cls(isa_root, schemas_root=schema_root)

    @property
    def isa_root(self) -> Any:
        """The source/resource root backing this database."""
        return self._isa_root

    def resolve(
        self,
        *,
        overlays: Sequence[str | Path] = (),
        validate: bool = False,
        progress: ProgressCallback | None = None,
        workers: int = 1,
        lazy: bool = False,
    ) -> Database:
        """Resolve inheritance after applying overlay trees in order.

        Overlay files are matched to source documents by their POSIX path
        relative to each overlay root and combined with JSON Merge Patch.
        Schema validation is optional and never inserts defaults or rewrites
        declared schema URIs.

        With *workers* above 1, the YAML files are parsed in that many processes.
        This is faster, but the caller's main module must have an
        ``if __name__ == "__main__":`` guard, because each worker process imports it.

        With *lazy*, and without overlays or validation, each top-level directory is parsed and
        resolved when one of its documents is first used. Errors in a directory appear only then.
        `$inherits` must name a document in the same directory. A large directory is parsed in
        *workers* processes.
        """
        from riscv_udb.progress import report_progress

        total = len(overlays) + 3
        completed = 0
        report_progress(
            progress,
            "database-resolution",
            "Reading database documents",
            completed=completed,
            total=total,
        )
        if lazy and (overlays or validate):
            raise ValueError("lazy resolution does not support overlays or validation")
        source_texts: dict[tuple[str, str], str] = {}
        if lazy:
            texts = self._read_documents(self._isa_root, layer="source", source_texts=source_texts)
            lazy_documents = _LazyDocuments(dict(texts), workers=workers)
        else:
            documents, source_maps = self._load_documents(
                self._isa_root, source_texts=source_texts, workers=workers
            )
        idl_sources = self._load_idl_sources(self._isa_root, layer="source")
        idl_source_layers = {
            (source.layer, source.source): source for source in idl_sources.values()
        }
        idl_source_roots = (
            {"source": self._isa_root.resolve().as_posix()}
            if isinstance(self._isa_root, Path)
            else {}
        )
        for overlay_index, overlay in enumerate(overlays):
            overlay_root = Path(overlay).resolve()
            if not overlay_root.is_dir():
                raise ResolutionError(f"Overlay ISA directory does not exist: {overlay_root}")
            patches, patch_sources = self._load_documents(
                overlay_root,
                allow_non_mapping=True,
                layer=f"overlay[{overlay_index}]",
                source_texts=source_texts,
            )
            layer = f"overlay[{overlay_index}]"
            overlay_idl = self._load_idl_sources(overlay_root, layer=layer)
            idl_sources.update(overlay_idl)
            idl_source_layers.update(
                {(source.layer, source.source): source for source in overlay_idl.values()}
            )
            idl_source_roots[layer] = overlay_root.as_posix()
            for path, patch in patches.items():
                base_sources = source_maps.get(path, SourceMap(path))
                merged, merged_sources = merge_patch_with_sources(
                    documents.get(path), patch, base_sources, patch_sources[path]
                )
                if not isinstance(merged, Mapping):
                    raise ResolutionError(
                        f"{patch_sources[path].at().label}: overlay document {path} "
                        "must produce a top-level mapping"
                    )
                documents[path] = dict(merged)
                source_maps[path] = merged_sources
            completed += 1
            report_progress(
                progress,
                "database-resolution",
                "Applying database overlays",
                completed=completed,
                total=total,
            )

        completed += 1
        report_progress(
            progress,
            "database-resolution",
            "Resolving database inheritance",
            completed=completed,
            total=total,
        )
        if lazy:
            resolved_documents, resolved_sources = lazy_documents, None
        else:
            result = YamlResolver(documents, sources=source_maps).resolve_with_sources()
            resolved_documents, resolved_sources = result.documents, result.sources
        resolved = Database(
            resolved_documents,
            schemas_root=self._schemas_root,
            sources=resolved_sources,
            source_texts=source_texts,
            idl_sources=idl_sources,
            idl_source_layers=idl_source_layers,
            idl_source_roots=idl_source_roots,
        )
        if not lazy:
            resolved._validate_duplicate_identities()
        completed += 1
        if validate:
            resolved.validate(progress=progress)
        report_progress(
            progress,
            "database-resolution",
            "Resolving database",
            completed=total,
            total=total,
            finished=True,
        )
        return resolved

    def _load_kind(self, kind: str) -> None:
        directory = self._isa_root.joinpath(_KIND_DIRECTORIES[kind])
        records: list[Record] = []
        by_name: dict[str, Record] = {}

        if directory.is_dir():
            for resource, relative_path in sorted(
                self._yaml_files(directory, PurePosixPath(_KIND_DIRECTORIES[kind])),
                key=lambda entry: entry[1].as_posix(),
            ):
                record = self._load_record(resource, relative_path, expected_kind=kind)
                if record.name in by_name:
                    previous = by_name[record.name]
                    raise DataError(
                        f"Duplicate {kind!r} name {record.name!r} in "
                        f"{previous.path} and {record.path}"
                    )
                by_name[record.name] = record
                records.append(record)

        records.sort(key=lambda record: (record.name, record.path.as_posix()))
        self._objects[kind] = tuple(records)
        self._object_maps[kind] = MappingProxyType(by_name)

    def _load_documents(
        self,
        root: Any,
        *,
        allow_non_mapping: bool = False,
        layer: str = "source",
        source_texts: dict[tuple[str, str], str] | None = None,
        workers: int = 1,
    ) -> tuple[dict[str, Any], dict[str, SourceMap]]:
        texts = self._read_documents(root, layer=layer, source_texts=source_texts)
        return _parse_documents(texts, layer, workers, allow_non_mapping=allow_non_mapping)

    def _read_documents(
        self,
        root: Any,
        *,
        layer: str,
        source_texts: dict[tuple[str, str], str] | None,
    ) -> list[tuple[str, str]]:
        """Return (path, text) for each YAML file under *root*, sorted by path."""
        texts: list[tuple[str, str]] = []
        for resource, relative_path in sorted(
            self._yaml_files(root, PurePosixPath()), key=lambda entry: entry[1].as_posix()
        ):
            path = relative_path.as_posix()
            try:
                with resource.open("r", encoding="utf-8") as stream:
                    text = stream.read()
            except (OSError, UnicodeError) as error:
                raise DataError(f"Cannot parse UDB YAML document {path}: {error}") from error
            if source_texts is not None:
                source_texts[(layer, path)] = text
            texts.append((path, text))
        return texts

    def _yaml_files(self, directory: Any, relative_dir: PurePosixPath):
        yield from self._resource_files(directory, relative_dir, (".yaml", ".yml"))

    def _resource_files(
        self, directory: Any, relative_dir: PurePosixPath, suffixes: tuple[str, ...]
    ):
        for child in directory.iterdir():
            relative_path = relative_dir / child.name
            if child.is_dir():
                yield from self._resource_files(child, relative_path, suffixes)
            elif child.name.endswith(suffixes):
                yield child, relative_path

    def _load_idl_sources(self, root: Any, *, layer: str) -> dict[str, SourceText]:
        sources: dict[str, SourceText] = {}
        for resource, relative_path in sorted(
            self._resource_files(root, PurePosixPath(), (".isa", ".idl")),
            key=lambda entry: entry[1].as_posix(),
        ):
            try:
                with resource.open("r", encoding="utf-8") as stream:
                    text = stream.read()
            except (OSError, UnicodeError) as error:
                raise DataError(f"Cannot read UDB IDL source {relative_path}: {error}") from error
            path = relative_path.as_posix()
            sources[path] = SourceText(path, text, layer)
        return sources

    def _load_record(
        self, resource: Any, relative_path: PurePosixPath, *, expected_kind: str
    ) -> Record:
        parsed = self._parse_yaml(resource, relative_path)
        data = parsed.value

        if not isinstance(data, Mapping):
            raise DataError(f"UDB document {relative_path} must contain a mapping")
        return self._record_from_data(
            data, relative_path, expected_kind=expected_kind, sources=parsed.sources
        )

    def _parse_yaml(
        self,
        resource: Any,
        relative_path: PurePosixPath,
        *,
        layer: str = "source",
        source_texts: dict[tuple[str, str], str] | None = None,
    ) -> ParsedYaml:
        try:
            with resource.open("r", encoding="utf-8") as stream:
                text = stream.read()
            parsed = parse_yaml(text, source=relative_path.as_posix(), layer=layer)
            if source_texts is not None:
                source_texts[(layer, relative_path.as_posix())] = text
            return parsed
        except (OSError, UnicodeError, YAMLError) as error:
            raise DataError(f"Cannot parse UDB YAML document {relative_path}: {error}") from error


_PARALLEL_PARSE_MINIMUM = 200


def _parse_batch(texts: list[tuple[str, str]], layer: str) -> list[ParsedYaml]:
    parsed: list[ParsedYaml] = []
    for path, text in texts:
        try:
            result = parse_yaml(text, source=path, layer=layer)
        except YAMLError as error:
            raise DataError(f"Cannot parse UDB YAML document {path}: {error}") from None
        parsed.append(ParsedYaml(plain_copy(result.value), result.sources))
    return parsed


def _parse_all(texts: list[tuple[str, str]], layer: str, workers: int) -> list[ParsedYaml]:
    """Parse YAML texts in order, in *workers* processes for large trees."""
    if workers < 2 or len(texts) < _PARALLEL_PARSE_MINIMUM:
        return _parse_batch(texts, layer)
    size = -(-len(texts) // (workers * 4))
    batches = [texts[start : start + size] for start in range(0, len(texts), size)]
    with ProcessPoolExecutor(workers) as pool:
        results = pool.map(_parse_batch, batches, [layer] * len(batches))
        return [parsed for batch in results for parsed in batch]


def _parse_documents(
    texts: list[tuple[str, str]], layer: str, workers: int, *, allow_non_mapping: bool = False
) -> tuple[dict[str, Any], dict[str, SourceMap]]:
    documents: dict[str, Any] = {}
    sources: dict[str, SourceMap] = {}
    for (path, _text), parsed in zip(texts, _parse_all(texts, layer, workers), strict=True):
        if not allow_non_mapping and not isinstance(parsed.value, Mapping):
            raise DataError(f"UDB document {path} must contain a mapping")
        documents[path] = parsed.value
        sources[path] = parsed.sources
    return documents, sources


def _group(path: str) -> str:
    """Return the top-level directory of *path*. Each directory is parsed and resolved as one group."""
    return path.split("/", 1)[0] if "/" in path else ""


class _LazyDocuments(Mapping[str, Mapping[Any, Any]]):
    """Resolved documents that are parsed and resolved one group at a time, when first used."""

    def __init__(self, texts: dict[str, str], *, workers: int = 1) -> None:
        self._texts = texts
        self._workers = workers
        self._members: dict[str, list[str]] = {}
        for path in texts:
            self._members.setdefault(_group(path), []).append(path)
        self._documents: dict[str, Mapping[Any, Any]] = {}
        self._sources: dict[str, SourceMap] = {}
        self._identities: dict[tuple[str, str], str] = {}
        self._lock = threading.Lock()
        self.sources: Mapping[str, SourceMap] = _LazySources(self)

    def __getitem__(self, path: str) -> Mapping[Any, Any]:
        document = self._documents.get(path)
        if document is None:
            self._load_group(path)
            document = self._documents[path]
        return document

    def __iter__(self) -> Iterator[str]:
        return iter(self._texts)

    def __len__(self) -> int:
        return len(self._texts)

    def __contains__(self, path: object) -> bool:
        return path in self._texts

    def source_map(self, path: str) -> SourceMap:
        sources = self._sources.get(path)
        if sources is None:
            self._load_group(path)
            sources = self._sources[path]
        return sources

    def _load_group(self, path: str) -> None:
        if path not in self._texts:
            raise KeyError(path)
        with self._lock:
            if path in self._documents:
                return
            texts = [(item, self._texts[item]) for item in self._members[_group(path)]]
            documents, sources = _parse_documents(texts, "source", self._workers)
            result = YamlResolver(documents, sources=sources).resolve_with_sources()
            copied = {item: read_only_copy(document) for item, document in result.documents.items()}
            # Keep the identities only if the whole group is valid, so that a retry fails the same way.
            identities = dict(self._identities)
            for item in sorted(copied):
                _check_identity(identities, item, copied[item], result.sources[item])
            self._identities = identities
            # Readers do not take the lock. They check _documents, so update it last.
            self._sources.update(result.sources)
            self._documents.update(copied)


class _LazySources(Mapping[str, SourceMap]):
    def __init__(self, documents: _LazyDocuments) -> None:
        self._documents = documents

    def __getitem__(self, path: str) -> SourceMap:
        return self._documents.source_map(path)

    def __iter__(self) -> Iterator[str]:
        return iter(self._documents)

    def __len__(self) -> int:
        return len(self._documents)


def _check_identity(
    identities: dict[tuple[str, str], str],
    path: str,
    document: Mapping[Any, Any],
    sources: SourceMap,
) -> None:
    """Record the (kind, name) of *document*, and fail if an earlier document has it."""
    kind = document.get("kind")
    name = document.get("name")
    if not isinstance(kind, str) or not isinstance(name, str):
        return
    span = sources.at("name")
    previous = identities.get((kind, name))
    if previous is not None:
        location = span.label if span is not None else path
        raise ResolutionError(
            f"{location}: duplicate {kind!r} identity {name!r}; first defined in {previous}"
        )
    identities[(kind, name)] = span.label if span is not None else path


class Database(_Records):
    """The RISC-V data after overlays and inheritance. Records are immutable."""

    def __init__(
        self,
        documents: Mapping[str, Mapping[Any, Any]],
        *,
        schemas_root: Any | None = None,
        sources: Mapping[str, SourceMap] | None = None,
        source_texts: Mapping[tuple[str, str], str] | None = None,
        idl_sources: Mapping[str, SourceText] | None = None,
        idl_source_layers: Mapping[tuple[str, str], SourceText] | None = None,
        idl_source_roots: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(schemas_root=schemas_root)
        self._resolved_documents: Mapping[str, Mapping[Any, Any]]
        self._resolved_sources: Mapping[str, SourceMap]
        if isinstance(documents, _LazyDocuments):
            self._resolved_documents = documents
            self._resolved_sources = documents.sources
        else:
            copied: dict[str, Mapping[Any, Any]] = {}
            for path, document in documents.items():
                if not isinstance(document, Mapping):
                    raise ResolutionError(f"Resolved YAML document {path} is not a mapping")
                copied[path] = read_only_copy(document)
            self._resolved_documents = MappingProxyType(copied)
            self._resolved_sources = MappingProxyType(
                {
                    path: sources[path]
                    if sources is not None and path in sources
                    else SourceMap(path)
                    for path in copied
                }
            )
        captured_texts: dict[tuple[str, str], str] = {}
        for key, text in (source_texts or {}).items():
            if (
                not isinstance(key, tuple)
                or len(key) != 2
                or any(not isinstance(part, str) or not part for part in key)
                or not isinstance(text, str)
            ):
                raise DataError(
                    "Source texts require (layer, source) string keys and string values"
                )
            captured_texts[key] = text
        self._resolved_source_texts = MappingProxyType(captured_texts)
        self._idl_source_provider = IdlSourceProvider(
            idl_sources, layers=idl_source_layers, roots=idl_source_roots
        )

    @classmethod
    def bundled(
        cls,
        *,
        overlays: Sequence[str | Path] = (),
        progress: ProgressCallback | None = None,
        workers: int = 1,
    ) -> Database:
        """Return the standard ISA data from the checkout or the installed wheel.

        Without overlays, all calls in a process share one database, and each top-level
        directory is parsed when one of its documents is first used. The first call sets *workers*
        for the shared database. See `SourceDatabase.resolve` for *workers*.
        """
        global _bundled
        source = SourceDatabase.bundled()
        if overlays:
            return source.resolve(overlays=overlays, progress=progress, workers=workers)
        with _bundled_lock:
            if _bundled is None:
                _bundled = source.resolve(progress=progress, workers=workers, lazy=True)
            return _bundled

    @classmethod
    def from_path(
        cls,
        path: str | Path,
        *,
        schemas_path: str | Path | None = None,
        overlays: Sequence[str | Path] = (),
        progress: ProgressCallback | None = None,
        workers: int = 1,
    ) -> Database:
        """Read and resolve the ISA data in *path*, after the overlays in order.

        See `SourceDatabase.resolve` for *workers*.
        """
        source = SourceDatabase.from_path(path, schemas_path=schemas_path)
        return source.resolve(overlays=overlays, progress=progress, workers=workers)

    @property
    def documents(self) -> Mapping[str, Mapping[Any, Any]]:
        """Resolved documents keyed by their relative POSIX source paths."""
        return self._resolved_documents

    @property
    def idl_sources(self) -> Mapping[str, SourceText]:
        """Captured `.isa`/`.idl` sources, with later overlay files replacing earlier ones."""
        return self._idl_source_provider.sources

    @property
    def idl_source_layers(self) -> Mapping[tuple[str, str], SourceText]:
        """All captured IDL versions keyed by their original layer and relative path."""
        return self._idl_source_provider.layers

    def resolve_idl_include(self, owner: SourceText, filename: str) -> SourceText:
        """Resolve a relative include to an explicitly captured original source."""
        return self._idl_source_provider.include(owner, filename)

    def source_text(self, source: str, *, layer: str = "source") -> str:
        """Return original YAML text for a defining span, without reading a source tree."""
        try:
            return self._resolved_source_texts[(layer, source)]
        except KeyError as error:
            raise DataError(f"No captured YAML source {layer}:{source}") from error

    def source_at(self, document: str, *path: str | int) -> SourceSpan | None:
        """Return the exact original YAML span defining a resolved value."""
        try:
            return self._resolved_sources[document].at(*path)
        except KeyError as error:
            raise ObjectNotFoundError(f"No resolved YAML document {document!r}") from error

    def node(self, document: str, *path: str | int) -> ResolvedNode:
        """Return an immutable, source-aware node at a resolved document path."""
        self._value_at(document, tuple(path))
        return ResolvedNode(document, tuple(path), self)

    def reference_at(self, document: str, *path: str | int) -> Reference:
        """Return the typed, lazy `$ref` stored in the mapping at *path*."""
        node = self.node(document, *path)
        value = node.value
        if not isinstance(value, Mapping) or "$ref" not in value:
            raise ReferenceError(f"{document}{node.pointer}: value is not a reference mapping")
        uri = value["$ref"]
        if not isinstance(uri, str) or not uri:
            source = self.source_at(document, *path, "$ref")
            location = source.label if source is not None else f"{document}{node.pointer}"
            raise ReferenceError(f"{location}: '$ref' must be a non-empty string")
        return classify_reference(node, uri)

    def references(self) -> tuple[Reference, ...]:
        """Enumerate data and schema references without following their targets."""
        found: list[Reference] = []

        def visit(document: str, value: Any, path: tuple[str | int, ...]) -> None:
            if isinstance(value, Mapping):
                if "$ref" in value:
                    found.append(self.reference_at(document, *path))
                for key, child in value.items():
                    visit(document, child, (*path, key))
            elif isinstance(value, tuple):
                for index, child in enumerate(value):
                    visit(document, child, (*path, index))

        for document in sorted(self._resolved_documents):
            visit(document, self._resolved_documents[document], ())
        return tuple(found)

    def _value_at(self, document: str, path: tuple[str | int, ...]) -> Any:
        try:
            value: Any = self._resolved_documents[document]
        except KeyError as error:
            raise ObjectNotFoundError(f"No resolved YAML document {document!r}") from error
        for part in path:
            if isinstance(value, Mapping):
                try:
                    value = value[part]
                except (KeyError, TypeError) as error:
                    pointer = ResolvedNode(document, path, self).pointer
                    raise ObjectNotFoundError(
                        f"No resolved value at {document}{pointer}"
                    ) from error
            elif isinstance(value, tuple) and type(part) is int and 0 <= part < len(value):
                value = value[part]
            else:
                pointer = ResolvedNode(document, path, self).pointer
                raise ObjectNotFoundError(f"No resolved value at {document}{pointer}")
        return value

    def validate(self, *, progress: ProgressCallback | None = None) -> None:
        """Validate every resolved document against its declared schema."""
        from riscv_udb.progress import report_progress

        if self._schemas_root is None:
            raise SchemaError("Resolved database has no schema directory")
        store = SchemaStore(self._schemas_root)
        total = len(self._resolved_documents)
        for completed, (path, document) in enumerate(self._resolved_documents.items(), 1):
            store.validate(document, source=self._resolved_sources[path])
            report_progress(
                progress,
                "database-validation",
                "Validating database documents",
                completed=completed,
                total=total,
                finished=completed == total,
            )

    def configure(
        self, configuration: Configuration | str | PathLike[str]
    ) -> ConfiguredArchitecture:
        """Configure the architecture.

        *configuration* is a ``Configuration``, the name of a bundled configuration
        (``_``, ``rv32``, ``rv64``, or a profile name such as ``RVA23U64``), or the path of a
        configuration file.
        """

        from riscv_udb.architecture.configuration import Configuration
        from riscv_udb.architecture.configured import ConfiguredArchitecture

        if not isinstance(configuration, Configuration):
            store = SchemaStore(self._schemas_root) if self._schemas_root is not None else None
            configuration = Configuration.load(configuration, schema_store=store)
        return ConfiguredArchitecture(self, configuration)

    @cached_property
    def unconfigured(self) -> ConfiguredArchitecture:
        """The unconfigured architecture (configuration ``_``). It is made only once."""
        return self.configure("_")

    def _validate_duplicate_identities(self) -> None:
        identities: dict[tuple[str, str], str] = {}
        for path, document in self._resolved_documents.items():
            _check_identity(identities, path, document, self._resolved_sources[path])

    def write(self, output_dir: str | Path, *, check: bool = False) -> tuple[PurePosixPath, ...]:
        """Write this database as a deterministic, version-stamped YAML tree.

        Return the relative paths that changed or were removed. With *check*, write nothing.
        """
        from riscv_udb.database.serialization import write_resolved_database

        return write_resolved_database(self, output_dir, check=check)

    def _load_kind(self, kind: str) -> None:
        directory = _KIND_DIRECTORIES[kind]
        records: list[Record] = []
        by_name: dict[str, Record] = {}
        for path in self._resolved_documents:
            relative_path = PurePosixPath(path)
            if not relative_path.parts or relative_path.parts[0] != directory:
                continue
            document = self._resolved_documents[path]
            record = self._record_from_data(
                document,
                relative_path,
                expected_kind=kind,
                sources=self._resolved_sources[path],
            )
            if record.name in by_name:
                previous = by_name[record.name]
                raise DataError(
                    f"Duplicate {kind!r} name {record.name!r} in {previous.path} and {record.path}"
                )
            by_name[record.name] = record
            records.append(record)

        records.sort(key=lambda record: (record.name, record.path.as_posix()))
        self._objects[kind] = tuple(records)
        self._object_maps[kind] = MappingProxyType(by_name)
