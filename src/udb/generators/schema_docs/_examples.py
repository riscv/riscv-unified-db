# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""YAML examples and literal values for schema pages."""

from __future__ import annotations

import json
from io import StringIO
from typing import Any

from ruamel.yaml import YAML
from ruamel.yaml.representer import SafeRepresenter

STYLE = (
    "{{padding: '1rem', backgroundColor: 'var(--ifm-color-emphasis-100)', "
    "borderLeft: '4px solid var(--ifm-color-primary)', borderRadius: '4px', marginBottom: '1rem'}}"
)


def details(anchor: str | None = None) -> str:
    """Open a styled block. The anchor is on ``<details>``, so the site records it."""
    anchor_attribute = f' id="{anchor}"' if anchor else ""
    return f"<details{anchor_attribute} style={STYLE}>\n"


SUMMARY = "<summary style={{cursor: 'pointer', fontWeight: 'bold'}}>"


def value_text(value: Any) -> str:
    """Show a schema literal: scalars as text, collections as JSON."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, dict | list):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


# YAML 1.1 line breaks that a plain or single-quoted scalar cannot keep.
_LINE_BREAKS = ("\x85", "\u2028", "\u2029")


class _Representer(SafeRepresenter):
    def represent_str(self, value: str):
        style = '"' if any(char in value for char in _LINE_BREAKS) else None
        return self.represent_scalar("tag:yaml.org,2002:str", value, style=style)


_Representer.add_representer(str, _Representer.represent_str)


def dump(value: Any) -> str:
    """Serialize example data as block-style YAML in insertion order.

    Lines are not folded, because folding can change strings with repeated spaces.
    """
    yaml = YAML(typ="safe", pure=True)
    yaml.Representer = _Representer
    yaml.default_flow_style = False
    yaml.sort_base_mapping_type_on_output = False
    yaml.allow_unicode = True
    yaml.width = 2**31 - 1
    output = StringIO()
    yaml.dump(value, output)
    return output.getvalue()


def _truth(value: Any) -> bool:
    return value is not None and value is not False


def _title(example: Any, fallback: str) -> str:
    value = example.get("_title") if isinstance(example, dict) else None
    return value_text(value if _truth(value) else fallback)


def example_text(value: Any) -> str:
    """Serialize example data in source insertion order, stripping root metadata."""
    if not isinstance(value, dict | list):
        return value_text(value)
    if isinstance(value, dict):
        value = {key: child for key, child in value.items() if not key.startswith("_")}
    return dump(value)


def quick_start(examples: list[Any]) -> str:
    selected = [
        example
        for example in examples
        if isinstance(example, dict) and _truth(example.get("_quick_start"))
    ]
    if not selected:
        return ""
    return "## Quick Start\n\n" + "".join(
        f"**{_title(example, 'Example')}:**\n```yaml\n{example_text(example)}\n```\n\n"
        for example in selected
    )


def full_examples(examples: list[Any]) -> str:
    selected = [
        example
        for example in examples
        if not (isinstance(example, dict) and _truth(example.get("_quick_start")))
    ]
    if not selected:
        return ""
    text = "## Examples\n\n"
    for index, example in enumerate(selected, 1):
        title = _title(example, f"Example {index}")
        text += (
            f"{details()}{SUMMARY}{title}</summary>\n\n"
            f"```yaml\n{example_text(example)}\n```\n\n</details>\n\n"
        )
    return text


def property_example(name: str, examples: list[Any]) -> str:
    anchor = name.lower().replace("_", "-") + "-example"
    example = examples[0] if examples else None
    return (
        f"{details(anchor)}{SUMMARY}<code>{name}</code> example"
        f"</summary>\n\n```yaml\n{example_text(example)}\n```\n\n</details>\n\n"
    )
