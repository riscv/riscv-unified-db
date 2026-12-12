# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Configured architecture queries over YAML and compiled symbolic IDL conditions."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from typing import TYPE_CHECKING, Any, Self

from riscv_udb.architecture.compiler.condition_binding import IdlConditionBinding
from riscv_udb.architecture.configuration import Configuration, ConfigurationKind, Presence
from riscv_udb.conditions.domains import DomainError, ParameterDomain
from riscv_udb.conditions.expressions import (
    Condition,
    EvaluationContext,
    ExtensionTerm,
    ParameterOperator,
    ParameterTerm,
    XlenTerm,
    all_of,
    implies,
    negate,
    parse_condition,
)
from riscv_udb.conditions.solver import (
    ConditionModel,
    ConditionSolver,
    SolverContext,
    SolverError,
    SolverStatus,
    SolverUnknownError,
)
from riscv_udb.copies import read_only_copy
from riscv_udb.database.database import (
    Csr,
    Database,
    ExceptionCode,
    Extension,
    Instruction,
    InterruptCode,
    Record,
)
from riscv_udb.database.schema import SchemaStore
from riscv_udb.errors import DataError, ObjectNotFoundError
from riscv_udb.idl.errors import IdlError
from riscv_udb.source import SourceMap
from riscv_udb.versions import ExtensionVersion, VersionRequirement, parse_version_requirements

if TYPE_CHECKING:
    from riscv_udb.architecture.compiler.compile import CompiledIdl


class ArchitectureError(DataError):
    """A configured query cannot be performed on the supplied architecture."""


class ArchitectureCheckStatus(StrEnum):
    VALID = "valid"
    UNSAT = "unsat"
    DEFERRED = "deferred"


class QueryPresence(StrEnum):
    """Proof status for a record or extension under a configuration."""

    MANDATORY = "mandatory"
    POSSIBLE = "possible"
    ABSENT = "absent"
    DEFERRED = "deferred"


@dataclass(frozen=True, slots=True)
class ArchitectureDiagnostic:
    code: str
    message: str
    label: str | None = None
    source: str | None = None


@dataclass(frozen=True, slots=True)
class ArchitectureCheck:
    status: ArchitectureCheckStatus
    diagnostics: tuple[ArchitectureDiagnostic, ...] = ()
    model: ConditionModel | None = None
    conflict: tuple[str, ...] = ()

    @property
    def valid(self) -> bool:
        return self.status is ArchitectureCheckStatus.VALID


@dataclass(frozen=True, slots=True)
class DeferredQuery:
    """An explicit boundary for a query that needs IDL semantics."""

    operation: str
    reason: str
    source: str | None = None


@dataclass(frozen=True, slots=True)
class CsrField:
    """An immutable CSR-field view with its effective presence condition."""

    csr: Csr
    name: str
    data: Mapping[str, Any] = field(repr=False)
    condition: Condition = field(repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "data", read_only_copy(self.data))


