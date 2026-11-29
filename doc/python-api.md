<!--
SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# UDB Python API

`udb` is the Python interface to the RISC-V Unified Database. It queries and resolves the bundled
standard ISA records, validates schemas and configured architectures, compiles IDL, and generates
artifacts.

## Installation

You need only [uv](https://docs.astral.sh/uv/). The package is not on PyPI.

Install the `udb` command:

```shell
uv tool install git+https://github.com/riscv/riscv-unified-db
```

Run the command without installation:

```shell
uvx --from git+https://github.com/riscv/riscv-unified-db udb --help
```

In a checkout, run commands and scripts in the project environment:

```shell
uv run udb --help
uv run python your_script.py
```

## Database queries

The raw data is the unconfigured source database. It is not resolved for an XLEN, extension set, or
configuration. To analyze full architecture semantics, use
`database.resolve().configure(configuration)`.

```python
from udb import Database

db = Database.bundled()
zvkg = db.extension("Zvkg")
print(zvkg.name)
print(zvkg["long_name"])

for instruction in db.instructions:
    print(instruction.name)
```

Use `Database.from_path(path, schemas_path=...)` to query a different raw UDB tree. `objects(kind)`
returns all records. `get(kind, name)` returns one record. The properties `extensions`,
`instructions`, `csrs`, and `profiles` and their singular lookup methods give typed views of the
common record kinds. Records are immutable mappings. `record.path` is the source path, and
`record.to_dict()` returns a mutable copy.

Resolve YAML inheritance and apply custom overlays with `Database.resolve()`:

```python
resolved = db.resolve()
print(resolved.profile("RVI20U64")["extensions"]["I"]["presence"])

# Overlay directories use the same relative paths as the standard ISA tree.
custom = db.resolve(overlays=["my-isa-overlay"])
```

The result is an immutable `ResolvedDatabase` with the same query methods. Overlay files can be
partial records. Overlays apply in the given order with JSON Merge Patch: maps merge, arrays and
scalars replace, and null removes a key. Inheritance then expands `$inherits`, merges parents in
order and then child overrides, and applies `$remove`. Null in an inheritance override stays null.
The source database and files do not change.

## Versions

RISC-V versions and requirements are immutable values:

```python
from udb import Database, Version, VersionRequirement, parse_version_requirements

version = Version.parse("1.2")
assert version.canonical == "1.2.0"
assert version.to_rvi() == "1p2"

requirement = VersionRequirement.parse(">= 1.1")
assert requirement.matches(version)
assert parse_version_requirements([">= 1", "< 2"]) == (
    VersionRequirement.parse(">= 1"),
    VersionRequirement.parse("< 2"),
)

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

## Resolved data, sources, and references

`resolved.documents` gives the resolved mappings by relative source path. `$child_of` and
`$parent_of` record inheritance relationships. Data `$ref` links stay as references and are not
expanded. Resolution does not apply schema defaults, select extension versions, evaluate
configurations or conditions, or compile IDL. Use `resolved.configure(configuration)` to make a
configured architecture with solver-backed condition and presence queries.

Raw records and resolved databases have immutable source metadata. `record.source_at(...)` and
`resolved.source_at(document, ...)` return a `SourceSpan` for the field that defined the value. The
span has the logical source, overlay layer, one-based line and column range, scalar style, and
related YAML comments. Inherited fields point to the parent definition. Overlay values point to the
overlay definition. If exact metadata is missing, the result is `None`. Source metadata is not in
`to_dict()` or serialized data.

Resolution also captures the original source text. `resolved.source_text(path, layer=...)` returns
the YAML text that defines a value. `resolved.idl_sources` holds the effective IDL files, and
`resolved.idl_source_layers` holds their original overlay versions.
`resolved.resolve_idl_include(owner, filename)` resolves only captured sources, from the owner's
layer and original location. It does not open input directories again or use bundled files in their
place. These snapshots stay usable after you remove the custom input files.

Use `resolved.reference_at(document, ...)` to examine a mapping that contains `$ref`.
`DataReference.target` follows a data link lazily and returns a source-aware `ResolvedNode`, so you
can safely follow cyclic relationships one edge at a time. `SchemaReference` identifies a JSON
Schema link and is not followed through the database. `resolved.references()` lists both kinds and
does not expand them.

## Schema validation

Schema validation is explicit. It uses only local or bundled Draft 7 schemas:

```python
validated = db.resolve(validate=True)
validated.validate()  # also available on an existing resolved database

custom_source = Database.from_path("my-isa", schemas_path="my-schemas")
custom_source.resolve(validate=True)
```

Validation checks every resolved document and reports the source path and the failed field. A
missing schema or a schema version mismatch is an error. Validation does not insert `default`
values or change records. YAML keys that become the same JSON key are rejected.

For lower-level validation, use `SchemaStore(db.schemas_root).validate(record, source="name.yaml")`.
`SchemaStore.versioned_uri("ext_schema.json#")` returns the schema URI with the bundled version
prefix. Use it when you serialize records. Queries and validation do not change the record's
`$schema`.

## Serialization

Write resolved data as a deterministic YAML tree:

```python
resolved = Database.bundled().resolve(validate=True)
resolved.write("build/resolved-isa")
```

The output keeps source-relative document paths and writes sorted `index.yaml` and `index.json`
manifests. It removes documents that the previous manifest lists but the new data does not. If the
database has a schema store, the output uses versioned schema URIs. The in-memory database does not
change. Repeated writes of the same data give the same bytes. Absolute `$source` values are
rejected because they make the output not portable. Serialization errors identify the logical
document and the JSON Pointer of the unsupported value. A private ownership manifest records
hashes, so a later write does not delete a stale file that a user changed.

`write_config(mapping, path)` writes configuration mappings with the same canonical YAML or JSON
encoding. It does not add a `$source` field. `write_resolved_schemas(SchemaStore(...), output)`
writes schemas to `<schema-name>/<version>/<schema-name>` and sets each `$id` to its canonical
publication URL. Published schema JSON keeps the source member order. `dumps_yaml()` and
`dumps_json()` give the canonical encoders for callers that own their output stream. Generic JSON
sorts mapping keys. YAML keeps scalar key types and quotes strings that YAML 1.1 would read
incorrectly.

## Command-line interface

The package installs the `udb` command. Some examples:

```shell
udb list extension
udb show extension Zvkg
udb --database spec/std/isa --schema-dir spec/schemas list extension
udb show profile RVI20U64
udb validate data
udb --overlay my-isa-overlay show profile RVI20U64
udb --database my-isa --schema-dir my-schemas validate data
udb --database my-isa --schema-dir my-schemas resolve -o build/resolved-isa
udb --schema-dir my-schemas generate schema-bundle -o build/schemas
udb validate cfg -c rv64
udb validate cfg -c my-configuration.yaml
udb --overlay my-isa-overlay validate cfg -c my-configuration.yaml
udb --database my-isa --schema-dir my-schemas validate cfg -c my-configuration.yaml
udb --database spec/std/isa --schema-dir spec/schemas --overlay spec/custom/isa/qc_iu validate cfg -c cfgs/qc_iu.yaml
```

`python -m udb` gives the same commands.

## Configuration validation

`udb validate cfg` accepts a YAML configuration path or a bundled name (`_`, `rv32`, or `rv64`). It
resolves the selected database and explicit overlays. Then it checks configuration consistency,
including IDL requirements. It prints `<name>: valid`, `unsat`, or `deferred`. Diagnostics go to
standard error. The exit status is 0 only for `valid`, 1 for an inconsistent configuration, and 2
for configuration input errors or an undecided check. `--strict-partial` requires every
configurable choice to be fixed. To validate resolved ISA documents against their schemas, use
`udb validate data`. This command does not
type-check every instruction or CSR body. It does not follow the `arch_overlay` declaration of a
configuration. Overlays with checkout-relative IDL includes, such as `qc_iu`, need the checkout
source database (`--database`), as shown above.

Each proved configuration conflict shows as a separate entry, with requirement reasons, rules, and
original source locations when available. Array assignments summarize repeated values and list a
limited number of other indexed values. These are input facts, not individually proved causes. The
definition condition of a parameter is different from its supplied value. Unknown core labels show
as raw labels. This presentation does not change solver decisions or conflict membership. Invalid
IDL stays an error diagnostic. Displayed values and rule or IDL snippets keep literal whitespace,
also when their previews are truncated.

## Instruction table

Generate the complete instruction table from bundled or explicit data:

```shell
udb generate instruction-table
udb generate instruction-table --config rv32 --output instructions.txt
udb --database my-isa --schema-dir my-schemas --overlay my-overlay generate instruction-table
```

`--config` accepts the bundled `_`, `rv32`, and `rv64` configurations or a YAML path. The
configuration does not filter instructions or select their RV32/RV64 encodings. File output
overwrites an existing file but does not create missing parent directories. Stdout and files use
UTF-8 with LF newlines. Stdout contains only the artifact. Input and output errors exit with
status 2.

The source API is `udb.generators.instruction_table.render_instruction_table(source=None, file_name=None)`.
`source` accepts a raw or resolved database or a configured architecture. The default is bundled
data. `generate_instruction_table(source=None, output=None, stdout=None)` writes and returns the
text. `udb.architecture.instruction_fields.InstructionFieldBuilder` gives validated immutable descriptors with
ordered opcode and decode ranges, sign extension, shifts, exclusions, and source locations.

## Encodings

Generate generic C encodings, a SystemVerilog decode package, or the Go assembler fragment:

```shell
udb generate c-encoding --config rv32 -o encoding.out.h
udb generate sv-decode --config rv64 -o riscv_decode_package.svh
udb generate go-encoding --config _ -o inst.go
```

The APIs are `udb.generators.encodings.c.generate_c_encoding`,
`udb.generators.encodings.systemverilog.generate_sv_decode`, and `udb.generators.encodings.go.generate_go`. Each accepts a
configured architecture. The C and SystemVerilog generators get exception names from `udb.generators.prose`.
Callers with pre-rendered rows can supply `udb.generators.encodings.inputs.ExceptionRecord` values
instead. Extension selection filters by name only and projects encodings to `RV32`, `RV64`, or
`BOTH`. It does not filter by configuration presence.

## Extension documents

Generate extension documentation as standalone AsciiDoc:

```shell
udb generate extension-document -e Zba@latest -o build/Zba
udb generate extension-document --config rv64 -e Zicsr -o build/Zicsr --include-implied
udb render pdf build/Zba/Zba.adoc -o build/Zba/Zba.pdf
```

Source generation is offline. It uses the configured architecture, the `udb.generators.prose` service,
packaged templates, and explicit revision and date metadata. It does not run Git or a renderer. PDF
output runs an installed official `asciidoctor-pdf`. You can supply themes, fonts, images, timeouts,
and output paths. The source API is `udb.generators.extension_docs.generate_extension_document()` with
`DocumentOptions`. `udb.generators.extension_docs.pdf.render_extension_pdf()` runs the external renderer.

## Configuration headers

Generate fully configured C and SystemVerilog headers without a native toolchain:

```shell
udb generate config-c-header --config my-full-config.yaml
udb generate config-sv-header -c my-full-config.yaml -o build/config.svh
udb --database my-isa --schema-dir my-schemas --overlay my-overlay generate config-c-header -c my-full-config.yaml
```

A configuration is an explicit path or a bundled name (`_`, `rv32`, or `rv64`). There is no implicit
checkout lookup. The default `_`, partial configurations, incomplete full configurations, and
inconsistent or undecidable configurations fail with exit status 2. Unsupported macro identifiers
and collisions also fail. File output creates missing parent directories. File and stdout output is
UTF-8 with LF newlines, independent of locale and `PYTHONIOENCODING`. Stdout contains only the
header. Output I/O errors exit with status 2.

The source API returns a complete string and does not write files:

```python
from udb import Configuration, Database
from udb.generators.config_headers import generate_config_header

architecture = (
    Database.bundled().resolve().configure(Configuration.from_file("my-full-config.yaml"))
)
c_header = generate_config_header(architecture, "c")
sv_header = generate_config_header(architecture, "svh")
```

## Layout authoring

Regenerate all layout-derived architecture files:

```shell
udb author layouts --root .
udb author layouts --root . --check
udb author layouts --root . --collection qc-iu --check
udb author layouts --root generated --collection standard --collection qc-iu
```

The layout renderer supports only interpolation, conditionals, and bounded loops. Generation adds a
source warning to each output and replaces files atomically. `--check` reports drift and exits with
status 1. It does not change files.

The default is the standard layouts. `--collection qc-iu` selects the QC CSR layouts. Repeat
`--collection` to select more than one collection. Input errors exit with status 2.

`--source-root DIR` reads templates from an explicit source tree and does not use packaged
resources. Without it, a complete local source set has priority over bundled templates. A partial
source set is an error. If the output root has no source templates, generation uses the bundled
layouts offline. The API also accepts immutable caller-defined collections. Their source and output
roots do not have to be under the standard ISA:

```python
from pathlib import Path, PurePosixPath
from udb import LayoutCollection, LayoutJob, generate_layouts, get_layout_collection

generate_layouts(
    Path("generated"),
    collections=(get_layout_collection("qc_iu"),),
    source_root=Path("explicit-source-tree"),
)
vendor = LayoutCollection(
    name="vendor",
    source_root=PurePosixPath("templates"),
    output_root=PurePosixPath("custom/csrs"),
    jobs=(
        LayoutJob(
            PurePosixPath("example.layout"),
            PurePosixPath("example.yaml"),
            {"number": 1},
        ),
    ),
)
generate_layouts(Path("generated"), collections=(vendor,), source_root=Path("vendor-data"))
```

Job paths are relative to the logical source and output roots of the collection. `source_root=`
selects the physical input tree. The first positional argument selects the physical output tree. If
a source is not in the input tree, it is read from the same path in the data root (see
[Bundled data](#bundled-data)). Job inputs are recursively immutable snapshots. Plans record
template and recipe-code dependencies, reject duplicate ownership and source aliases, and write only
their own outputs.

For other generators, `udb.generators.files.GeneratedFile` describes output bytes, ownership,
dependencies, and permissions. `AuthoringPlan(outputs).apply(root, check=True)` reports drift.
Without `check=True`, it writes the outputs. Each file replacement is atomic, but a plan is not a
transaction across the tree. The caller controls the output tree during generation. The optional
`GeneratedFile.overwrite_prefixes` tuple permits replacement only of files that start with one of
the nonempty byte prefixes. When you supply it, unowned existing files are rejected before any
write, also in check mode.

Layout directives use `{{ value }}` and `{% ... %}`. A layout that emits native configured-prose
tags must quote the complete tag as an expression. The layout renderer then writes it literally for
the later configured-prose rendering.

## Configured prose

Render configuration-sensitive instruction and CSR prose offline from captured database and
configuration data:

```python
from udb import Configuration, Database
from udb.generators.prose import CapturedProse, ProseInputs, native_prose_values, render_native

resolved = Database.bundled().resolve()
inputs = ProseInputs.from_database(resolved, Configuration.builtin("rv64"))
scalar = CapturedProse.from_record(resolved, resolved.csr("stvec"), "fields", "BASE", "description")
text = render_native(scalar, native_prose_values(scalar, inputs))
```

`render_native` uses the bounded layout expression engine. `native_prose_values` projects the typed
extension, parameter, selected-width, cache-granularity, and code-row inputs that the captured
scalar uses. Structured generators should use `resolve_all_exception_records`.
`resolved_exception_names` selects only the codes that the configuration makes available. These
APIs do not open checkout files or run Git or a solver. There is no configured-prose CLI.

## Bundled data

Bundled data comes from one data root, at repository-relative paths such as `spec/std/isa`,
`spec/schemas`, `spec/custom/isa/qc_iu`, `cfgs`, and `src/udb/generators/cpp_hart/runtime`. In a checkout,
including an editable install, the data root is the repository, so edits apply immediately. In an
installed wheel, the data root is `udb/_data`, which holds a copy of the same paths. The wheel
contains the standard ISA YAML, IDL, AsciiDoc sources, authoring layouts, JSON schemas, the `qc_iu`
custom extension, the generic configurations, and the C++ runtime without its native tests. To get
these resources directly, use `udb.resources.package_data_root()`:

```python
from udb.resources import package_data_root

isa_data = package_data_root() / "spec" / "std" / "isa"
schemas = package_data_root() / "spec" / "schemas"
```

The Python source code is licensed under BSD-3-Clause-Clear. The bundled database contains material
under BSD-3-Clause-Clear and CC-BY-4.0. The distribution includes the license texts, the attribution
notice, and REUSE metadata.

## Configurations

Configuration declarations are immutable values, separate from architecture solving:

```python
from udb import Configuration

rv64 = Configuration.builtin("rv64")
assert rv64.mxlen == 64
custom = Configuration.from_file("my-config.yaml")
for selection in custom.extensions:
    print(selection.name, selection.presence, selection.requirements)
```

`Configuration(mapping)` and `Configuration.from_yaml(text, source=...)` accept explicit inputs. The
generic `_`, `rv32`, and `rv64` configurations are bundled. Parsing validates schemas and version
syntax, accepts extension name/version pairs in full configurations, and keeps parameter values and
requirements. `non_mandatory_extensions` becomes optional presence. `to_dict()` returns a mutable
serializable copy. Overlay and compatible-configuration declarations are kept as metadata. Parsing
does not follow repository paths implicitly. A configuration parsed from text, a file, or a bundled
resource keeps its original YAML in `source_text` for exact IDL diagnostics. A configuration made
from a mapping has no original text. `source_text` is not compared and `to_dict()` does not include
it.

## Parameter domains

`ParameterDomain` interprets parameter schemas without a solver:

```python
from udb import Database, ParameterDomain, SchemaStore

db = Database.bundled().resolve()
record = db.get("parameter", "MXLEN")
domain = ParameterDomain.from_schema(record["schema"], schema_store=SchemaStore(db.schemas_root))
assert domain.enumerate_values(limit=2) == (32, 64)
assert domain.accepts(64)
```

Domains support bounds, enums, arrays, local references, and `allOf` intersections. Membership,
emptiness, singleton values, and complete bounded enumeration use JSON Schema semantics. Defaults
are annotations only. Enumeration raises an error when the complete result is larger than the
limit. Unsupported schema shapes or analyses fail explicitly.

## Conditions

Conditions parse into immutable expressions that support three-valued evaluation and Z3 solving:

```python
from udb import EvaluationContext, TruthValue, parse_condition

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

## Configured architectures

`ResolvedDatabase.configure(configuration)` makes an immutable `ConfiguredArchitecture`:

```python
from udb import Configuration, Database, QueryPresence

db = Database.bundled().resolve()
arch = db.configure(Configuration.builtin("rv64"))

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

`udb.architecture.diagnostics.explain_conflict(arch, check)` returns immutable explanation entries
in `check.conflict` order. Each entry keeps its complete original `label`, also when the display is
truncated, and any captured source spans and details. `format_check_diagnostics(arch, check)`
returns the matching stderr lines. It does not read sources again or make solver queries. The
`ArchitectureCheck` and its diagnostics do not change.

## Configured reports and instruction matching

`udb.cli.reports` gives immutable extension and parameter reports and fixed-bit instruction
matching (`InstructionMatcher`, `decode_variable`). The `udb inspect` command uses these APIs:

```shell
udb inspect extension I -c rv64
udb inspect encoding fff10093 --width 32
```

## Profile configuration generation

`udb.generators.profile_configs.profile_configuration(resolved, name)` converts a profile to an immutable
partial `Configuration`. It keeps the declared mandatory and optional requirements and the profile
requirements. Strict conversion adds solver-proven mandatory extensions at their minimum possible
compatible versions. Invalid or undecidable inputs are errors. `strict=False` gives only the
declared configuration. It does not solve or claim consistency.

`profile_configuration_plan(resolved, names=None)` returns an `AuthoringPlan` of deterministic
`<profile>.yaml` files. It computes all selected configurations before it writes, and uses atomic
output and symlink checks. An explicit selection does not touch other files. The CLI resolves
bundled or explicit source data and accepts explicit overlays:

```shell
udb generate profile-configs -o generated-profiles
udb generate profile-configs --profile RVI20U32 -o generated-profiles
udb generate profile-configs --profile RVI20U32 -o generated-profiles --check
udb --database my-isa --schema-dir my-schemas --overlay my-overlay generate profile-configs -o generated-profiles
```

Generation exits with status 0 on success. `--check` prints the relative paths that differ and
exits with status 1 without writing. Invalid input or output errors exit with status 2. Generation
does not need a repository or network access. Profile execution-width requirements do not set
machine MXLEN.

Existing selected outputs must have the generated-profile header. Thus, if you select a
source-profile directory by mistake, its records are not overwritten. Names must not collide when
case is ignored. Output that IDL or YAML cannot represent is rejected before any write.

## IDL parsing and semantics

`udb.idl` parses expressions, function bodies, instruction operations, constraints, loops, and ISA
files into source-aware syntax trees. Nodes have `to_idl()` and `to_h()`. `idl.from_h()` restores
serialized trees. Parse failures raise `IdlSyntaxError`. Semantic failures raise `IdlTypeError` or
`IdlSemanticError`. Evaluation that cannot find a value raises `IdlValueUnknown`.

Type checking and execution use an explicit `SymbolTable` and `IdlEnvironment` from
`udb.idl.symbols`. ISA checking registers types, function signatures, and globals before it checks
bodies. A standalone function body needs a local scope and its expected return type:

```python
from udb import idl
from udb.idl.symbols import IdlEnvironment, SymbolTable
from udb.idl.types import Type, TypeKind

symbols = SymbolTable(IdlEnvironment(mxlen=64))
definitions = idl.parse_isa(
    "%version: 1.0\n"
    "function increment { returns Bits<8> arguments Bits<8> value "
    "description { Increment a value. } body { return value + 1; } }\n"
)
definitions.type_check(symbols)
symbols.push(None)
symbols.add("__expected_return_type", Type(TypeKind.BITS, width=8))
body = idl.parse_function_body(
    "Bits<8> values[2]; "
    "for (Bits<8> i = 0; i < 2; i++) { values[i] = increment(i); } "
    "return values[1];"
)
body.type_check(symbols)
assert body.return_value(symbols) == 2
symbols.pop()
```

`global_clone()` copies global bindings. `deep_clone()` copies all scopes. Both isolate mutable
bindings, nested values, and memoization, and keep immutable types and sources.
`deep_clone(clone_values=False)` also isolates mutation. Tables made from the same environment own
their mutable bindings independently.

IDL rejects duplicate declarations in the same scope but permits shadowing of outer scopes. An
unknown conditional write invalidates its destination. It does not keep a previously known value.

## Architecture-bound IDL

`udb.architecture.idl.compile.ArchitectureCompiler(architecture)` loads captured global and include sources
and returns owned `CompiledIdl` contexts:

```python
from udb.architecture.idl.compile import ArchitectureCompiler

compiler = ArchitectureCompiler(arch)
operation = compiler.compile_instruction("addi", effective_xlen=64)
operation.ast.type_check(operation.symtab)
print(operation.source.label, operation.effective_xlen)
```

`compile_function`, `compile_csr`, and `compile_field` give the related bodies, binding
environments, and expected return types. An explicit execution width must be possible for the
architecture and must apply to the object. Field reset evaluation uses machine MXLEN, not
instruction XLEN, but the requested execution width is still validated. `return_value()` evaluates
a fresh clone and does not change the compiled context.

`arch.instruction_operation("addi", effective_xlen=64)` and
`arch.csr_behavior("misa", effective_xlen=64)` give these compiled contexts directly. Instruction
XLEN is required. CSR behavior keeps its compiler-owned return context and source mapping.

`compiler.type_check()` returns `ArchitectureTypeCheckResult`. Its `checked` tuple records the
contexts it tried, and `diagnostics` records failures. An applicable instruction without an optional
`operation()` gives an immutable `unavailable` record with the context, the record and behavior
source, the behavior, and the reason. These are not successful checks. `.ok` means no type
diagnostics. `.complete` also requires no unavailable contexts. `.raise_errors()` reports only
diagnostics. Direct compilation of a missing body raises `DataError`. Empty bodies that are present
are checked. Malformed bodies are errors.

CSR descriptors have integer addresses and field existence, base, and reset properties. For dynamic
access types, use `field.type(effective_xlen)`. Field sw-write bitfields keep all structurally
applicable source fields, also when an explicit field is absent from the configured implementation.

`udb.idl.value_bounds.min_value(node, symtab)` and `max_value(node, symtab)` give conservative value
bounds. Source spans keep the original file coordinates for captured includes and YAML bodies.

## IDL analysis and source generation

`udb.idl.passes` gives standalone passes over compiled contexts:

```python
from udb.idl.passes import prune, source_registers, to_adoc

optimized = prune(operation.ast, operation.symtab)
print(source_registers(optimized, operation.symtab))
adoc_source = to_adoc(optimized)
```

Pruning owns its output tree and cloned binding values. `reachable_functions` and
`reachable_exceptions` compute transitive closures. Their optional caches are caller-owned and
specialize function argument contexts. `referenced_csrs`, `source_registers`, and
`destination_registers` find dependencies. Immutable `RegisterRef` records keep the register file
and the known or generated index. `return_values` returns conditional expression alternatives and
does not guess a definite value.

`constexpr`, `control_flow`, and `written` give hart analyses. `DecodeEncoding`, `DecodeVariable`,
`build_decode_tree`, and `DecodeGenerator` give decoder analysis and C++ source generation,
including implementation guards, hint order, and variable exclusions.

`to_adoc` and `to_option_adoc` generate AsciiDoc source. Rendering is a separate step that uses the
official external Asciidoctor or asciidoctor-pdf. No renderer is bundled.

The IDL syntax-highlighting definition is `doc/src/prism/idl.js`, registered with the Prism
renderer of the documentation site. A generated TextMate grammar supports the VS Code extension.
These definitions are separate from the Python compiler and add no dependency to the installed
package.

## IDL conditions

`udb.idl.conditions.compile_idl_condition(text, symtab, source=...)` parses and type-checks a
constraint body and returns a symbolic `udb.conditions.expressions.Condition`. Parameters and extension
predicates stay symbolic, also when the table contains configured values. The caller's bindings and
scope do not change. `resolve_idl_conditions(condition, symtab)` recursively replaces IDL leaves. It
keeps logical siblings, owner and version antecedents, and reason metadata.

Translation supports Boolean logic and implication, the six comparisons, parameter element, range,
and size selectors, array membership, extension and version predicates, XLEN equality, and
statically bounded loops. Loop controls and comparison operands must be compile-time constants and
must not depend on parameters. Unknown operands, unsupported constructs, and unbounded loops raise
source-aware IDL errors. There are no fallbacks to free propositions or guessed values.

Architecture requirements use a separate lazy, translation-only symbol table. This prevents a
circular dependency on runtime presence queries. Captured YAML and configuration source coordinates
are kept. The generic configurations are valid with compiled requirements. The rv32 SXLEN invariant
proves the seven 64-bit supervisor extensions absent. Runtime version callbacks also prove
catalog-impossible versions absent.

## Schema documentation

Schema MDX generation is in the default install and works offline:

```python
from udb.database.schema import SchemaStore
from udb.generators.schema_docs import SchemaDocumentation, generate_schema_docs

docs = SchemaDocumentation()  # bundled schemas; no ISA database or checkout needed
page = docs.render("config_schema.json")
plan = docs.plan("schema-docs")
changed = plan.apply("schema-docs")
assert not plan.apply("schema-docs", check=True)
limits = docs.notices  # located warnings about presentation limits

custom = SchemaDocumentation(SchemaStore("my-schemas"))
custom.plan("custom-docs").apply("custom-docs")
drift = generate_schema_docs("schema-docs", check=True)
```

The CLI is `udb [--schema-dir DIR] generate schema-docs -o DIR [--check]`. `--diagnostics` writes
one JSON document with the status, paths, and all located notices. Input and output failures exit
with status 2 and write an error document. `--schema NAME.json --output-file reference/schema.mdx`
selects one page. All-page generation includes versioned category metadata and an index that keeps
historical pages. Check mode returns missing or different owned paths and does not write. It exits
with status 1 on drift and 2 on invalid input. By default, an existing MDX file that is different is
not replaced. `--replace-current` permits replacement only of canonical pages of the selected
current schemas, not of other or historical output. If historical page names change, plan again.
Unknown keywords and unsupported schemas fail explicitly. No refs are fetched and no renderer runs.

## C++ hart source generation

Generate C++ hart and ISS source trees offline from configured architectures:

```python
from pathlib import Path
from udb import Configuration, Database
from udb.generators.cpp_hart import CppHartGenerator

resolved = Database.bundled().resolve()
architecture = resolved.configure(Configuration.builtin("rv32"))
generator = CppHartGenerator([architecture])
generator.generate(Path("generated-hart"))
```

`CppHartGenerator.plan()` gives deterministic output bytes, modes, ownership, input hashes, and
unavailable instruction-operation contexts before it writes. More than one configuration can share
one output tree when you supply `build_name`. `RuntimeResources.from_path(ROOT)` selects an explicit
checkout or resource root. By default, the C, C++, GDB, and Renode assets come from the data root.
Native unit tests are included only when the root contains them, as a checkout does. Generation
does not run Git, CMake, a compiler, a formatter, dependency installation, or the network.

The CLI is:

```sh
udb generate cpp-hart -c rv32 -o generated-hart
udb generate cpp-hart -c rv32 -c rv64 --build-name both -o generated-both
```

Use the global `--database`, `--schema-dir`, and repeatable `--overlay` options for explicit
inputs. Configuration overlays are not found implicitly. `--config-dir` resolves named YAML
selectors for `--all-configs`. `--build-type` accepts `Debug`, `RelWithDebInfo`, `Release`, or
`Asan`. `--check` reports drift and does not write.
