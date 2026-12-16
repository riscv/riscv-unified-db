# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Short type text and reference links for MDX pages."""

from __future__ import annotations

import re
from typing import Any

from riscv_udb.errors import UdbError
from riscv_udb.generators.schemas._examples import value_text


class SchemaDocsError(UdbError):
    """Schema documentation cannot be generated safely or faithfully."""


def anchor_for(*parts: str) -> str:
    return "-".join(re.sub(r"[^a-z0-9]+", "-", part.lower()).strip("-") for part in parts if part)


def heading_anchor(text: str) -> str:
    """Return the ID that the site gives to a heading with *text*."""
    return re.sub(r"[^a-z0-9_\- ]", "", text.lower()).replace(" ", "-")


def is_object(schema: Any) -> bool:
    """Return whether *schema* describes the keys of an object."""
    return (
        isinstance(schema, dict)
        and schema.get("type") in (None, "object")
        and (
            "properties" in schema
            or "patternProperties" in schema
            or isinstance(schema.get("additionalProperties"), dict)
            or schema.get("type") == "object"
        )
    )


def choices(schema: Any) -> tuple[str, list[Any]]:
    """Return the composition keyword of *schema* and its alternatives."""
    if isinstance(schema, dict):
        for key in ("oneOf", "anyOf"):
            if key in schema:
                return key, schema[key]
    return "", []


def literal_list(values: list[Any]) -> str:
    return " \\| ".join(f"`{value_text(value)}`" for value in values)


class TypeFormatter:
    def __init__(self, name: str, schemas: dict[str, dict[str, Any]]) -> None:
        self.name = name
        self.schemas = schemas
        self.schema = schemas[name]
        self.version = self.schema["$id"]

    def type_text(self, schema: Any) -> str:
        """Return a one-line type, without the details of nested objects."""
        if schema is True:
            return "`any`"
        if schema is False:
            return "`never`"
        if "$ref" in schema:
            return self.ref_link(schema["$ref"])
        if "const" in schema:
            return f"`{value_text(schema['const'])}` (constant)"
        if "enum" in schema:
            return literal_list(schema["enum"])
        key, options = choices(schema)
        if options:
            texts = list(dict.fromkeys(self.type_text(option) for option in options))
            if len(texts) == 1:
                return texts[0]
            return ("One of: " if key == "oneOf" else "Any of: ") + " \\| ".join(texts)
        kind = schema.get("type")
        if kind == "array":
            items = schema.get("items", True)
            return f"Array&lt;{self.type_text(items)}&gt;"
        if kind is None and is_object(schema):
            kind = "object"
        return f"`{kind}`" if kind else "`any`"

    def ref_link(self, ref: str) -> str:
        if ref.startswith(("http://", "https://")):
            return f"[`{ref}`]({ref})"
        filename, _, fragment = ref.partition("#")
        if filename == "json-schema-draft-07.json":
            return "[`JSON Schema`](http://json-schema.org/draft-07/schema#)"
        filename = filename or self.name
        parts = fragment.strip("/").split("/") if fragment.strip("/") else []
        page = filename.removesuffix(".json")
        if parts[:1] == ["$defs"] and len(parts) >= 2:
            # A pointer into a definition, such as /$defs/a/properties/b, is shown as a.b.
            label = ".".join([parts[1], *parts[3::2]])
            anchor = heading_anchor(parts[1])
        else:
            label = page + (f"#{fragment}" if parts else "")
            anchor = ""
        if filename == self.name:
            target = f"#{anchor}" if anchor else "#"
        else:
            version = self.schemas[filename]["$id"]
            prefix = "./" if version == self.version else f"../{version}/"
            target = f"{prefix}{page}.mdx" + (f"#{anchor}" if anchor else "")
        return f"[`{label}`]({target})"

    def resolve(self, ref: str) -> Any:
        """Return the local schema that *ref* names, or None."""
        filename, _, fragment = ref.partition("#")
        target: Any = self.schemas.get(filename or self.name)
        for part in fragment.strip("/").split("/") if fragment.strip("/") else []:
            if not isinstance(target, dict):
                return None
            target = target.get(part.replace("~1", "/").replace("~0", "~"))
        return target

    def description(self, schema: Any) -> str:
        """Return the description of *schema*, or of the definition that it references."""
        seen = set()
        while isinstance(schema, dict):
            if "description" in schema:
                return schema["description"]
            ref = schema.get("$ref")
            if not isinstance(ref, str) or ref in seen:
                return ""
            seen.add(ref)
            schema = self.resolve(ref)
        return ""