@dataclass(frozen=True, slots=True)
class ConfiguredArchitecture:
    """An immutable configured view of one resolved database.

    Each instance owns one incremental solver.  No results or symbolic state
    are shared between configured architectures.
    """

    database: Database
    configuration: Configuration
    parameter_domains: Mapping[str, ParameterDomain] = field(init=False, repr=False)
    _catalog: Mapping[str, Any] = field(init=False, repr=False, compare=False)
    _solver: ConditionSolver | None = field(init=False, repr=False, compare=False)
    _base_status: SolverStatus | None = field(init=False, repr=False, compare=False)
    _constraints: tuple[tuple[Condition, str], ...] = field(init=False, repr=False, compare=False)
    _static_diagnostics: tuple[ArchitectureDiagnostic, ...] = field(
        init=False, repr=False, compare=False
    )
    _condition_binding: IdlConditionBinding = field(init=False, repr=False, compare=False)
    _condition_presence_cache: dict[Condition, QueryPresence] = field(
        init=False, repr=False, compare=False
    )

    def __post_init__(self) -> None:
        if not isinstance(self.database, Database):
            raise TypeError("ConfiguredArchitecture requires a Database")
        if not isinstance(self.configuration, Configuration):
            raise TypeError("ConfiguredArchitecture requires an explicit Configuration")
        object.__setattr__(
            self, "_condition_binding", IdlConditionBinding(self.database, self.configuration)
        )
        object.__setattr__(self, "_condition_presence_cache", {})

        diagnostics: list[ArchitectureDiagnostic] = []
        catalog = {extension.name: extension.version_set for extension in self.database.extensions}
        domains = self._load_parameter_domains(diagnostics)
        object.__setattr__(self, "parameter_domains", MappingProxyType(domains))
        object.__setattr__(self, "_catalog", MappingProxyType(catalog))
        constraints: list[tuple[Condition, str]] = []
        self._add_architecture_invariants(constraints, diagnostics)
        self._add_configuration_constraints(constraints, diagnostics, catalog, domains)

        solver: ConditionSolver | None = None
        base_status: SolverStatus | None = None
        if not diagnostics:
            try:
                solver = ConditionSolver(
                    SolverContext(extension_versions=catalog, parameter_domains=domains)
                )
                for condition, label in constraints:
                    solver.add(condition, label)
                base_status = solver.check()
            except SolverError as error:
                diagnostics.append(ArchitectureDiagnostic("solver-error", str(error)))

        object.__setattr__(self, "_constraints", tuple(constraints))
        object.__setattr__(self, "_static_diagnostics", tuple(diagnostics))
        object.__setattr__(self, "_solver", solver)
        object.__setattr__(self, "_base_status", base_status)

    @classmethod
    def create(cls, database: Database, configuration: Configuration) -> Self:
        return cls(database, configuration)

    @property
    def name(self) -> str:
        return self.configuration.name

    @property
    def kind(self) -> ConfigurationKind:
        return self.configuration.kind

    @property
    def evaluation_context(self) -> EvaluationContext:
        exact: dict[str, str] = {}
        if self.kind is ConfigurationKind.FULL:
            for selection in self.configuration.extensions:
                matching = self._matching_versions(selection.name, selection.requirements)
                if len(matching) == 1:
                    exact[selection.name] = matching[0].canonical
        return EvaluationContext(
            extensions=exact,
            parameters=self.configuration.params,
            xlen=32 if self.configuration.params.get("MXLEN") == 32 else None,
            version_sets=self._catalog,
            closed_world_extensions=self.kind is ConfigurationKind.FULL,
            closed_world_parameters=self.kind is ConfigurationKind.FULL,
        )

    def check(self) -> ArchitectureCheck:
        """Check configuration consistency, including compiled IDL requirements."""

        if self._static_diagnostics:
            return ArchitectureCheck(ArchitectureCheckStatus.UNSAT, self._static_diagnostics)
        solver = self._require_solver()
        status = self._base_status or solver.check()
        if status is SolverStatus.UNSAT:
            conflict = solver.minimal_conflict(_is_extension_choice)
            message = "the configuration constraints conflict"
            if conflict:
                message += ": " + ", ".join(conflict)
            return ArchitectureCheck(
                ArchitectureCheckStatus.UNSAT,
                (ArchitectureDiagnostic("unsatisfiable", message),),
                conflict=conflict,
            )
        if status is SolverStatus.UNKNOWN:
            return ArchitectureCheck(
                ArchitectureCheckStatus.DEFERRED,
                (
                    ArchitectureDiagnostic(
                        "solver-unknown", "UDB could not decide whether the configuration is valid"
                    ),
                ),
            )

        return _checked_model(solver)

    def condition_presence(self, condition: Condition | bool | Mapping[str, Any]) -> QueryPresence:
        """Classify whether *condition* is necessary, possible, or impossible."""

        self._ensure_queryable()
        parsed = self._resolve_condition(parse_condition(condition))
        cached = self._condition_presence_cache.get(parsed)
        if cached is not None:
            return cached
        solver = self._require_solver()
        possible = solver.check((parsed,))
        if possible is SolverStatus.UNSAT:
            result = QueryPresence.ABSENT
        else:
            mandatory = solver.check((negate(parsed),))
            if mandatory is SolverStatus.UNSAT:
                result = QueryPresence.MANDATORY
            elif possible is SolverStatus.UNKNOWN or mandatory is SolverStatus.UNKNOWN:
                result = QueryPresence.DEFERRED
            else:
                result = QueryPresence.POSSIBLE
        self._condition_presence_cache[parsed] = result
        return result

    def extension_presence(
        self,
        name: str,
        version: str | Sequence[str] | None = None,
    ) -> QueryPresence:
        self._require_extension(name)
        return self.condition_presence(ExtensionTerm(name, parse_version_requirements(version)))

    def possible_extension_versions(self, name: str) -> tuple[ExtensionVersion, ...]:
        return self._extension_versions_with(
            name, {QueryPresence.MANDATORY, QueryPresence.POSSIBLE}
        )

    def mandatory_extension_versions(self, name: str) -> tuple[ExtensionVersion, ...]:
        return self._extension_versions_with(name, {QueryPresence.MANDATORY})

    def absent_extension_versions(self, name: str) -> tuple[ExtensionVersion, ...]:
        return self._extension_versions_with(name, {QueryPresence.ABSENT})

    @property
    def possible_extensions(self) -> tuple[Extension, ...]:
        return tuple(
            extension
            for extension in self.database.extensions
            if self.extension_presence(extension.name)
            in (QueryPresence.MANDATORY, QueryPresence.POSSIBLE)
        )

    @property
    def mandatory_extensions(self) -> tuple[Extension, ...]:
        return tuple(
            extension
            for extension in self.database.extensions
            if self.extension_presence(extension.name) is QueryPresence.MANDATORY
        )

    @property
    def absent_extensions(self) -> tuple[Extension, ...]:
        return tuple(
            extension
            for extension in self.database.extensions
            if self.extension_presence(extension.name) is QueryPresence.ABSENT
        )

    def parameter_domain(self, name: str) -> ParameterDomain:
        try:
            return self.parameter_domains[name]
        except KeyError as error:
            raise ObjectNotFoundError(f"No 'parameter' object named {name!r}") from error

    def validate_parameter_value(self, name: str, value: object) -> bool:
        return self.parameter_domain(name).accepts(value)

    @property
    def parameters_with_values(self) -> tuple[Record, ...]:
        return tuple(
            parameter
            for parameter in self.database.objects("parameter")
            if parameter.name in self.configuration.params
        )

    @property
    def parameters_without_values(self) -> tuple[Record, ...]:
        return tuple(
            parameter
            for parameter in self.database.objects("parameter")
            if parameter.name not in self.configuration.params
            and self.condition_presence(self._defined_by(parameter))
            in (QueryPresence.MANDATORY, QueryPresence.POSSIBLE)
        )

    @property
    def out_of_scope_parameters(self) -> tuple[Record, ...]:
        return tuple(
            parameter
            for parameter in self.database.objects("parameter")
            if self.condition_presence(self._defined_by(parameter)) is QueryPresence.ABSENT
        )

    def object_presence(self, record: Record | CsrField) -> QueryPresence:
        condition = record.condition if isinstance(record, CsrField) else self._defined_by(record)
        return self.condition_presence(condition)

    def objects_with_presence(self, kind: str, *presences: QueryPresence) -> tuple[Record, ...]:
        accepted = set(presences) or {QueryPresence.MANDATORY, QueryPresence.POSSIBLE}
        return tuple(
            record
            for record in self.database.objects(kind)
            if self.object_presence(record) in accepted
        )

    def possible_objects(self, kind: str) -> tuple[Record, ...]:
        return self.objects_with_presence(kind, QueryPresence.MANDATORY, QueryPresence.POSSIBLE)

    def mandatory_objects(self, kind: str) -> tuple[Record, ...]:
        return self.objects_with_presence(kind, QueryPresence.MANDATORY)

    def absent_objects(self, kind: str) -> tuple[Record, ...]:
        return self.objects_with_presence(kind, QueryPresence.ABSENT)

    @property
    def possible_instructions(self) -> tuple[Instruction, ...]:
        return self.possible_objects("instruction")  # type: ignore[return-value]

    @property
    def mandatory_instructions(self) -> tuple[Instruction, ...]:
        return self.mandatory_objects("instruction")  # type: ignore[return-value]

    @property
    def absent_instructions(self) -> tuple[Instruction, ...]:
        return self.absent_objects("instruction")  # type: ignore[return-value]

    @property
    def possible_csrs(self) -> tuple[Csr, ...]:
        return self.possible_objects("csr")  # type: ignore[return-value]

    @property
    def mandatory_csrs(self) -> tuple[Csr, ...]:
        return self.mandatory_objects("csr")  # type: ignore[return-value]

    @property
    def absent_csrs(self) -> tuple[Csr, ...]:
        return self.absent_objects("csr")  # type: ignore[return-value]

    @property
    def possible_exception_codes(self) -> tuple[ExceptionCode, ...]:
        return self.possible_objects("exception_code")  # type: ignore[return-value]

    @property
    def possible_interrupt_codes(self) -> tuple[InterruptCode, ...]:
        return self.possible_objects("interrupt_code")  # type: ignore[return-value]

    def csr_fields(self, csr: str | Csr) -> tuple[CsrField, ...]:
        record = self.database.csr(csr) if isinstance(csr, str) else csr
        parent = self._defined_by(record)
        fields = record.data.get("fields", {})
        if not isinstance(fields, Mapping):
            return ()
        result: list[CsrField] = []
        for name, data in fields.items():
            if not isinstance(name, str) or not isinstance(data, Mapping):
                continue
            local = self._condition(
                data.get("definedBy", True), record, ("fields", name, "definedBy")
            )
            result.append(CsrField(record, name, data, all_of(parent, local)))
        return tuple(result)

    def possible_csr_fields(self, csr: str | Csr) -> tuple[CsrField, ...]:
        return tuple(
            item
            for item in self.csr_fields(csr)
            if self.object_presence(item) in (QueryPresence.MANDATORY, QueryPresence.POSSIBLE)
        )

    def mandatory_csr_fields(self, csr: str | Csr) -> tuple[CsrField, ...]:
        return tuple(
            item
            for item in self.csr_fields(csr)
            if self.object_presence(item) is QueryPresence.MANDATORY
        )

    def absent_csr_fields(self, csr: str | Csr) -> tuple[CsrField, ...]:
        return tuple(
            item
            for item in self.csr_fields(csr)
            if self.object_presence(item) is QueryPresence.ABSENT
        )

    def direct_objects_for_extension(self, kind: str, extension: str) -> tuple[Record, ...]:
        """Return possible records whose declared condition names *extension*."""

        self._require_extension(extension)
        return tuple(
            record
            for record in self.possible_objects(kind)
            if _mentions_extension(self._defined_by(record), extension)
        )

    def implied_objects_for_extension(self, kind: str, extension: str) -> tuple[Record, ...]:
        """Return records necessarily present whenever *extension* is selected."""

        self._require_extension(extension)
        trigger = ExtensionTerm(extension)
        result = []
        for record in self.database.objects(kind):
            if self._presence_with((trigger,), self._defined_by(record)) is QueryPresence.MANDATORY:
                result.append(record)
        return tuple(result)

    def possible_objects_for_extension(self, kind: str, extension: str) -> tuple[Record, ...]:
        self._require_extension(extension)
        trigger = ExtensionTerm(extension)
        return tuple(
            record
            for record in self.database.objects(kind)
            if self._presence_with((trigger,), self._defined_by(record))
            in (QueryPresence.MANDATORY, QueryPresence.POSSIBLE)
        )

    def implied_extensions(self, extension: str) -> tuple[Extension, ...]:
        self._require_extension(extension)
        trigger = ExtensionTerm(extension)
        return tuple(
            candidate
            for candidate in self.database.extensions
            if candidate.name != extension
            and self._presence_with((trigger,), ExtensionTerm(candidate.name))
            is QueryPresence.MANDATORY
        )

    def profile_condition(self, profile: str | Record) -> Condition:
        record = self.database.profile(profile) if isinstance(profile, str) else profile
        conditions: list[Condition] = []
        base = record.data.get("base")
        if base in (32, 64):
            conditions.append(XlenTerm(base))
        extensions = record.data.get("extensions", {})
        if isinstance(extensions, Mapping):
            for name, declaration in extensions.items():
                if not isinstance(name, str) or not isinstance(declaration, Mapping):
                    continue
                presence = declaration.get("presence")
                requirement = ExtensionTerm(
                    name, parse_version_requirements(declaration.get("version"))
                )
                if presence == "mandatory":
                    conditions.append(requirement)
                elif presence == "prohibited":
                    conditions.append(negate(requirement))
        conditions.append(
            self._condition(record.data.get("requirements", True), record, ("requirements",))
        )
        return all_of(*conditions)

    def profile_presence(self, profile: str | Record) -> QueryPresence:
        return self.condition_presence(self.profile_condition(profile))

    def compatible_with(self, other: ConfiguredArchitecture | Configuration) -> ArchitectureCheck:
        """Check two explicit configurations in one fresh solver context."""

        candidate = (
            other if isinstance(other, ConfiguredArchitecture) else self.database.configure(other)
        )
        return self._compatible_with_all((candidate,))

    def _compatible_with_all(
        self, candidates: tuple[ConfiguredArchitecture, ...]
    ) -> ArchitectureCheck:
        """Check this configuration and all *candidates* together in one solver context."""

        if any(candidate.database is not self.database for candidate in candidates):
            raise ArchitectureError("compatibility requires configurations over the same database")
        static = [
            item
            for architecture in (self, *candidates)
            for item in architecture._static_diagnostics
        ]
        if static:
            return ArchitectureCheck(ArchitectureCheckStatus.UNSAT, tuple(static))
        solver = ConditionSolver(
            SolverContext(
                extension_versions=self._catalog, parameter_domains=self.parameter_domains
            )
        )
        for condition, label in self._architecture_constraints():
            solver.add(condition, label)
        for architecture in (self, *candidates):
            for condition, label in architecture._configuration_constraints_only():
                solver.add(condition, f"{architecture.name}: {label}")
        status = solver.check()
        if status is SolverStatus.UNSAT:
            conflict = solver.minimal_conflict(_is_extension_choice)
            return ArchitectureCheck(
                ArchitectureCheckStatus.UNSAT,
                (
                    ArchitectureDiagnostic(
                        "incompatible", "configurations cannot be satisfied together"
                    ),
                ),
                conflict=conflict,
            )
        if status is SolverStatus.UNKNOWN:
            return ArchitectureCheck(
                ArchitectureCheckStatus.DEFERRED,
                (
                    ArchitectureDiagnostic(
                        "solver-unknown",
                        "UDB could not decide whether the configurations are compatible",
                    ),
                ),
            )
        return _checked_model(solver, compatibility=True)

    def check_compatible(self) -> ArchitectureCheck:
        """Check this configuration against each configuration its ``compatible`` key names.

        Pointers are followed transitively: if a listed configuration lists another one, this
        configuration must be compatible with that one too. A pointer is resolved from the
        configuration that declares it.
        """

        if self._static_diagnostics or self._base_status is SolverStatus.UNSAT:
            # This configuration is invalid on its own; report that, not the listed ones.
            return self.check()

        root = self.database.schemas_root
        schema_store = SchemaStore(root) if root is not None else None
        diagnostics: list[ArchitectureDiagnostic] = []
        conflict: list[str] = []
        deferred = False
        # Every listed configuration (transitive ones included) that is compatible on its own.
        targets: dict[str, ConfiguredArchitecture] = {}

        def visit(owner: Configuration, pointer: str, visited: set[str], top: bool) -> None:
            nonlocal deferred
            source = self._config_location("compatible") if top else None
            what = "compatible pointer" if top else "transitive compatible pointer"
            try:
                other = owner.load_compatible(pointer, schema_store=schema_store)
                # Track files, not names: two configurations can share a name.
                identity = str(other.document_path().resolve())
                if identity in visited:
                    return
                visited.add(identity)
                target = self.database.configure(other)
                # A listed configuration that is invalid on its own is reported as invalid,
                # not as incompatible with this one.
                own = target.check()
                if own.status is ArchitectureCheckStatus.UNSAT:
                    result = None
                else:
                    result = self.compatible_with(target)
            except DataError as error:
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "compatible-pointer",
                        f"Cannot resolve {what} '{pointer}': {error}",
                        source=source,
                    )
                )
                return
            if result is None:
                diagnostics.extend(
                    ArchitectureDiagnostic(
                        item.code,
                        f"Compatible configuration `{other.name}` is invalid: {item.message}",
                        label=item.label,
                        source=source,
                    )
                    for item in own.diagnostics
                )
                if not own.diagnostics:
                    diagnostics.append(
                        ArchitectureDiagnostic(
                            "invalid-compatible",
                            f"Compatible configuration `{other.name}` is invalid: "
                            + (", ".join(own.conflict) or "it cannot be satisfied"),
                            source=source,
                        )
                    )
                return
            if result.status is ArchitectureCheckStatus.UNSAT and not result.conflict:
                # The listed configuration is invalid on its own; report why.
                diagnostics.extend(
                    ArchitectureDiagnostic(
                        item.code,
                        f"Compatible configuration `{other.name}` is invalid: {item.message}",
                        label=item.label,
                        source=source,
                    )
                    for item in result.diagnostics
                )
                if not result.diagnostics:
                    diagnostics.append(
                        ArchitectureDiagnostic(
                            "incompatible",
                            f"Configuration `{self.name}` is not compatible with `{other.name}`",
                            source=source,
                        )
                    )
            elif result.status is ArchitectureCheckStatus.UNSAT:
                reason = ", ".join(result.conflict)
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "incompatible",
                        f"Configuration `{self.name}` is not compatible with `{other.name}`: "
                        f"{reason}",
                        source=source,
                    )
                )
                conflict.extend(item for item in result.conflict if item not in conflict)
            elif result.status is ArchitectureCheckStatus.DEFERRED:
                deferred = True
                diagnostics.extend(result.diagnostics)
            else:
                targets.setdefault(identity, target)
            for nested in other.compatible:
                visit(other, nested, visited, False)

        for pointer in self.configuration.compatible:
            # Each listed configuration is checked on its own branch; the visited set only
            # stops a cycle inside one chain of pointers.
            visit(
                self.configuration,
                pointer,
                {str(self.configuration.document_path().resolve())},
                True,
            )

        # One implementation must meet this configuration and every listed one at once, so
        # configurations that are each compatible with this one are also checked together.
        if len(targets) > 1 and not diagnostics and not deferred:
            together = self._compatible_with_all(tuple(targets.values()))
            names = ", ".join(f"`{target.name}`" for target in targets.values())
            if together.status is ArchitectureCheckStatus.UNSAT:
                reason = ", ".join(together.conflict)
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "incompatible",
                        f"Configuration `{self.name}` is not compatible with {names} together"
                        + (f": {reason}" if reason else ""),
                        source=self._config_location("compatible"),
                    )
                )
                conflict.extend(item for item in together.conflict if item not in conflict)
            elif together.status is ArchitectureCheckStatus.DEFERRED:
                deferred = True
                diagnostics.extend(together.diagnostics)

        if any(item.code != "solver-unknown" for item in diagnostics):
            status = ArchitectureCheckStatus.UNSAT
        elif deferred:
            status = ArchitectureCheckStatus.DEFERRED
        else:
            status = ArchitectureCheckStatus.VALID
        return ArchitectureCheck(status, tuple(diagnostics), conflict=tuple(conflict))

    def instruction_operation(
        self,
        instruction: str,
        *,
        effective_xlen: int,
        type_check: bool = True,
    ) -> CompiledIdl:
        """Compile an instruction operation with explicit effective XLEN and captured source."""

        from riscv_udb.architecture.compiler.compile import ArchitectureCompiler

        self._ensure_queryable()
        return ArchitectureCompiler(self).compile_instruction(
            instruction, effective_xlen=effective_xlen, type_check=type_check
        )

    def csr_behavior(
        self,
        csr: str,
        operation: str = "sw_read()",
        *,
        effective_xlen: int | None = None,
        type_check: bool = True,
    ) -> CompiledIdl:
        """Compile a CSR behavior in its owned source, XLEN, and expected-return context."""

        from riscv_udb.architecture.compiler.compile import ArchitectureCompiler

        self._ensure_queryable()
        return ArchitectureCompiler(self).compile_csr(
            csr, operation, effective_xlen=effective_xlen, type_check=type_check
        )

    def encoding_overlaps(self, instructions: Iterable[Instruction] | None = None):
        from riscv_udb.architecture.encoding import instruction_overlaps

        records = tuple(instructions) if instructions is not None else self.possible_instructions
        return instruction_overlaps(self, records)

    def csr_address_overlaps(self, csrs: Iterable[Csr] | None = None):
        from riscv_udb.architecture.encoding import csr_address_overlaps

        records = tuple(csrs) if csrs is not None else self.possible_csrs
        return csr_address_overlaps(self, records)

    def _load_parameter_domains(
        self, diagnostics: list[ArchitectureDiagnostic]
    ) -> dict[str, ParameterDomain]:
        store = (
            SchemaStore(self.database.schemas_root)
            if self.database.schemas_root is not None
            else None
        )
        domains: dict[str, ParameterDomain] = {}
        for parameter in self.database.objects("parameter"):
            schema = parameter.data.get("schema")
            if not isinstance(schema, Mapping):
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "invalid-parameter-schema",
                        f"parameter {parameter.name!r} has no schema mapping",
                        source=str(parameter.path),
                    )
                )
                continue
            try:
                domains[parameter.name] = ParameterDomain.from_schema(
                    schema, schema_store=store, source=f"{parameter.path}#/schema"
                )
            except DomainError as error:
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "invalid-parameter-domain", str(error), source=str(parameter.path)
                    )
                )
        return domains

    def _add_architecture_invariants(
        self,
        constraints: list[tuple[Condition, str]],
        diagnostics: list[ArchitectureDiagnostic],
    ) -> None:
        for extension in self.database.extensions:
            any_version = ExtensionTerm(extension.name)
            self._add_requirement(
                any_version,
                extension.data.get("requirements"),
                f"extension {extension.name} requirements",
                str(extension.path),
                constraints,
                diagnostics,
                sources=extension.sources,
            )
            for version in extension.versions:
                index = next(
                    index
                    for index, declaration in enumerate(extension.data["versions"])
                    if declaration["version"] == version.metadata["version"]
                )
                self._add_requirement(
                    ExtensionTerm(extension.name, _exact(version.canonical)),
                    version.metadata.get("requirements"),
                    f"extension {extension.name}@{version.canonical} requirements",
                    str(extension.path),
                    constraints,
                    diagnostics,
                    sources=extension.sources,
                    path=("versions", index, "requirements"),
                )
        for parameter in self.database.objects("parameter"):
            antecedent = self._defined_by(parameter, diagnostics=diagnostics)
            self._add_requirement(
                antecedent,
                parameter.data.get("requirements"),
                f"parameter {parameter.name} requirements",
                str(parameter.path),
                constraints,
                diagnostics,
                sources=parameter.sources,
            )

    def _add_configuration_constraints(
        self,
        constraints: list[tuple[Condition, str]],
        diagnostics: list[ArchitectureDiagnostic],
        catalog: Mapping[str, Any],
        domains: Mapping[str, ParameterDomain],
    ) -> None:
        known_names = set(catalog)
        listed_names = {selection.name for selection in self.configuration.extensions}
        for selection in self.configuration.extensions:
            if selection.name not in catalog:
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "unknown-extension",
                        f"Extension `{selection.name}` does not exist",
                        source=self._extension_location(selection.name),
                    )
                )
                continue
            matching = self._matching_versions(selection.name, selection.requirements)
            if not matching:
                requirements = ", ".join(str(item) for item in selection.requirements)
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "unknown-extension-version",
                        f"Extension `{selection.name}` has no version {requirements}",
                        source=self._extension_location(selection.name),
                    )
                )
                continue
            requested = ExtensionTerm(selection.name, selection.requirements)
            any_version = ExtensionTerm(selection.name)
            label = f"configuration {selection.presence.value} extension {selection.name}"
            if selection.presence is Presence.MANDATORY:
                constraints.append((requested, label))
            elif selection.presence is Presence.PROHIBITED:
                constraints.append((negate(requested), label))
            else:
                constraints.append((implies(any_version, requested), label))

        if self.kind is ConfigurationKind.FULL or not self.configuration.additional_extensions:
            for name in sorted(known_names - listed_names):
                constraints.append(
                    (negate(ExtensionTerm(name)), f"configuration excludes extension {name}")
                )

        for name, value in self.configuration.params.items():
            domain = domains.get(name)
            if domain is None:
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "unknown-parameter",
                        f"Parameter `{name}` does not exist",
                        source=self._config_location("params", name),
                    )
                )
                continue
            if not domain.accepts(value):
                diagnostics.append(
                    ArchitectureDiagnostic(
                        "parameter-domain",
                        f"Parameter `{name}` value {value!r} is outside its declared domain",
                        source=self._config_location("params", name),
                    )
                )
                continue
            parameter = self.database.get("parameter", name)
            constraints.append(
                (
                    ParameterTerm(name, ParameterOperator.EQUAL, value),
                    f"configuration parameter {name}={value!r}",
                )
            )
            constraints.append(
                (self._defined_by(parameter), f"configuration parameter {name} is defined")
            )

        try:
            requirements = parse_condition(
                self.configuration.requirements,
                source=self.configuration.sources.document,
                path=("requirements",),
            )
            requirements = self._resolve_condition(
                requirements,
                sources=self.configuration.sources,
                source_text=self.configuration.source_text,
            )
            constraints.append((requirements, "configuration requirements"))
        except IdlError as error:
            diagnostics.append(
                ArchitectureDiagnostic(
                    "invalid-idl-condition",
                    str(error),
                    label="configuration requirements",
                    source=self.configuration.sources.document,
                )
            )
        except DataError as error:
            diagnostics.append(
                ArchitectureDiagnostic(
                    "invalid-condition",
                    str(error),
                    source=self._config_location("requirements"),
                )
            )

        if self.kind is ConfigurationKind.FULL and not diagnostics:
            # A full implementation supplies a value for every parameter that
            # can exist for its exact extension set and supported XLENs.
            temporary = ConditionSolver(
                SolverContext(extension_versions=catalog, parameter_domains=domains)
            )
            for condition, label in constraints:
                temporary.add(condition, label)
            if temporary.check() is SolverStatus.SAT:
                for parameter in self.database.objects("parameter"):
                    if parameter.name in self.configuration.params:
                        continue
                    if temporary.check((self._defined_by(parameter),)) is not SolverStatus.UNSAT:
                        diagnostics.append(
                            ArchitectureDiagnostic(
                                "missing-parameter",
                                f"Parameter `{parameter.name}` must have a value in a full "
                                "configuration",
                            )
                        )

    def _config_location(self, *path: str | int) -> str | None:
        span = self.configuration.sources.nearest(*path)
        return None if span is None else span.label

    def _extension_location(self, name: str) -> str | None:
        data = self.configuration.to_dict()
        for group in (
            "implemented_extensions",
            "mandatory_extensions",
            "non_mandatory_extensions",
            "prohibited_extensions",
        ):
            for index, item in enumerate(data.get(group, ())):
                if item["name"] == name:
                    return self._config_location(group, index)
        return None

    def _add_requirement(
        self,
        antecedent: Condition,
        raw_requirement: Any,
        label: str,
        source: str,
        constraints: list[tuple[Condition, str]],
        diagnostics: list[ArchitectureDiagnostic],
        *,
        sources: SourceMap | None = None,
        path: Sequence[str | int] = ("requirements",),
    ) -> None:
        if raw_requirement is None:
            return
        try:
            requirement = self._resolve_condition(
                parse_condition(raw_requirement, source=source, path=path), sources=sources
            )
        except IdlError as error:
            diagnostics.append(
                ArchitectureDiagnostic(
                    "invalid-idl-condition", str(error), label=label, source=source
                )
            )
            return
        except DataError as error:
            diagnostics.append(
                ArchitectureDiagnostic("invalid-condition", str(error), source=source)
            )
            return
        constraints.append((implies(antecedent, requirement), label))

    def _defined_by(
        self,
        record: Record,
        *,
        diagnostics: list[ArchitectureDiagnostic] | None = None,
    ) -> Condition:
        raw = record.data.get("definedBy", True)
        if isinstance(raw, str):
            raw = {"extension": {"name": raw}}
        try:
            return self._condition(raw, record)
        except (DataError, IdlError) as error:
            if diagnostics is None:
                raise ArchitectureError(str(error)) from error
            diagnostics.append(
                ArchitectureDiagnostic(
                    "invalid-idl-condition" if isinstance(error, IdlError) else "invalid-condition",
                    str(error),
                    source=str(record.path),
                )
            )
            return parse_condition(False)

    def _condition(
        self,
        raw: Any,
        record: Record,
        path: Sequence[str | int] = ("definedBy",),
    ) -> Condition:
        return self._condition_binding.resolve_record(raw, record, path)

    def _resolve_condition(
        self,
        condition: Condition,
        *,
        sources: SourceMap | None = None,
        source_text: str | None = None,
    ) -> Condition:
        return self._condition_binding.resolve(condition, sources=sources, source_text=source_text)

    def _matching_versions(
        self, name: str, requirements: Sequence[VersionRequirement]
    ) -> tuple[ExtensionVersion, ...]:
        versions = self._catalog.get(name)
        if versions is None:
            return ()
        return tuple(
            candidate
            for candidate in versions
            if all(
                requirement.matches(candidate.version, versions=versions)
                for requirement in requirements
            )
        )

    def _extension_versions_with(
        self, name: str, accepted: set[QueryPresence]
    ) -> tuple[ExtensionVersion, ...]:
        extension = self._require_extension(name)
        return tuple(
            version
            for version in extension.versions
            if self.condition_presence(ExtensionTerm(name, _exact(version.canonical))) in accepted
        )

    def _require_extension(self, name: str) -> Extension:
        return self.database.extension(name)

    def _ensure_queryable(self) -> None:
        if self._static_diagnostics:
            raise ArchitectureError(
                "; ".join(diagnostic.message for diagnostic in self._static_diagnostics)
            )
        if self._base_status is SolverStatus.UNSAT:
            raise ArchitectureError("the configuration constraints conflict")

    def _require_solver(self) -> ConditionSolver:
        if self._solver is None:
            raise ArchitectureError("configured architecture has no usable solver")
        return self._solver

    def _presence_with(
        self, assumptions: Sequence[Condition], condition: Condition
    ) -> QueryPresence:
        self._ensure_queryable()
        assumptions = tuple(self._resolve_condition(item) for item in assumptions)
        condition = self._resolve_condition(condition)
        solver = self._require_solver()
        possible = solver.check((*assumptions, condition))
        if possible is SolverStatus.UNSAT:
            return QueryPresence.ABSENT
        mandatory = solver.check((*assumptions, negate(condition)))
        if mandatory is SolverStatus.UNSAT:
            return QueryPresence.MANDATORY
        if possible is SolverStatus.UNKNOWN or mandatory is SolverStatus.UNKNOWN:
            return QueryPresence.DEFERRED
        return QueryPresence.POSSIBLE

    def _architecture_constraints(self) -> tuple[tuple[Condition, str], ...]:
        configuration_labels = {label for _, label in self._configuration_constraints_only()}
        return tuple(item for item in self._constraints if item[1] not in configuration_labels)

    def _configuration_constraints_only(self) -> tuple[tuple[Condition, str], ...]:
        prefixes = ("configuration ",)
        return tuple(item for item in self._constraints if item[1].startswith(prefixes))


