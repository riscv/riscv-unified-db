# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""MDX pages and the schema index."""

from __future__ import annotations

import re
from typing import Any

from riscv_udb.database.serialization import SCHEMAS_BASE_URL
from riscv_udb.generators.schemas._examples import (
    full_examples,
    property_example,
    quick_start,
    value_text,
)
from riscv_udb.generators.schemas._types import (
    TypeFormatter,
    anchor_for,
    choices,
    heading_anchor,
    is_object,
)

TABLE = "| Field | Type | Required | Description |\n|-------|------|----------|-------------|\n"


WORDS = {
    "csr": "CSR",
    "defs": "Definitions",
    "ext": "Extension",
    "inst": "Instruction",
    "isa": "ISA",
    "mmr": "MMR",
    "prm": "PRM",
    "var": "Variable",
}


def title_for(name: str) -> str:
    words = name.removesuffix(".json").split("_")
    return " ".join(WORDS.get(word, word.capitalize()) for word in words)


CONSTRAINTS = {
    "pattern": "pattern",
    "format": "format",
    "minLength": "minimum length",
    "maxLength": "maximum length",
    "minimum": "minimum",
    "maximum": "maximum",
    "exclusiveMinimum": "greater than",
    "exclusiveMaximum": "less than",
    "multipleOf": "multiple of",
    "minItems": "minimum items",
    "maxItems": "maximum items",
    "uniqueItems": "unique items",
    "minProperties": "minimum keys",
    "maxProperties": "maximum keys",
    "default": "default",
}


def constraints(schema: Any) -> str:
    if not isinstance(schema, dict):
        return ""
    return ", ".join(
        f"{label} `{value_text(schema[key])}`"
        for key, label in CONSTRAINTS.items()
        if key in schema
    )


def escape_angles(text: str) -> str:
    return text.replace("<", "&lt;").replace(">", "&gt;")


def table_description(text: str) -> str:
    return escape_angles(text.split("\n\n")[0].replace("\n", " ").strip())


def escape_markdown(text: str) -> str:
    result = []
    backtick = False
    for line in text.rstrip("\n").split("\n"):
        if line.strip().startswith(">"):
            result.append(line)
            continue
        rendered = ""
        for char in line:
            if char == "`":
                backtick = not backtick
            rendered += escape_angles(char) if not backtick else char
        result.append(rendered)
    return "\n".join(result)


