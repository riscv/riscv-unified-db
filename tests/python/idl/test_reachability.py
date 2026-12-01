# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import pytest

from .passes_helpers import run_synthetic_case

FIELDS = ("id", "root", "text", "setup", "return_type", "target", "passes", "expected")


def _check(row):
    case = dict(zip(FIELDS, row, strict=True))
    assert run_synthetic_case(case)["passes"] == case["expected"]


# (id, root, text, setup, return type, target function, passes, expected)
REACHABLE_FUNCTIONS_CASES = [
    (
        "reachable_direct_call",
        "isa",
        "%version: 1.0\n\nfunction b { description { b } body { } }\nfunction a { description { a } body { b(); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "a",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["b"]}},
    ),
    (
        "reachable_transitive_closure",
        "isa",
        "%version: 1.0\n\nfunction d { description { d } body { } }\nfunction c { description { c } body { d(); } }\nfunction b { description { b } body { c(); } }\nfunction a { description { a } body { b(); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "a",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["b", "c", "d"]}},
    ),
    (
        "reachable_diamond_unique",
        "isa",
        "%version: 1.0\n\nfunction d { description { d } body { } }\nfunction b { description { b } body { d(); } }\nfunction c { description { c } body { d(); } }\nfunction a { description { a } body { b(); c(); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "a",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["b", "c", "d"]}},
    ),
    (
        "reachable_excludes_uncalled_function",
        "isa",
        "%version: 1.0\n\nfunction b { description { b } body { } }\nfunction c { description { c } body { } }\nfunction a { description { a } body { b(); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "a",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["b"]}},
    ),
    (
        "reachable_empty_body",
        "isa",
        "%version: 1.0\nfunction empty_fn { description { empty } body { } }",
        {"possible_xlens": [32, 64]},
        None,
        "empty_fn",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": []}},
    ),
    (
        "reachable_known_argument_path",
        "isa",
        "%version: 1.0\n\nenum Branch { Left 0 Right 1 }\nfunction go_left { description { left } body { } }\nfunction go_right { description { right } body { } }\nfunction dispatcher {\n  arguments Branch branch\n  description { dispatch }\n  body {\n    if (branch == Branch::Left) { go_left(); } else { go_right(); }\n  }\n}\nfunction entry {\n  description { entry }\n  body { dispatcher(Branch::Left); }\n}\n",
        {"possible_xlens": [32, 64]},
        None,
        "entry",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["dispatcher", "go_left"]}},
    ),
    (
        "reachable_unknown_path_includes_both",
        "isa",
        "%version: 1.0\n\nBits<64> unknown_val;\nfunction go_left { description { left } body { } }\nfunction go_right { description { right } body { } }\nfunction dispatcher {\n  description { dispatch }\n  body {\n    if (unknown_val == 1) { go_left(); } else { go_right(); }\n  }\n}\n",
        {"possible_xlens": [32, 64]},
        None,
        "dispatcher",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["go_left", "go_right"]}},
    ),
    (
        "reachable_builtin_included",
        "isa",
        "%version: 1.0\n\nbuiltin function my_builtin { description { builtin } }\nfunction caller { description { caller } body { my_builtin(); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "caller",
        ["reachable_functions"],
        {"reachable_functions": {"ok": True, "value": ["my_builtin"]}},
    ),
]


@pytest.mark.parametrize(
    "row", REACHABLE_FUNCTIONS_CASES, ids=[row[0] for row in REACHABLE_FUNCTIONS_CASES]
)
def test_reachable_functions(row):
    _check(row)