def _is_extension_choice(label: str) -> bool:
    """Return whether *label* is an extension that the configuration lists or excludes."""
    return "configuration " in label and " extension " in label


def _checked_model(solver: ConditionSolver, *, compatibility: bool = False) -> ArchitectureCheck:
    """Recheck after temporary queries before requesting a concrete model."""
    purpose = (
        "whether the configurations are compatible"
        if compatibility
        else "whether the configuration is valid"
    )
    status = solver.check()
    if status is SolverStatus.UNSAT:
        return ArchitectureCheck(
            ArchitectureCheckStatus.UNSAT,
            (
                ArchitectureDiagnostic(
                    "incompatible" if compatibility else "unsatisfiable",
                    "the configuration constraints conflict",
                ),
            ),
            conflict=solver.minimal_conflict(_is_extension_choice),
        )
    if status is SolverStatus.SAT:
        try:
            return ArchitectureCheck(ArchitectureCheckStatus.VALID, model=solver.model())
        except SolverUnknownError as error:
            message = str(error)
    else:
        message = f"UDB could not decide {purpose}"
    return ArchitectureCheck(
        ArchitectureCheckStatus.DEFERRED,
        (ArchitectureDiagnostic("solver-unknown", message),),
    )


def _exact(version: str) -> tuple[VersionRequirement, ...]:
    return parse_version_requirements(f"= {version}")


def _mentions_extension(condition: Condition, name: str) -> bool:
    from riscv_udb.conditions.expressions import AllOf, AnyOf, ExactlyOne, Implies, NoneOf, Not

    if isinstance(condition, ExtensionTerm):
        return condition.name == name
    if isinstance(condition, (AllOf, AnyOf, ExactlyOne, NoneOf)):
        return any(_mentions_extension(child, name) for child in condition.children)
    if isinstance(condition, Not):
        return _mentions_extension(condition.child, name)
    if isinstance(condition, Implies):
        return _mentions_extension(condition.antecedent, name) or _mentions_extension(
            condition.consequent, name
        )
    return False


__all__ = [
    "ArchitectureCheck",
    "ArchitectureCheckStatus",
    "ArchitectureDiagnostic",
    "ArchitectureError",
    "ConfiguredArchitecture",
    "CsrField",
    "DeferredQuery",
    "QueryPresence",
]