class PageRenderer(TypeFormatter):
    def generate(self) -> str:
        title = title_for(self.name)
        frontmatter = (
            "---\n"
            f"title: {title} ({self.version})\n"
            f"sidebar_label: {title}\n"
            "custom_edit_url: null\n"
            f"# This file is auto-generated from {self.name}\n"
            "# Do not edit manually - run `mise run gen` to regenerate\n"
            "---\n"
        )
        body = [self.header(title)]
        examples = self.schema.get("examples")
        if examples is not None:
            body.append(quick_start(examples))
        definitions = self.schema.get("$defs", {})
        key, options = choices(self.schema)
        if options and self.internal_object_refs(options):
            body.append(self.variants_section(key, options))
            referenced = {option["$ref"].rsplit("/", 1)[-1] for option in options}
            definitions = {
                name: schema for name, schema in definitions.items() if name not in referenced
            }
        elif options:
            body.append("## Structure\n\n" + self.options(key, options, ""))
        has_fields = is_object(self.schema) and bool(self.rows(self.schema))
        if has_fields:
            body.append("## Fields\n\n" + self.table(self.schema, ""))
        if definitions:
            body.append(self.defs_section(definitions, has_fields or bool(options)))
        if examples is not None:
            body.append(full_examples(examples))
        body.append(
            f'<p className="schema-footer">Generated from <code>spec/schemas/{self.name}</code> '
            "by <code>riscv-udb dev schema-docs</code>.</p>\n"
        )
        content = "\n\n".join(body)
        if "<details" in content:
            return (
                f"{frontmatter}\n\n"
                "import AnchorOpenDetails from '@site/src/components/AnchorOpenDetails';\n\n"
                f"<AnchorOpenDetails />\n\n{content}"
            )
        return frontmatter + "\n\n" + content

    def header(self, title: str) -> str:
        url = f"{SCHEMAS_BASE_URL}/{self.name}/{self.version}/{self.name}"
        meta = f"Version `{self.version}` · [JSON file]({url})"
        draft = re.search(r"draft-(\d+)", self.schema.get("$schema", ""))
        if draft:
            meta += f" · [JSON Schema draft {draft[1]}](https://json-schema.org/draft-{draft[1]})"
        result = f'# {title}\n\n<p className="schema-meta">{meta}</p>\n\n'
        if self.schema.get("description"):
            result += escape_markdown(self.schema["description"]) + "\n\n"
        marker = self.schema.get("properties", {}).get("$schema", {})
        if isinstance(marker, dict) and "const" in marker:
            result += (
                f'A YAML file that starts with `$schema: "{marker["const"]}"` must match this '
                "schema. The fields table lists the keys of the file. A ✓ marks a required "
                "field. Select a linked type to see its definition."
            )
        elif not self.rows(self.schema) and not choices(self.schema)[1]:
            result += f"Other schemas refer to these definitions with `{self.name}#/$defs/<name>`."
        else:
            result += "A ✓ marks a required field. Select a linked type to see its definition."
        return result + "\n"

    def internal_object_refs(self, options: list[Any]) -> bool:
        definitions = self.schema.get("$defs", {})
        return all(
            isinstance(option, dict)
            and option.get("$ref", "").startswith("#/$defs/")
            and is_object(definitions.get(option["$ref"].rsplit("/", 1)[-1]))
            for option in options
        )

    def variant_label(self, name: str, definition: dict[str, Any]) -> str:
        kind = definition.get("properties", {}).get("type", {})
        if isinstance(kind, dict) and kind.get("const") not in (None, False):
            return value_text(kind["const"])
        return name.replace("_", " ")

    def variants_section(self, key: str, options: list[dict[str, Any]]) -> str:
        label = {"oneOf": "one of", "anyOf": "any of"}[key]
        result = (
            "## Variants\n\n"
            f"This schema accepts **{label}** the following variants, distinguished by the `type` field:\n\n"
        )
        definitions = [
            self.schema["$defs"][option["$ref"].rsplit("/", 1)[-1]] for option in options
        ]
        labels = [
            self.variant_label(option["$ref"].rsplit("/", 1)[-1], definition)
            for option, definition in zip(options, definitions, strict=True)
        ]
        for label in labels:
            result += f"- [{label}](#{heading_anchor(label)})\n"
        result += "\n"
        for label, definition in zip(labels, definitions, strict=True):
            result += f"### `{label}`\n\n"
            if "description" in definition:
                result += escape_markdown(definition["description"]) + "\n\n"
            parts = self.details_of(definition, anchor_for(label))
            result += "\n\n".join(part.strip() for part in parts) + "\n\n"
        return result

    def defs_section(self, definitions: dict[str, Any], referenced: bool) -> str:
        result = "## Definitions\n\n"
        if referenced:
            result += "Named types that the fields on this page refer to.\n\n"
        for name, definition in definitions.items():
            anchor = heading_anchor(name)
            parts = [f"### `{name}`"]
            if definition.get("description"):
                parts.append(escape_markdown(definition["description"]))
            parts += self.definition_body(definition, anchor)
            result += "\n\n".join(part.strip() for part in parts) + "\n\n"
        return result

    def definition_body(self, schema: dict[str, Any], anchor: str) -> list[str]:
        details = self.details_of(schema, anchor)
        parts = []
        if "$ref" in schema:
            parts.append(f"Same as {self.ref_link(schema['$ref'])}.")
        elif "enum" in schema:
            values = "".join(f"- `{value_text(value)}`\n" for value in schema["enum"])
            parts.append("**Allowed values:**\n\n" + values)
        limits = constraints(schema)
        if not details and not parts:
            parts.append(f"**Type:** {self.type_text(schema)}" + (f", {limits}" if limits else ""))
        elif limits:
            parts.append(f"**Constraints:** {limits}")
        parts += details
        if "examples" in schema:
            parts.append(property_example(anchor, f"{anchor}-example", schema["examples"]))
        return parts

    def details_of(self, schema: Any, path: str) -> list[str]:
        """Return the tables and options that describe the content of *schema*."""
        if not isinstance(schema, dict) or "$ref" in schema:
            return []
        parts = []
        if is_object(schema) and self.rows(schema):
            parts.append(self.table(schema, path))
        if schema.get("type") == "array" and self.has_details(schema.get("items")):
            parts += ["Each item:", *self.details_of(schema["items"], anchor_for(path, "item"))]
        key, options = choices(schema)
        if any(self.option_has_details(option) for option in options):
            parts.append(self.options(key, options, path))
        return parts

    def has_details(self, schema: Any) -> bool:
        if not isinstance(schema, dict) or "$ref" in schema:
            return False
        if is_object(schema) and self.rows(schema):
            return True
        if schema.get("type") == "array":
            return self.has_details(schema.get("items"))
        return any(self.option_has_details(option) for option in choices(schema)[1])

    def option_has_details(self, option: Any) -> bool:
        return isinstance(option, dict) and (
            "description" in option or bool(constraints(option)) or self.has_details(option)
        )

    def options(self, key: str, options: list[Any], path: str) -> str:
        parts = ["Exactly one of:" if key == "oneOf" else "One or more of:"]
        for index, option in enumerate(options, 1):
            text = f"**Option {index}:** {self.type_text(option)}"
            description = table_description(self.description(option))
            if description:
                text += f" — {description}"
            limits = constraints(option) if isinstance(option, dict) else ""
            if limits:
                text += f" ({limits})"
            parts.append(text)
            parts += self.details_of(option, anchor_for(path, f"option-{index}"))
        return "\n\n".join(part.strip() for part in parts)

    def rows(self, schema: dict[str, Any]) -> list[tuple[str, str, str, Any, bool]]:
        """Return (label, summary, anchor key, schema, required) for each key of *schema*."""
        required = schema.get("required", [])
        properties = schema.get("properties", {})
        # Required properties first; equal keys keep their schema order.
        result = [
            (f"`{name}`", f"<code>{name}</code>", name, value, name in required)
            for name, value in sorted(properties.items(), key=lambda item: item[0] not in required)
            if not (isinstance(value, dict) and value.get("type") == "null")
        ]
        patterns = schema.get("patternProperties", {})
        for index, (pattern, value) in enumerate(patterns.items(), 1):
            key = "key" if len(patterns) == 1 else f"key-{index}"
            label = "Key matching `{}`".format(pattern.replace("|", "\\|"))
            result.append((label, "each matching value", key, value, False))
        other = schema.get("additionalProperties")
        if isinstance(other, dict):
            result.append(("Any other key", "each other value", "other-key", other, False))
        return result

    def table(self, schema: dict[str, Any], path: str) -> str:
        result = TABLE
        blocks = ""
        for label, summary, key, value, required in self.rows(schema):
            anchor = anchor_for(path, key)
            kind = self.type_text(value)
            if self.has_details(value):
                kind += f" [↓&nbsp;details](#{anchor}-schema)"
                blocks += self.nested_block(summary, value, anchor)
            description = (
                "Set by UDB tooling to the path of the source file. Do not set it."
                if key == "$source"
                else table_description(self.description(value))
            )
            if isinstance(value, dict) and "examples" in value:
                description += f" [↓&nbsp;example](#{anchor}-example)"
                blocks += property_example(key, f"{anchor}-example", value["examples"])
            result += f"| {label} | {kind} | {'✓' if required else ''} | {description.strip()} |\n"
        if blocks:
            result += "\n" + blocks
        return result

    def nested_block(self, subject: str, schema: dict[str, Any], anchor: str) -> str:
        content = "\n\n".join(part.strip() for part in self.details_of(schema, anchor))
        if schema.get("type") == "array":
            subject = f"each item of {subject}"
            schema = schema.get("items", {})
        noun = "Fields" if is_object(schema) and self.rows(schema) else "Options"
        return (
            f'<details id="{anchor}-schema" className="schema-details">\n'
            f"<summary>{noun} of {subject}</summary>\n\n{content}\n\n</details>\n\n"
        )


