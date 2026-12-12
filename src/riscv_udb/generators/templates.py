# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The template language of layouts and prose fields.

A template has ``{{ expression }}``, ``{% if %}``/``{% elif %}``/``{% else %}``/``{% endif %}``,
``{% for name in values %}``/``{% endfor %}``, and ``{# comment #}`` tags. Expressions are a
small subset of Python. They cannot call functions or read builtins, imports, or files.
Rendering has limits on steps, output size, and loop length.
"""

from __future__ import annotations

import ast
import operator
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from riscv_udb.errors import LayoutError

_OPENING_TAG = re.compile(r"{{|{%|{#")
_MAX_NESTING = 64
_MAX_TEMPLATE_NODES = 10_000
_MAX_EXPRESSION_CHARACTERS = 4096
_MAX_EXPRESSION_NODES = 256
_MAX_RENDER_STEPS = 100_000
_MAX_OUTPUT_CHARACTERS = 16 * 1024 * 1024


@dataclass(frozen=True)
class Text:
    value: str


@dataclass(frozen=True)
class Expression:
    value: str


@dataclass(frozen=True)
class If:
    branches: tuple[tuple[str | None, tuple[object, ...]], ...]


@dataclass(frozen=True)
class For:
    variable: str
    values: str
    body: tuple[object, ...]


@dataclass
class _RenderBudget:
    steps: int = 0
    characters: int = 0

    def consume(self, source: Path, *, characters: int = 0) -> None:
        self.steps += 1
        self.characters += characters
        if self.steps > _MAX_RENDER_STEPS:
            raise LayoutError(f"{source}: layout rendering exceeds {_MAX_RENDER_STEPS} steps")
        if self.characters > _MAX_OUTPUT_CHARACTERS:
            raise LayoutError(
                f"{source}: layout output exceeds {_MAX_OUTPUT_CHARACTERS} characters"
            )


def _tokenize(template: str, source: Path) -> list[tuple[str, str]]:
    tokens: list[tuple[str, str]] = []
    cursor = 0
    trim_next_newline = False
    while match := _OPENING_TAG.search(template, cursor):
        opening = match.group()
        if opening == "{#":
            raise LayoutError(f"{source}: unterminated or unsupported layout delimiter")
        text = template[cursor : match.start()]
        if trim_next_newline:
            text = re.sub(r"\A\r?\n", "", text, count=1)
            trim_next_newline = False
        closing = "}}" if opening == "{{" else "%}"
        end = _tag_end(template, match.end(), closing)
        if end is None:
            raise LayoutError(f"{source}: unterminated or unsupported layout delimiter")
        body = template[match.end() : end]
        if body.startswith("-"):
            body = body[1:]
            if re.search(r"(?:^|\n)[ \t]*\Z", text):
                text = re.sub(r"[ \t]*\Z", "", text)
        if text:
            tokens.append(("text", text))
        if body.endswith("-"):
            body = body[:-1]
            trim_next_newline = True
        tokens.append(("expression" if opening == "{{" else "tag", body.strip()))
        cursor = end + len(closing)
    text = template[cursor:]
    if trim_next_newline:
        text = re.sub(r"\A\r?\n", "", text, count=1)
    if any(delimiter in text for delimiter in ("{{", "{%", "{#")):
        raise LayoutError(f"{source}: unterminated or unsupported layout delimiter")
    if text:
        tokens.append(("text", text))
    return tokens


def _tag_end(template: str, start: int, closing: str) -> int | None:
    """Find a tag terminator while ignoring terminator text inside Python strings."""

    quote: str | None = None
    triple = False
    escaped = False
    index = start
    while index < len(template):
        if quote is None:
            if template.startswith(closing, index):
                return index
            if template[index] in {"'", '"'}:
                quote = template[index]
                triple = template.startswith(quote * 3, index)
                index += 3 if triple else 1
                continue
        elif escaped:
            escaped = False
        elif template[index] == "\\":
            escaped = True
        elif triple and template.startswith(quote * 3, index):
            quote = None
            triple = False
            index += 3
            continue
        elif not triple and template[index] == quote:
            quote = None
        index += 1
    return None


def parse(template: str, source: Path) -> tuple[object, ...]:
    root: list[object] = []
    current = root
    stack: list[tuple[str, Any, list[object]]] = []

    tokens = _tokenize(template, source)
    if len(tokens) > _MAX_TEMPLATE_NODES:
        raise LayoutError(f"{source}: layout exceeds {_MAX_TEMPLATE_NODES} template nodes")
    for kind, value in tokens:
        if kind == "text":
            current.append(Text(value))
            continue
        if kind == "expression":
            current.append(Expression(value))
            continue
        if value.startswith("if "):
            if len(stack) >= _MAX_NESTING:
                raise LayoutError(f"{source}: layout nesting exceeds {_MAX_NESTING} blocks")
            branches: list[tuple[str | None, list[object]]] = [(value[3:].strip(), [])]
            current.append(branches)
            stack.append(("if", branches, current))
            current = branches[-1][1]
            continue
        if value.startswith("elif "):
            if not stack or stack[-1][0] != "if":
                raise LayoutError(f"{source}: elif without matching if")
            branches = stack[-1][1]
            if branches[-1][0] is None:
                raise LayoutError(f"{source}: elif after else")
            branches.append((value[5:].strip(), []))
            current = branches[-1][1]
            continue
        if value == "else":
            if not stack or stack[-1][0] != "if":
                raise LayoutError(f"{source}: else without matching if")
            branches = stack[-1][1]
            if branches[-1][0] is None:
                raise LayoutError(f"{source}: duplicate else")
            branches.append((None, []))
            current = branches[-1][1]
            continue
        loop = re.fullmatch(r"for ([A-Za-z_]\w*) in ([A-Za-z_]\w*)", value)
        if loop:
            if len(stack) >= _MAX_NESTING:
                raise LayoutError(f"{source}: layout nesting exceeds {_MAX_NESTING} blocks")
            body: list[object] = []
            node = [loop.group(1), loop.group(2), body]
            current.append(node)
            stack.append(("for", node, current))
            current = body
            continue
        if value in {"endif", "endfor"}:
            if not stack:
                raise LayoutError(f"{source}: end without an open block")
            block_kind, node, parent = stack.pop()
            expected = "endif" if block_kind == "if" else "endfor"
            if value != expected:
                raise LayoutError(f"{source}: expected {expected}, found {value}")
            index = parent.index(node)
            if block_kind == "if":
                parent[index] = If(tuple((condition, tuple(body)) for condition, body in node))
            else:
                variable, values, body = node
                parent[index] = For(variable, values, tuple(body))
            current = parent
            continue
        raise LayoutError(f"{source}: unsupported layout directive: {value!r}")

    if stack:
        raise LayoutError(f"{source}: unterminated {stack[-1][0]} block")
    return tuple(root)


_BINARY_OPERATORS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_COMPARISON_OPERATORS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


def _expression(expression: str, values: Mapping[str, object], source: Path) -> object:
    if len(expression) > _MAX_EXPRESSION_CHARACTERS:
        raise LayoutError(
            f"{source}: layout expression exceeds {_MAX_EXPRESSION_CHARACTERS} characters"
        )
    try:
        tree = ast.parse(expression, mode="eval")
    except (RecursionError, SyntaxError) as error:
        raise LayoutError(f"{source}: invalid layout expression: {expression!r}") from error
    if sum(1 for _node in ast.walk(tree)) > _MAX_EXPRESSION_NODES:
        raise LayoutError(f"{source}: layout expression exceeds {_MAX_EXPRESSION_NODES} AST nodes")

    def visit(node: ast.AST) -> object:
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, str | int | bool):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise LayoutError(f"{source}: unknown layout value {node.id!r}")
            return values[node.id]
        if isinstance(node, ast.Attribute) and not node.attr.startswith("_"):
            parent = visit(node.value)
            if isinstance(parent, Mapping) and node.attr in parent:
                return parent[node.attr]
        if isinstance(node, ast.BinOp):
            operation = _BINARY_OPERATORS.get(type(node.op))
            left = visit(node.left)
            right = visit(node.right)
            if operation is not None and type(left) is int and type(right) is int:
                return operation(left, right)
        if isinstance(node, ast.UnaryOp):
            operand = visit(node.operand)
            if isinstance(node.op, ast.Not) and type(operand) is bool:
                return not operand
            if isinstance(node.op, ast.USub) and type(operand) is int:
                return -operand
            if isinstance(node.op, ast.UAdd) and type(operand) is int:
                return operand
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                for item in node.values:
                    result = visit(item)
                    if type(result) is not bool:
                        raise LayoutError(f"{source}: boolean operators require boolean values")
                    if not result:
                        return False
                return True
            if isinstance(node.op, ast.Or):
                for item in node.values:
                    result = visit(item)
                    if type(result) is not bool:
                        raise LayoutError(f"{source}: boolean operators require boolean values")
                    if result:
                        return True
                return False
        if isinstance(node, ast.Compare):
            left = visit(node.left)
            for operation_node, comparator in zip(node.ops, node.comparators, strict=True):
                operation = _COMPARISON_OPERATORS.get(type(operation_node))
                right = visit(comparator)
                if operation is None:
                    raise LayoutError(f"{source}: unsupported layout comparison: {expression!r}")
                if not operation(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.IfExp):
            condition = visit(node.test)
            if type(condition) is not bool:
                raise LayoutError(f"{source}: conditional expression requires a boolean")
            return visit(node.body if condition else node.orelse)
        raise LayoutError(f"{source}: unsupported layout expression: {expression!r}")

    try:
        return visit(tree)
    except (ArithmeticError, RecursionError, TypeError) as error:
        raise LayoutError(
            f"{source}: invalid layout expression: {expression!r}: {error}"
        ) from error


def _condition(expression: str, values: Mapping[str, object], source: Path) -> bool:
    result = _expression(expression, values, source)
    if type(result) is not bool:
        raise LayoutError(f"{source}: layout condition is not boolean: {expression!r}")
    return result


def render(
    nodes: Sequence[object],
    values: Mapping[str, object],
    source: Path,
    budget: _RenderBudget | None = None,
) -> str:
    if budget is None:
        budget = _RenderBudget()
    output: list[str] = []
    for node in nodes:
        budget.consume(source)
        if isinstance(node, Text):
            budget.consume(source, characters=len(node.value))
            output.append(node.value)
        elif isinstance(node, Expression):
            result = _expression(node.value, values, source)
            if isinstance(result, bool) or not isinstance(result, str | int):
                raise LayoutError(
                    f"{source}: interpolation is not a string or integer: {node.value!r}"
                )
            rendered = str(result)
            budget.consume(source, characters=len(rendered))
            output.append(rendered)
        elif isinstance(node, If):
            for condition, body in node.branches:
                if condition is None or _condition(condition, values, source):
                    output.append(render(body, values, source, budget))
                    break
        elif isinstance(node, For):
            loop_values = _expression(node.values, values, source)
            if not isinstance(loop_values, Sequence) or isinstance(loop_values, str | bytes):
                raise LayoutError(f"{source}: loop value {node.values!r} is not a bounded sequence")
            if len(loop_values) > 1024:
                raise LayoutError(f"{source}: loop value {node.values!r} exceeds 1024 items")
            for item in loop_values:
                budget.consume(source)
                if not isinstance(item, str | int | bool):
                    raise LayoutError(f"{source}: loop items must be scalar values")
                child_values = dict(values)
                child_values[node.variable] = item
                output.append(render(node.body, child_values, source, budget))
        else:  # pragma: no cover - parser constructs every node
            raise TypeError(f"unknown layout node {node!r}")
    return "".join(output)
