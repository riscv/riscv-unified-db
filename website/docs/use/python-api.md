---
title: Python API
sidebar_position: 6
---

# UDB Python API

The `riscv_udb` package is the Python interface to the RISC-V Unified Database. It loads the bundled
standard ISA data, resolves inheritance and overlays, validates data against the JSON schemas, and
answers configuration queries with a solver.

## Installation

Add the `riscv-udb` package to your project. The import name is `riscv_udb`.

```shell
uv add riscv-udb
```

To install only the `riscv-udb` command, see [Install and Use UDB](../getting-started/users.md).

In a checkout, use `uv run python your_script.py` and `uv run riscv-udb --help`.

## API stability

The public API is the names in `riscv_udb.__all__`, `riscv_udb.idl.__all__`, and `riscv_udb.generators.__all__`,
and the methods and properties of the objects that they return. Use only these names. All other
modules, for example `riscv_udb.database.resolver` or `riscv_udb.generators.cpp_hart`, are internal. They
can change in any release without notice. `tests/python/test_public_api.py` lists the public
names.

## Database queries

`Database.bundled()` gives the standard ISA data. Overlays are applied and inheritance is
expanded. All calls in a process share one database, so the data loads only once. A database
is not configured. Use it to query all data, for example all extensions:

```python
from riscv_udb import Database

db = Database.bundled()
for extension in db.extensions:
    print(extension.name, extension.long_name)

zvkg = db.extension("Zvkg")
print(zvkg.description)
print(zvkg["versions"][0]["state"])
```

Each record kind has a typed record class, a plural property, and a singular lookup:

| Kind              | Class            | Property            | Lookup                      |
| ----------------- | ---------------- | ------------------- | --------------------------- |
| extension         | `Extension`      | `extensions`        | `extension(name)`           |
| instruction       | `Instruction`    | `instructions`      | `instruction(name)`         |
| CSR               | `Csr`            | `csrs`              | `csr(name)`                 |
| parameter         | `Parameter`      | `parameters`        | `parameter(name)`           |
| exception code    | `ExceptionCode`  | `exception_codes`   | `exception_code(name)`      |
| interrupt code    | `InterruptCode`  | `interrupt_codes`   | `interrupt_code(name)`      |
| register file     | `RegisterFile`   | `register_files`    | `register_file(name)`       |
| profile           | `Profile`        | `profiles`          | `profile(name)`             |
| profile family    | `ProfileFamily`  | `profile_families`  | `profile_family(name)`      |
| profile release   | `ProfileRelease` | `profile_releases`  | `profile_release(name)`     |
| manual            | `Manual`         | `manuals`           | `manual(name)`              |
| manual version    | `ManualVersion`  | `manual_versions`   | `manual_version(name)`      |

All records are `Record` instances. A record is an immutable mapping of its YAML data, with
`name`, `long_name`, `description`, `path` (the source path), and `to_dict()` (a mutable copy).
`Instruction`, `Csr`, `Parameter`, and the codes also have `defined_by`, a `Condition`. Use
`condition.extension_names` and `condition.parameter_names` to get the names in a condition:

```python
for parameter in db.parameters:
    print(parameter.name, sorted(parameter.defined_by.extension_names))
```

`db.objects(kind)` and `db.get(kind, name)` work for all kinds.

Use `Database.from_path(path, schemas_path=...)` for a different ISA tree. Both constructors
take `overlays=[...]`, a list of overlay directories. An overlay directory uses the same
relative paths as the ISA tree. Overlay files can be partial records. Overlays apply in the
given order with JSON Merge Patch: maps merge, arrays and scalars replace, and null removes a
key. Inheritance then expands `$inherits`, merges parents in order and then child overrides,
and applies `$remove`. The files do not change.

To load faster, give `workers=N` to `Database.bundled()` or `Database.from_path()`. The YAML
files are then parsed in `N` processes. Each worker process imports your main module, so put
the script code under `if __name__ == "__main__":`:

```python
from riscv_udb import Database


def main() -> None:
    db = Database.bundled(workers=8)
    ...


if __name__ == "__main__":
    main()
```

## Schema validation

