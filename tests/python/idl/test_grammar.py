# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Grammar tests for the IDL parser."""

from __future__ import annotations

import pytest

from udb.idl import IdlSyntaxError, parser

# (text, width, value, signed)
LITERALS = [
    ("0", "1", 0, False),
    ("0s", "1", 0, True),
    ("1", "1", 1, False),
    ("63", "6", 63, False),
    ("63s", "7", 63, True),
    ("0x1F", "5", 31, False),
    ("0xDEAD", "16", 57005, False),
    ("0x1Fs", "6", 31, True),
    ("0xDE_AD_BE_EF", "32", 3735928559, False),
    ("017", "4", 15, False),
    ("017s", "5", 15, True),
    ("07_7", "6", 63, False),
    ("0b1010", "4", 10, False),
    ("0b1010s", "5", 10, True),
    ("0b1_0_1_0", "4", 10, False),
    ("'5", "MXLEN", 5, False),
    ("'0", "MXLEN", 0, False),
    ("'d5", "MXLEN", 5, False),
    ("'d1_0", "MXLEN", 10, False),
    ("'hFF", "MXLEN", 255, False),
    ("'hf_f", "MXLEN", 255, False),
    ("'o17", "MXLEN", 15, False),
    ("'o7_7", "MXLEN", 63, False),
    ("'b101", "MXLEN", 5, False),
    ("'b1_11_11_1", "MXLEN", 63, False),
    ("'b10x1", "MXLEN", "4'b10x1", False),
    ("'b1X0", "MXLEN", "3'b1x0", False),
    ("8'd5", "8", 5, False),
    ("8'hFF", "8", 255, False),
    ("8'o17", "8", 15, False),
    ("8'b101", "8", 5, False),
    ("MXLEN'd1", "MXLEN", 1, False),
    ("MXLEN'hF", "MXLEN", 15, False),
    ("32'sd5", "32", 5, True),
    ("32'shFF", "32", 255, True),
    ("8'so17", "8", 15, True),
    ("8'sb101", "8", 5, True),
    ("'sd5", "MXLEN", 5, True),
    ("MXLEN'sd5", "MXLEN", 5, True),
]