# (id, root, text, setup, return type, target function, passes, expected)
REACHABLE_EXCEPTIONS_CASES = [
    (
        "exceptions_transitive_known_argument",
        "isa",
        "%version: 1.0\n\nenum Choice { A 0 B 1 }\nenum ExceptionCode { ACode 0 BCode 1 CCode 4 }\nbuiltin function raise {\n  arguments ExceptionCode code\n  description { raise }\n}\nbuiltin function raise_precise {\n  arguments ExceptionCode code\n  description { raise precise }\n}\n\nfunction nested_choose {\n  arguments Choice choice\n  description { nested }\n  body {\n    if (choice == Choice::A) {\n      raise(ExceptionCode::ACode);\n    } else {\n      raise(ExceptionCode::BCode);\n    }\n  }\n}\nfunction choose {\n  arguments Choice choice\n  description { choose }\n  body { nested_choose(choice); }\n}\nfunction test { description { test } body { choose(Choice::B); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "test",
        ["reachable_exceptions"],
        {"reachable_exceptions": {"ok": True, "value": {"codes": [1], "mask": 2}}},
    ),
    (
        "exceptions_known_path_under_unknown_path",
        "isa",
        "%version: 1.0\n\nenum Choice { A 0 B 1 }\nenum ExceptionCode { ACode 0 BCode 1 CCode 4 }\nbuiltin function raise {\n  arguments ExceptionCode code\n  description { raise }\n}\nbuiltin function raise_precise {\n  arguments ExceptionCode code\n  description { raise precise }\n}\n\nBits<64> unknown;\nfunction choose {\n  arguments Choice choice\n  description { choose }\n  body {\n    if (unknown == 1) {\n      if (choice == Choice::A) {\n        raise(ExceptionCode::ACode);\n      } else {\n        raise(ExceptionCode::BCode);\n      }\n    }\n  }\n}\nfunction test { description { test } body { choose(Choice::B); } }\n",
        {"possible_xlens": [32, 64]},
        None,
        "test",
        ["reachable_exceptions"],
        {"reachable_exceptions": {"ok": True, "value": {"codes": [1], "mask": 2}}},
    ),
    (
        "exceptions_unknown_branch_union",
        "isa",
        "%version: 1.0\n\nenum Choice { A 0 B 1 }\nenum ExceptionCode { ACode 0 BCode 1 CCode 4 }\nbuiltin function raise {\n  arguments ExceptionCode code\n  description { raise }\n}\nbuiltin function raise_precise {\n  arguments ExceptionCode code\n  description { raise precise }\n}\n\nBits<64> unknown;\nfunction test {\n  description { test }\n  body {\n    if (unknown == 0) {\n      raise(ExceptionCode::ACode);\n    } else {\n      raise_precise(ExceptionCode::CCode);\n    }\n  }\n}\n",
        {"possible_xlens": [32, 64]},
        None,
        "test",
        ["reachable_exceptions"],
        {"reachable_exceptions": {"ok": True, "value": {"codes": [0, 4], "mask": 17}}},
    ),
    (
        "exceptions_empty_body",
        "isa",
        "%version: 1.0\n\nenum Choice { A 0 B 1 }\nenum ExceptionCode { ACode 0 BCode 1 CCode 4 }\nbuiltin function raise {\n  arguments ExceptionCode code\n  description { raise }\n}\nbuiltin function raise_precise {\n  arguments ExceptionCode code\n  description { raise precise }\n}\nfunction test { description { test } body { } }",
        {"possible_xlens": [32, 64]},
        None,
        "test",
        ["reachable_exceptions"],
        {"reachable_exceptions": {"ok": True, "value": {"codes": [], "mask": 0}}},
    ),
]


@pytest.mark.parametrize(
    "row", REACHABLE_EXCEPTIONS_CASES, ids=[row[0] for row in REACHABLE_EXCEPTIONS_CASES]
)
def test_reachable_exceptions(row):
    _check(row)


def test_reachable_functions_share_a_cache_across_targets():
    text = (
        "%version: 1.0\n"
        "function leaf { description { leaf } body { } }\n"
        "function middle { description { middle } body { leaf(); } }\n"
        "function caller1 { description { caller1 } body { middle(); } }\n"
        "function caller2 { description { caller2 } body { middle(); } }\n"
    )
    case = {
        "id": "shared",
        "root": "isa",
        "text": text,
        "setup": {"possible_xlens": [32, 64]},
        "passes": ["reachable_functions_shared"],
        "shared_targets": ["caller1", "caller2"],
    }
    expected = {"caller1": ["leaf", "middle"], "caller2": ["leaf", "middle"]}
    assert run_synthetic_case(case)["passes"] == {
        "reachable_functions_shared": {"ok": True, "value": expected}
    }