`db.validate()` validates every record against its JSON schema. It uses only local or bundled
Draft 7 schemas. It reports the source path and the failed field. A missing schema or a schema
version mismatch is an error. Validation does not insert `default` values or change records.

## Versions

RISC-V versions and requirements are immutable values:

```python
from riscv_udb import Database, Version, VersionRequirement

version = Version.parse("1.2")
assert version.canonical == "1.2.0"
assert version.to_rvi() == "1p2"

requirement = VersionRequirement.parse(">= 1.1")
assert requirement.matches(version)

sm = Database.bundled().extension("Sm")
assert sm.version("1.12").canonical == "1.12.0"
assert requirement.matches(sm.version("1.12").version)
```

`VersionRequirement` supports `=`, `!=`, `<`, `<=`, `>`, `>=`, and `~>`. A bare version means exact
equality. The compatible operator `~>` uses the extension's ordered version metadata, not SemVer.
Versions stay compatible upward until the next release marked `breaking: true`. For `~>`, pass
`versions=extension.version_set` to `matches()`, or call `extension.compatible_versions(version)`.
A missing or empty requirement list becomes `>= 0.0.0`. Extension version metadata, changes, and
returned collections are immutable.

## Configurations

Configuration declarations are immutable values, separate from architecture solving:

```python
from riscv_udb import Configuration

rv64 = Configuration.load("rv64")
assert rv64.mxlen == 64
custom = Configuration.load("my-config.yaml")
for selection in custom.extensions:
    print(selection.name, selection.presence, selection.requirements)
```