# (root, text, to_idl, reparses to the same tree). Parentheses show the parsed precedence.
ACCEPTED = [
    ("expression", "1 & 2", "(1 & 2)", False),
    ("expression", "1 && 2", "(1 && 2)", False),
    ("expression", "1 | 2", "(1 | 2)", False),
    ("expression", "1 || 2", "(1 || 2)", False),
    ("expression", "1 ^ 2", "(1 ^ 2)", False),
    ("expression", "1 < 2", "(1 < 2)", False),
    ("expression", "1 <= 2", "(1 <= 2)", False),
    ("expression", "1 > 2", "(1 > 2)", False),
    ("expression", "1 >= 2", "(1 >= 2)", False),
    ("expression", "1 << 2", "(1 << 2)", False),
    ("expression", "1 `<< 2", "(1 `<< 2)", False),
    ("expression", "1 >> 2", "(1 >> 2)", False),
    ("expression", "1 >>> 2", "(1 >>> 2)", False),
    ("expression", "1 != 2", "(1 != 2)", False),
    ("expression", "1 == 2", "(1 == 2)", False),
    ("expression", "1 - 2 + 3", "((1 - 2) + 3)", False),
    ("expression", "1 + 2 - 3", "((1 + 2) - 3)", False),
    ("expression", "1 * 2 / 3 % 4", "(((1 * 2) / 3) % 4)", False),
    ("expression", "1 `+ 2", "(1 `+ 2)", False),
    ("expression", "1 `- 2", "(1 `- 2)", False),
    ("expression", "1 `* 2", "(1 `* 2)", False),
    ("expression", "1 + 2 & 3", "((1 + 2) & 3)", False),
    ("expression", "1 + 2 * 3", "(1 + (2 * 3))", False),
    ("expression", "(1 + 2) * 3", "(((1 + 2)) * 3)", False),
    ("expression", "1 < 2 < 3", "((1 < 2) < 3)", False),
    ("expression", "1 && 2 && 3", "((1 && 2) && 3)", False),
    ("expression", "1 || 2 || 3", "((1 || 2) || 3)", False),
    ("expression", "!!1", "!!1", True),
    ("expression", "--1", "--1", True),
    ("expression", "~1", "~1", True),
    ("expression", "-~!1", "-~!1", True),
    ("expression", "1 ? 2 : 3", "1 ? 2 : 3", True),
    ("expression", "1 ? 2 : 3 ? 4 : 5", "1 ? 2 : 3 ? 4 : 5", True),
    ("expression", "1 ? (2 ? 3 : 4) : 5", "1 ? (2 ? 3 : 4) : 5", True),
    ("function_body", "Bits<N < 4> x = 1;", "Bits<(N < 4)> x = 1;", False),
    ("function_body", "Bits<N <= 4> x = 1;", "Bits<(N <= 4)> x = 1;", False),
    ("function_body", "Bits<N << 1> x = 1;", "Bits<(N << 1)> x = 1;", False),
    ("function_body", "Bits<(1 > 2)> x = 1;", "Bits<((1 > 2))> x = 1;", False),
    ("function_body", "Bits<(N > 4 ? 8 : 4)> x = 1;", "Bits<((N > 4) ? 8 : 4)> x = 1;", False),
    ("function_body", "Bits<Bits<4>::VALUE> x = 1;", "Bits<Bits<4>::VALUE> x = 1;", True),
    ("function_body", "Bits<32> x = 1;", "Bits<32> x = 1;", True),
    ("function_body", "Bits<N> x = 1;", "Bits<N> x = 1;", True),
    ("expression", "$width(1)", "$width(1)", True),
    ("expression", "$signed(1)", "$signed(1)", True),
    ("expression", "$bits(1)", "$bits(1)", True),
    ("expression", "$enum_size(Foo)", "$enum_size(Foo)", True),
    ("expression", "$enum_element_size(Foo)", "$enum_element_size(Foo)", True),
    ("expression", "$enum_to_a(Foo)", "$enum_to_a(Foo)", True),
    ("expression", "$enum(Foo, 1)", "$enum(Foo, 1)", True),
    ("expression", "$array_size(a)", "$array_size(a)", True),
    ("expression", "$array_includes?(a, 1)", "$array_includes?(a, 1)", False),
    ("expression", "$width()", "$width()", True),
    ("expression", "$width(1, 2)", "$width(1, 2)", True),
    ("expression", "$signed(1, 2)", "$signed(1, 2)", True),
    ("expression", "$bits()", "$bits()", True),
    ("expression", "$enum_size(Foo, 1)", "$enum_size(Foo, 1)", True),
    ("expression", "$enum(Foo)", "$enum(Foo)", True),
    ("expression", "$array_size()", "$array_size()", True),
    ("expression", "$array_includes?(a)", "$array_includes?(a)", True),
    ("expression", "$nope(1)", "$nope(1)", True),
    ("expression", "$nope()", "$nope()", True),
    ("expression", "$pc", "$pc", True),
    ("expression", "$xlen", "$xlen", True),
    ("function_body", "$pc = 4;", "$pc = 4;", True),
    ("function_body", "$xlen = 4;", "$xlen = 4;", True),
    ("expression", "$width( )", "$width( )", True),
    ("expression", "1 #c\n+ 2", "(1 + 2)", False),
    ("function_body", "# leading comment\nx = 1;\n", "x = 1;", True),
    ("function_body", "x = 1; # trailing comment\n", "x = 1;", True),
    ("function_body", "# just a comment\n", "", True),
    ("function_body", "", "", True),
    ("function_body", "   \n  ", "", True),
    ("expression", "-1", "-1", True),
    ("expression", "!1", "!1", True),
    ("expression", "a--", "a--", True),
    ("expression", "a++", "a++", True),
    ("expression", "{1, 2}", "{1,2}", True),
    ("expression", "{1, 2, 3}", "{1,2,3}", True),
    ("expression", "{3{1}}", "{3{1}}", True),
    ("expression", "{3{ {1, 2} }}", "{3{{1,2}}}", True),
    ("expression", "$signed(-1)", "$signed(-1)", True),
    ("expression", "$bits(CSR[mstatus])", "$bits(CSR[mstatus])", True),
    ("expression", "[1, 2, 3]", "[1,2,3]", True),
    ("expression", "[1]", "[1]", True),
    ("expression", "a.field", "a.field", True),
    ("expression", "foo().field", "foo().field", True),
    ("expression", "a.b[0]", "a.b[0]", True),
    ("expression", "a[1]", "a[1]", True),
    ("expression", "a[3:1]", "a[3:1]", True),
    ("expression", "a[1][2]", "a[1][2]", True),
    ("expression", "CSR[mstatus]", "CSR[mstatus]", True),
    ("expression", "CSR[mstatus].MIE", "CSR[mstatus].MIE", True),
    ("expression", "CSR[vs.status]", "CSR[vs.status]", True),
    ("expression", "CSR[mstatus].sw_write(1)", "CSR[mstatus].sw_write(1)", True),
    ("expression", "CSR[mstatus].sw_read()", "CSR[mstatus].sw_read()", False),
    ("expression", "CSR[mstatus].foo(1)", "CSR[mstatus].foo(1)", False),
    ("expression", "foo()", "foo()", True),
    ("expression", "foo(1, 2)", "foo(1,2)", True),
    ("expression", "Foo::BAR", "Foo::BAR", True),
    ("expression", '"hello world"', '"hello world"', True),
    ("expression", '""', '""', True),
    ("function_body", "Bits<32> x;", "Bits<32> x;", True),
    ("function_body", "Bits<32> a, b, c;", "Bits<32> a, b, c;", True),
    ("function_body", "Bits<32> arr[4];", "Bits<32> arr[4];", True),
    ("function_body", "XReg x = 1;", "XReg x = 1;", True),
    ("function_body", "Boolean b = true;", "Boolean b = true;", True),
    ("function_body", 'String s = "hi";', 'String s = "hi";', True),
    ("function_body", "x = 1;", "x = 1;", True),
    ("function_body", "x = 1 if y;", "x = 1 if (y);", False),
    ("function_body", "x[3] = 1;", "x[3] = 1;", True),
    ("function_body", "x[3:1] = 1;", "x[3:1] = 1;", True),
    ("function_body", "x.field = 1;", "x.field = 1;", True),
    ("function_body", "CSR[mstatus].MIE = 1;", "CSR[mstatus].MIE = 1;", True),
    ("function_body", "(a, b) = foo(1);", "(a, b) = foo(1);", True),
    ("function_body", "(a, -) = foo(1);", "(a, -) = foo(1);", True),
    ("function_body", "(-, b) = foo(1);", "(-, b) = foo(1);", True),
    ("function_body", "Bits<32> x = 1 if y;", "Bits<32> x = 1 if (y);", False),
    ("function_body", "foo(1, 2);", "foo(1,2);", True),
    ("function_body", "foo(1, 2) if x;", "foo(1,2) if (x);", False),
    ("function_body", "return;", "return ;", True),
    ("function_body", "return 1;", "return 1;", True),
    ("function_body", "return 1, 2;", "return 1,2;", True),
    ("function_body", "return -;", "return -;", True),
    ("function_body", "return 1, -;", "return 1,-;", True),
    ("function_body", "return 1 if x;", "return 1 if (x);", False),
    ("function_body", "if (x) { return 1; }", "if (x) { return 1;} ", True),
    (
        "function_body",
        "if (x) { return 1; } else { return 2; }",
        "if (x) { return 1;}  else { return 2;} ",
        True,
    ),
    (
        "function_body",
        "if (x) { return 1; } else if (y) { return 2; } else { return 3; }",
        "if (x) { return 1;}  else if (y) { return 2; } else { return 3;} ",
        True,
    ),
    (
        "function_body",
        "if (x) { return 1; } else if (y) { return 2; } else if (z) { return 3; }",
        "if (x) { return 1;}  else if (y) { return 2; } else if (z) { return 3; }",
        True,
    ),
    (
        "function_body",
        "for (Bits<32> i = 0; i < 4; i++) { x = i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {x = i;}",
        False,
    ),
    (
        "function_body",
        "for (Bits<32> i = 4; i > 0; i--) { x = i; }",
        "for (Bits<32> i = 4; (i > 0); i--) {x = i;}",
        False,
    ),
    (
        "function_body",
        "for (Bits<32> i = 0; i < 4; i = i + 1) { x = i; }",
        "for (Bits<32> i = 0; (i < 4); i = (i + 1)) {x = i;}",
        False,
    ),
    (
        "function_body",
        "for (Bits<32> i = 0; i < 4; i++) { return i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {return i;}",
        False,
    ),
    (
        "function_body",
        "for (Bits<32> i = 0; i < 4; i++) { for (Bits<32> j = 0; j < 4; j++) { x = j; } }",
        "for (Bits<32> i = 0; (i < 4); i++) {for (Bits<32> j = 0; (j < 4); j++) {x = j;}}",
        False,
    ),
    (
        "function_body",
        "for (Bits<32> i = 0; i < 4; i++) { if (i == 0) { x = i; } }",
        "for (Bits<32> i = 0; (i < 4); i++) {if ((i == 0)) { x = i;} }",
        False,
    ),
    ("instruction_operation", "x = 1;", "x = 1;", True),
    (
        "instruction_operation",
        "if (x) { y = 1; } else { y = 2; }",
        "if (x) { y = 1;}  else { y = 2;} ",
        True,
    ),
    ("instruction_operation", "CSR[mstatus].MIE = 1;", "CSR[mstatus].MIE = 1;", True),
    (
        "instruction_operation",
        "for (Bits<32> i = 0; i < 4; i++) { x = i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {x = i;}",
        False,
    ),
    (
        "instruction_operation",
        "for (Bits<32> i = 0; i < 4; i++) { return i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {return i;}",
        False,
    ),
    ("instruction_operation", "", "", True),
    ("constraint_body", "a -> b;", "a -> b;", True),
    ("constraint_body", "(a -> b);", "a -> b;", True),
    ("constraint_body", "-> b;", "true -> b;", True),
    ("constraint_body", "a -> b; c -> d;", "a -> b;\nc -> d;", True),
    (
        "constraint_body",
        "for (Bits<32> i = 0; i < 4; i++) { a -> b; }",
        "for (Bits<32> i = 0; (i < 4); i++) {a -> b;}",
        False,
    ),
    (
        "for_loop",
        "for (Bits<32> i = 0; i < 4; i++) { x = i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {x = i;}",
        False,
    ),
    (
        "for_loop",
        "for (Bits<32> i = 0; i < 4; i++) { return i; }",
        "for (Bits<32> i = 0; (i < 4); i++) {return i;}",
        False,
    ),
    (
        "for_loop",
        "for (Bits<32> i = 0; i < 4; i++) { if (i == 0) { x = i; } }",
        "for (Bits<32> i = 0; (i < 4); i++) {if ((i == 0)) { x = i;} }",
        False,
    ),
]