def _version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version[1:].split("."))


def render_index(pages: dict[str, set[str]], current: dict[str, str]) -> str:
    """Render the index: one card per current schema, then the older versions.

    *pages* maps each version to its page names. *current* maps each current schema page name
    to its version.
    """
    content = [
        "---\ntitle: Schema Reference\nsidebar_position: 1\n---\n",
        (
            "# Schema Reference\n\n"
            "UDB uses JSON Schema to define and validate the structure of YAML files in `spec/`. "
            "Each card shows the current version of one schema.\n"
        ),
        (
            "## About Schema Versions\n\n"
            "Schemas are versioned independently of the UDB repository. Each schema file declares "
            "its version in the `$id` field. When a schema format changes, a new version is created "
            "to maintain backward compatibility with existing data files. See "
            "[Schema Versions](/docs/data/schema-versions).\n"
        ),
    ]
    if not pages:
        content.append("No schema documentation found.")
        return "\n\n".join(content).rstrip() + "\n"
    cards = (
        "## Schemas\n\n"
        "<div style={{display: 'grid', gridTemplateColumns: "
        "'repeat(auto-fill, minmax(220px, 1fr))', gap: '1rem', marginBottom: '2rem'}}>\n\n"
    )
    for name, version in sorted(current.items()):
        cards += (
            "<div style={{padding: '1rem', border: '1px solid var(--ifm-color-emphasis-300)', borderRadius: '8px'}}>\n"
            f'  <strong><a href="./{version}/{name}">{title_for(name)}</a></strong><br />\n'
            '  <span className="badge badge--secondary" style={{marginTop: '
            f"'0.4rem', display: 'inline-block'}}}}>{version}</span>\n"
            "</div>\n\n"
        )
    content.append(cards + "</div>\n\n")
    older: dict[str, list[str]] = {}
    for version, names in pages.items():
        for name in names:
            if current.get(name) != version:
                older.setdefault(name, []).append(version)
    if older:
        rows = ["## Older versions\n"]
        for name in sorted(older):
            links = ", ".join(
                f"[{version}](./{version}/{name})"
                for version in sorted(older[name], key=_version_key, reverse=True)
            )
            note = "" if name in current else " (no longer used)"
            rows.append(f"- {title_for(name)}{note}: {links}")
        content.append("\n".join(rows) + "\n")
    return "\n\n".join(content).rstrip() + "\n"