`Configuration(mapping)` and `Configuration.from_yaml(text, source=...)` accept explicit inputs. The
`_`, `rv32`, `rv64`, and profile configurations (for example `RVA23U64`) are bundled. See
[Bundled configurations](./configurations.md#bundled-configurations). Parsing validates schemas and version
syntax, accepts extension name/version pairs in full configurations, and keeps parameter values and
requirements. `non_mandatory_extensions` becomes optional presence. `to_dict()` returns a mutable
serializable copy. Overlay and compatible-configuration declarations are kept as metadata. Parsing
does not follow repository paths implicitly. A configuration parsed from text, a file, or a bundled
resource keeps its original YAML in `source_text` for exact IDL diagnostics. A configuration made
from a mapping has no original text. `source_text` is not compared and `to_dict()` does not include
it.

## Configured architectures

`db.configure(configuration)` makes an immutable `ConfiguredArchitecture`. The argument is a
`Configuration`, the name of a bundled configuration, or the path of a configuration file:

```python
from riscv_udb import Database, QueryPresence

db = Database.bundled()
arch = db.configure("rv64")  # or db.configure("my-config.yaml")

assert arch.extension_presence("I") is QueryPresence.MANDATORY
check = arch.check()
assert check.status.name == "VALID"
print([inst.name for inst in arch.possible_instructions])
```

`ConfiguredArchitecture` combines extension-version catalogs, parameter domains, YAML and compiled
IDL conditions, and configuration declarations. Queries return `QueryPresence` (`MANDATORY`,
`POSSIBLE`, `ABSENT`, `DEFERRED`). Queries include extension presence, version presence,
instructions, CSRs, CSR fields, exception codes, interrupt codes, parameters, profiles, encoding
overlaps, CSR address overlaps, and compatibility (`arch.compatible_with(other)`). A query that
depends on an undecidable solver query returns `DEFERRED` or `UNKNOWN`. `arch.check()` returns an
`ArchitectureCheck` with status `VALID`, `UNSAT`, or `DEFERRED`. An unsatisfiable configuration
reports labeled conflicts. Invalid custom IDL requirements give source-aware
`invalid-idl-condition` diagnostics.

Use `arch.parameter_domain(name)` to get the `ParameterDomain` of a parameter. A domain gives
membership (`accepts`), bounds, and complete enumeration (`enumerate_values(limit=...)`) without a
solver:

```python
domain = arch.parameter_domain("MXLEN")
assert domain.accepts(64)
```

`arch.instruction_operation(name, effective_xlen=...)` and `arch.csr_behavior(name, ...)` compile
IDL in the context of the configuration. The result holds the type-checked syntax tree.

## Conditions

Conditions parse into immutable expressions that support three-valued evaluation and Z3 solving:

```python
from riscv_udb import EvaluationContext, TruthValue, parse_condition

condition = parse_condition(
    {
        "allOf": [
            {"extension": {"name": "Zicsr"}},
            {"param": {"name": "MXLEN", "equal": 64}},
        ]
    }
)
assert condition.evaluate(EvaluationContext(xlen=64)) is TruthValue.UNKNOWN
known = EvaluationContext(extensions={"Zicsr": "2.0.0"}, parameters={"MXLEN": 64})
assert condition.evaluate(known) is TruthValue.TRUE
closed = EvaluationContext(xlen=64, closed_world_extensions=True, closed_world_parameters=True)
assert condition.evaluate(closed) is TruthValue.FALSE
```

Condition expressions represent extension requirements, parameter comparisons, XLEN constraints,
free terms, conjunction, disjunction, negation, implication, exactly-one (`oneOf`), none-of
(`noneOf`), and unresolved `idl()` blocks. `parse_condition(data)` parses raw YAML condition data.
`condition.to_data()` converts back to deterministic data. `condition.evaluate(context)` does
three-valued evaluation (`TRUE`, `FALSE`, `UNKNOWN`). `condition.partial_evaluate(context)`
simplifies known subexpressions. `normalize(condition)` applies Boolean identities. A parsed
condition that contains `idl()` has `has_unresolved == True` and evaluates to `UNKNOWN` when its
value depends on IDL logic. The IDL condition compiler replaces those leaves with ordinary
conditions. Configured architectures do this before solver encoding.

## IDL

`riscv_udb.idl` parses IDL text into source-aware syntax trees:

```python
from riscv_udb import idl

expression = idl.parse_expression("XLEN / 8")
print(expression.to_idl())
operation = idl.parse_instruction_operation("X[xd] = X[xs1] + X[xs2];")
```

The parse functions are `parse`, `parse_isa`, `parse_function_body`, `parse_instruction_operation`,
`parse_expression`, `parse_constraint_body`, and `parse_for_loop`. Every syntax node is an
`idl.Node` with `to_idl()` and `to_h()`. A parse failure raises `IdlSyntaxError`. Type errors raise
`IdlTypeError` or `IdlSemanticError`. All IDL errors are `IdlError` instances. The node classes in
`riscv_udb.idl.ast`, the symbol table, the type system, and the analysis passes are internal.

## Errors

All errors that `riscv_udb` raises for bad data or bad input are `UdbError` instances. `DataError` is the
base for data, schema (`SchemaError`), configuration (`ConfigurationError`), condition
(`ConditionError`), domain (`DomainError`), and architecture (`ArchitectureError`) errors. A lookup
of a missing record raises `ObjectNotFoundError`.

## Generators

`riscv_udb.generators` has one function for each `riscv-udb generate` command. The function name is
`generate_<command>`, and it takes the same options. A function that makes one file returns its
text. A function that makes a directory writes it and returns the relative paths that changed.
With `check=True`, it writes nothing and returns the paths that are different.

```python
from riscv_udb import Database
from riscv_udb.generators import generate_config_header, generate_encoding

db = Database.bundled()
arch = db.configure("my-full-config.yaml")  # config-header needs a full configuration
arch.check()  # VALID, UNSAT, or DEFERRED
header = generate_config_header(arch, "c")  # or "sv"
decode = generate_encoding(db, "sv", xlen=64, extensions=["I", "M"])
```

The functions are `generate_config_header`, `generate_encoding`, `generate_instruction_table`,
`generate_extension_document`, `generate_cpp_hart`, `generate_profile_configs`,
`generate_schema_docs`, and `generate_schema_bundle`. See [Generators](./generators.md).

## Command line

The `riscv-udb` command gives the same functions. `riscv-udb --help` lists the commands, and `--help` at
each level shows the options. `python -m riscv_udb` gives the same commands.

```shell
riscv-udb list extensions
riscv-udb show profile RVI20U64
riscv-udb validate cfg -c rv64
riscv-udb generate config-header -c my-config.yaml -o config.h
riscv-udb generate cpp-hart -c rv64 -o build/hart
```

`--database`, `--schema-dir`, and `--overlay` select other data.