# (text, top-level definition kinds)
ISA = [
    ("%version: 5.0\nenum Foo { A 0 B 1 C }\nfetch { return; }\n", ("enum_decl", "fetch_decl")),
    (
        "%version: 5.0\ngenerated enum Foo;\nfetch { return; }\n",
        ("builtin_enum_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nbitfield (32) Foo { A 31-16 B 15-0 }\nfetch { return; }\n",
        ("bitfield_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nbitfield (8) Foo { A 7 B 6-0 }\nfetch { return; }\n",
        ("bitfield_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nstruct Foo { Bits<32> a; XReg b; }\nfetch { return; }\n",
        ("struct_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nconst Bits<32> X = 1;\nfetch { return; }\n",
        ("global_var_decl_with_init", "fetch_decl"),
    ),
    (
        "%version: 5.0\nBits<32> X = 1;\nfetch { return; }\n",
        ("global_var_decl_with_init", "fetch_decl"),
    ),
    ("%version: 5.0\nBits<32> x;\nfetch { return; }\n", ("global_var_decl", "fetch_decl")),
    ("%version: 5.0\nBits<32> a, b;\nfetch { return; }\n", ("global_var_decl", "fetch_decl")),
    ('%version: 5.0\ninclude "foo.idl"\nfetch { return; }\n', ("include", "fetch_decl")),
    (
        "%version: 5.0\nfunction foo {\n  returns Bits<32>\n  arguments Bits<32> a\n  description { does a thing }\n  body { return a; }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nfunction foo {\n  returns Bits<32>, Bits<16>\n  description { d }\n  body { return 1, 2; }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nfunction foo {\n  arguments Bits<32> a, Bits<16> b\n  description { d }\n  body { x = a; }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nexternal function foo {\n  returns Bits<32>\n  arguments Bits<32> a\n  description { does a thing }\n  body { return a; }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\nbuiltin function foo {\n  returns Bits<32>\n  description { does a thing }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    (
        "%version: 5.0\ngenerated function foo {\n  returns Bits<32>\n  description { does a thing }\n}\nfetch { return; }\n",
        ("function_decl", "fetch_decl"),
    ),
    ("%version: 5.0\nfetch { return; }\n", ("fetch_decl",)),
    (
        '%version: 5.0\ninclude "foo.idl"\n\nconst Bits<32> LIMIT = 16;\n\nenum Color { RED 0 GREEN 1 BLUE 2 }\n\nbitfield (32) Flags { EN 0 MODE 2-1 }\n\nstruct Point { Bits<32> x; Bits<32> y; }\n\nfunction add {\n  returns Bits<32>\n  arguments Bits<32> a, Bits<32> b\n  description { adds two numbers }\n  body { return a + b; }\n}\n\nfetch { return; }\n',
        (
            "include",
            "global_var_decl_with_init",
            "enum_decl",
            "bitfield_decl",
            "struct_decl",
            "function_decl",
            "fetch_decl",
        ),
    ),
]

# (root, text, error line, error column)
REJECTED = [
    ("expression", "'", 1, 2),
    ("expression", "0x", 1, 3),
    ("expression", "'x5", 1, 2),
    ("expression", "08", 1, 2),
    ("expression", "0b2", 1, 3),
    ("expression", "0289", 1, 3),
    ("expression", "1_000", 1, 2),
    ("expression", "'d_5", 1, 3),
    ("expression", "_5", 1, 1),
    ("expression", "", 1, 1),
    ("expression", "'d", 1, 3),
    ("expression", "'h", 1, 3),
    ("expression", "'b", 1, 3),
    ("expression", "++a", 1, 1),
    ("expression", "1 & ", 1, 5),
    ("expression", "1 ? 2", 1, 6),
    ("function_body", "Bits<N > 4> x = 1;", 1, 10),
    ("function_body", "Bits<N > 4 ? 8 : 4> x = 1;", 1, 10),
    ("function_body", "Bits<N >= 4> x = 1;", 1, 9),
    ("expression", "1 + 2   ", 1, 9),
    ("expression", "   1 + 2", 1, 1),
    ("expression", "1\t+ 2", 1, 2),
    ("expression", "1\r\n+ 2", 1, 2),
    ("expression", "[]", 1, 2),
    ("expression", "{}", 1, 2),
    ("expression", "(1 + 2).field", 1, 8),
    ("expression", "a[0].b", 1, 5),
    ("expression", "CSR[mstatus].MY_FIELD", 1, 22),
    ("expression", '"a\\"b"', 1, 5),
    ("expression", '"unterminated', 1, 14),
    ("function_body", "x = 1", 1, 6),
    ("function_body", "if (x) { return 1;", 1, 19),
    ("function_body", "x = ;", 1, 5),
    ("function_body", "= 1;", 1, 1),
    ("function_body", "if x { return 1; }", 1, 4),
    ("function_body", "for (Bits<32> i = 0; i < 4; i++) { x = i; ", 1, 43),
    ("function_body", "Bits<32> = 1;", 1, 10),
    ("function_body", "x = 1 2;", 1, 7),
    ("function_body", "return 1 2;", 1, 10),
    ("function_body", "x == 1;", 1, 4),
    ("function_body", "123abc = 1;", 1, 4),
    ("function_body", "if;", 1, 3),
    ("instruction_operation", "return 1;", 1, 8),
    ("instruction_operation", "x = 1", 1, 6),
    ("isa", "%version 5.0\nfetch { return; }\n", 1, 1),
    ("isa", "fetch { return; }\n", 1, 1),
    ("isa", "%version: 5.0\nenum Foo { A 0\nfetch { return; }\n", 3, 1),
    ("isa", "%version: 5.0\nstruct Foo { Bits<32> a }\nfetch { return; }\n", 2, 25),
    ("isa", "%version: 5.0\nfunction foo { body { return; } }\nfetch { return; }\n", 2, 16),
    ("isa", "%version: 5.0\nfetch { return;\n", 3, 1),
    ("constraint_body", "a -> ;", 1, 6),
    ("constraint_body", "a + b;", 1, 6),
    ("expression", "a -> b", 1, 4),
    ("expression", "(a -> b)", 1, 5),
    ("for_loop", "for (Bits<32> i = 0; i < 4; i++) { x = i; ", 1, 43),
]


def _strip_source(node):
    if isinstance(node, dict):
        return {key: _strip_source(value) for key, value in node.items() if key != "source"}
    if isinstance(node, list):
        return [_strip_source(value) for value in node]
    return node


@pytest.mark.parametrize(("text", "width", "value", "signed"), LITERALS)
def test_literal(text, width, value, signed):
    tree = parser.parse(text, root="expression").to_h()
    assert tree["kind"] == "bits_literal"
    assert (tree["width"], tree["value"], tree["signed"]) == (width, value, signed)


@pytest.mark.parametrize(("root", "text", "expected", "round_trip"), ACCEPTED)
def test_accepted_text_prints_and_reparses(root, text, expected, round_trip):
    node = parser.parse(text, root=root)
    assert node.to_idl() == expected
    if not round_trip:
        return
    reparsed = parser.parse(expected, root=root)
    assert _strip_source(reparsed.to_h()) == _strip_source(node.to_h())


@pytest.mark.parametrize(("text", "kinds"), ISA)
def test_isa_definitions(text, kinds):
    tree = parser.parse(text, root="isa").to_h()
    assert tuple(child["kind"] for child in tree["children"]) == kinds


@pytest.mark.parametrize(("root", "text", "line", "column"), REJECTED)
def test_rejected_text_reports_error_position(root, text, line, column):
    with pytest.raises(IdlSyntaxError) as error:
        parser.parse(text, root=root)
    assert (error.value.line, error.value.column) == (line, column)
