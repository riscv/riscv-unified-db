# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""IDL expression type checking and evaluation."""

from __future__ import annotations

import warnings
from typing import Any

import pytest

from riscv_udb.idl import parser
from riscv_udb.idl.ast import UnknownLiteral
from riscv_udb.idl.errors import IdlTypeError, IdlValueUnknown
from riscv_udb.idl.symbols import EnumDef, IdlEnvironment, SymbolTable, Var
from riscv_udb.idl.types import BitfieldType, StructType, Type, TypeKind

# Error messages embed "In file <label>". The expectations use this label.
EXPRESSION_LABEL = "[EXPRESSION]"
UNKNOWN = "<unknown>"
ENUMS = {
    "PrivilegeMode": EnumDef(
        name="PrivilegeMode", element_names=("M", "S", "U"), element_values=(3, 1, 0)
    ),
}

# (text, parameters, enums, type, value, warning text). An integer value is the numeric result.
# A string value is an unknown-bit literal. UNKNOWN means the value is not known.
EVALUATIONS = [
    ("0", {}, (), "const known Bits<1>", 0, ""),
    ("0xf", {}, (), "const known Bits<4>", 15, ""),
    ("0xF", {}, (), "const known Bits<4>", 15, ""),
    ("077", {}, (), "const known Bits<6>", 63, ""),
    ("0b1010", {}, (), "const known Bits<4>", 10, ""),
    ("0xfs", {}, (), "signed const known Bits<5>", 15, ""),
    ("$width(0)", {}, (), "Bits<1>", 1, ""),
    ("$width(1)", {}, (), "Bits<1>", 1, ""),
    ("$width(2'd1)", {}, (), "Bits<2>", 2, ""),
    ("4'd1 + 4'd3", {}, (), "const known Bits<4>", 4, ""),
    (
        "4'd1 + -2'd1",
        {},
        (),
        "const known Bits<4>",
        4,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  -2'd1 is truncated due to insufficient bit width (from -1 to 3).\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("2'd1 + 4'd3", {}, (), "const known Bits<4>", 4, ""),
    ("4'sd1 + 4'sd3", {}, (), "const signed known Bits<4>", 4, ""),
    ("4'sd1 + -2'sd1", {}, (), "const signed known Bits<4>", 0, ""),
    ("2'sd1 + 4'sd3", {}, (), "const signed known Bits<4>", 4, ""),
    ("$width(1 + 1)", {}, (), "Bits<1>", 1, ""),
    ("$width(1 + 1 + 1)", {}, (), "Bits<1>", 1, ""),
    (
        "1 + 1 + 1",
        {},
        (),
        "const known Bits<1>",
        1,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '1 + 1' is truncated from 2 to 0 because the result is only 1 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    (
        "1 + 1 + 2'd1",
        {},
        (),
        "const known Bits<2>",
        1,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '1 + 1' is truncated from 2 to 0 because the result is only 1 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("2'd1 + 1 + 1", {}, (), "const known Bits<2>", 3, ""),
    ("8'd4 - 8'd3 - 8'd1", {}, (), "const known Bits<8>", 0, ""),
    ("8'd4 - (8'd3 - 8'd1)", {}, (), "const known Bits<8>", 2, ""),
    ("8'5 - 8'd3 + 8'd2", {}, (), "const known Bits<8>", 4, ""),
    ("8'5 + 8'd3 - 8'd8", {}, (), "const known Bits<8>", 0, ""),
    ("8'5 - (8'd3 + 8'd2)", {}, (), "const known Bits<8>", 0, ""),
    ("8'd5 + 8'd3 * 8'd2", {}, (), "const known Bits<8>", 11, ""),
    ("(8'd5 + 8'd3) * 8'd2", {}, (), "const known Bits<8>", 16, ""),
    (
        "8'd5 - 8'd3 * 8'd2",
        {},
        (),
        "const known Bits<8>",
        255,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '8'd5 - 8'd3 * 8'd2' is truncated from -1 to 255 because the result is only 8 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("(8'd5 - 8'd3) * 8'd2", {}, (), "const known Bits<8>", 4, ""),
    ("true ? 1'd0 : 1'd1", {}, (), "known Bits<1>", 0, ""),
    ("false ? 1'd0 : 1'd1", {}, (), "known Bits<1>", 1, ""),
    ("true ? (false ? 1'd0 : 1'd1) : 2'd2", {}, (), "known Bits<2>", 1, ""),
    ("true ? false ? 1'd0 : 1'd1 : 2'd2", {}, (), "known Bits<2>", 1, ""),
    ("4'd1 `+ 4'd3", {}, (), "const known Bits<5>", 4, ""),
    (
        "4'd1 `+ -2'd1",
        {},
        (),
        "const known Bits<5>",
        4,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  -2'd1 is truncated due to insufficient bit width (from -1 to 3).\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("2'd1 `+ 4'd3", {}, (), "const known Bits<5>", 4, ""),
    ("4'sd1 `+ 4'sd3", {}, (), "const known Bits<5>", 4, ""),
    ("4'sd1 `+ -2'sd1", {}, (), "const known Bits<5>", 0, ""),
    ("2'sd1 `+ 4'sd3", {}, (), "const known Bits<5>", 4, ""),
    ("$width(1 `+ 1)", {}, (), "Bits<2>", 2, ""),
    ("$width(1 `+ 1 `+ 1)", {}, (), "Bits<2>", 3, ""),
    ("1 `+ 1 `+ 1", {}, (), "const known Bits<3>", 3, ""),
    ("1 `+ 1 `+ 2'd1", {}, (), "const known Bits<3>", 3, ""),
    ("2'd1 `+ 1 `+ 1", {}, (), "const known Bits<4>", 3, ""),
    ("8'd1 << 8'd1", {}, (), "const known Bits<8>", 2, ""),
    (
        "1 << 1",
        {},
        (),
        "const known Bits<1>",
        0,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '1 << 1' is truncated from 2 to 0 because the result is only 1 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("1 `<< 1", {}, (), "const known Bits<2>", 2, ""),
    ("8'd2 >> 8'd1", {}, (), "const known Bits<8>", 1, ""),
    ("8'd255 >> 8'd1", {}, (), "const known Bits<8>", 127, ""),
    ("8'd255 >>> 8'd0", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd1", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd2", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd3", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd4", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd5", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd6", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd7", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd8", {}, (), "const known Bits<8>", 255, ""),
    ("8'd255 >>> 8'd9", {}, (), "const known Bits<8>", 255, ""),
    ("8'd127 >>> 8'd0", {}, (), "const known Bits<8>", 127, ""),
    ("8'd127 >>> 8'd1", {}, (), "const known Bits<8>", 63, ""),
    ("8'd127 >>> 8'd2", {}, (), "const known Bits<8>", 31, ""),
    ("8'd127 >>> 8'd3", {}, (), "const known Bits<8>", 15, ""),
    ("8'd127 >>> 8'd4", {}, (), "const known Bits<8>", 7, ""),
    ("8'd127 >>> 8'd5", {}, (), "const known Bits<8>", 3, ""),
    ("8'd127 >>> 8'd6", {}, (), "const known Bits<8>", 1, ""),
    ("8'd127 >>> 8'd7", {}, (), "const known Bits<8>", 0, ""),
    ("8'd127 >>> 8'd8", {}, (), "const known Bits<8>", 0, ""),
    ("8'd127 >>> 8'd9", {}, (), "const known Bits<8>", 0, ""),
    ("9'd511 >>> 8'd0", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd1", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd2", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd3", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd4", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd5", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd6", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd7", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd8", {}, (), "const known Bits<9>", 511, ""),
    ("9'd511 >>> 8'd9", {}, (), "const known Bits<9>", 511, ""),
    ("9'd255 >>> 8'd0", {}, (), "const known Bits<9>", 255, ""),
    ("9'd255 >>> 8'd1", {}, (), "const known Bits<9>", 127, ""),
    ("9'd255 >>> 8'd2", {}, (), "const known Bits<9>", 63, ""),
    ("9'd255 >>> 8'd3", {}, (), "const known Bits<9>", 31, ""),
    ("9'd255 >>> 8'd4", {}, (), "const known Bits<9>", 15, ""),
    ("9'd255 >>> 8'd5", {}, (), "const known Bits<9>", 7, ""),
    ("9'd255 >>> 8'd6", {}, (), "const known Bits<9>", 3, ""),
    ("9'd255 >>> 8'd7", {}, (), "const known Bits<9>", 1, ""),
    ("9'd255 >>> 8'd8", {}, (), "const known Bits<9>", 0, ""),
    ("9'd255 >>> 8'd9", {}, (), "const known Bits<9>", 0, ""),
    ("8'd2 * 8'd9", {}, (), "const known Bits<8>", 18, ""),
    (
        "8'd255 * 8'd9",
        {},
        (),
        "const known Bits<8>",
        247,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '8'd255 * 8'd9' is truncated from 2295 to 247 because the result is only 8 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("8'd255 `* 8'd9", {}, (), "const known Bits<16>", 2295, ""),
    ("8'd128 / 8'd2", {}, (), "const known Bits<8>", 64, ""),
    (
        "8'd2 * 8'd128",
        {},
        (),
        "const known Bits<8>",
        0,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '8'd2 * 8'd128' is truncated from 256 to 0 because the result is only 8 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("8'd2 + 8'd4 * 8'd8", {}, (), "const known Bits<8>", 34, ""),
    ("(8'd2 + 8'd4) * 8'd8", {}, (), "const known Bits<8>", 48, ""),
    ("8'hxf & 8'd4", {}, (), "const Bits<8>", 4, ""),
    ("8'hxf & 8'h84", {}, (), "const Bits<8>", "8'bx0000100", ""),
    ("8'hxf & 8'hfx", {}, (), "const Bits<8>", "8'bxxxxxxxx", ""),
    ("8'hxf & 8'bx010x000", {}, (), "const Bits<8>", "8'bx0x0x000", ""),
    ("8'hxf | 8'd4", {}, (), "const Bits<8>", "8'bxxxx1111", ""),
    ("8'hxf | 8'h84", {}, (), "const Bits<8>", "8'b1xxx1111", ""),
    ("8'hxf | 8'hfx", {}, (), "const Bits<8>", 255, ""),
    ("8'hxf | 8'bx010x000", {}, (), "const Bits<8>", "8'bxx1x1111", ""),
    ("true && true", {}, (), "const Boolean", True, ""),
    ("true && false", {}, (), "const Boolean", False, ""),
    ("false && true", {}, (), "const Boolean", False, ""),
    ("false && false", {}, (), "const Boolean", False, ""),
    ("true || true", {}, (), "const Boolean", True, ""),
    ("true || false", {}, (), "const Boolean", True, ""),
    ("false || true", {}, (), "const Boolean", True, ""),
    ("false || false", {}, (), "const Boolean", False, ""),
    ("2'd1 == 2'd1", {}, (), "const Boolean", True, ""),
    ("2'd1 == 3'd1", {}, (), "const Boolean", True, ""),
    ("2 + 1 == 3", {}, (), "const Boolean", True, ""),
    ("2 + 1 == 1", {}, (), "const Boolean", False, ""),
    ("2'd1 != 2'd1", {}, (), "const Boolean", False, ""),
    ("2'd1 != 3'd1", {}, (), "const Boolean", False, ""),
    ("2 + 1 != 3", {}, (), "const Boolean", False, ""),
    ("2 + 1 != 1", {}, (), "const Boolean", True, ""),
    ("$bits(1'b0)", {}, (), "const known Bits<1>", 0, ""),
    ("'0", {}, (), "const known Bits<unknown>", 0, ""),
    ("'1", {}, (), "const known Bits<unknown>", 1, ""),
    ("'63", {}, (), "const known Bits<unknown>", 63, ""),
    ("'d0", {}, (), "const known Bits<unknown>", 0, ""),
    ("'d1", {}, (), "const known Bits<unknown>", 1, ""),
    ("'d63", {}, (), "const known Bits<unknown>", 63, ""),
    ("'d6_3", {}, (), "const known Bits<unknown>", 63, ""),
    ("'h0", {}, (), "const known Bits<unknown>", 0, ""),
    ("'h1", {}, (), "const known Bits<unknown>", 1, ""),
    ("'h3f", {}, (), "const known Bits<unknown>", 63, ""),
    ("'h3_f", {}, (), "const known Bits<unknown>", 63, ""),
    ("'o0", {}, (), "const known Bits<unknown>", 0, ""),
    ("'o1", {}, (), "const known Bits<unknown>", 1, ""),
    ("'o77", {}, (), "const known Bits<unknown>", 63, ""),
    ("'o7_7", {}, (), "const known Bits<unknown>", 63, ""),
    ("'b0", {}, (), "const known Bits<unknown>", 0, ""),
    ("'b1", {}, (), "const known Bits<unknown>", 1, ""),
    ("'b111111", {}, (), "const known Bits<unknown>", 63, ""),
    ("'b1_11_11_1", {}, (), "const known Bits<unknown>", 63, ""),
    ("64'0", {}, (), "const known Bits<64>", 0, ""),
    ("65'1", {}, (), "const known Bits<65>", 1, ""),
    ("63'63", {}, (), "const known Bits<63>", 63, ""),
    ("64'd0", {}, (), "const known Bits<64>", 0, ""),
    ("65'd1", {}, (), "const known Bits<65>", 1, ""),
    ("63'd63", {}, (), "const known Bits<63>", 63, ""),
    ("64'h0", {}, (), "const known Bits<64>", 0, ""),
    ("65'h1", {}, (), "const known Bits<65>", 1, ""),
    ("63'h3f", {}, (), "const known Bits<63>", 63, ""),
    ("64'o0", {}, (), "const known Bits<64>", 0, ""),
    ("65'o1", {}, (), "const known Bits<65>", 1, ""),
    ("63'o77", {}, (), "const known Bits<63>", 63, ""),
    ("64'b0", {}, (), "const known Bits<64>", 0, ""),
    ("65'b1", {}, (), "const known Bits<65>", 1, ""),
    ("63'b111111", {}, (), "const known Bits<63>", 63, ""),
    ("63'b111_11_1", {}, (), "const known Bits<63>", 63, ""),
    ("MXLEN'0", {}, (), "const known Bits<unknown>", 0, ""),
    ("MXLEN'0", {"MXLEN": 64}, (), "const known Bits<unknown>", 0, ""),
    ("MXLEN'0", {"MXLEN": 32}, (), "const known Bits<unknown>", 0, ""),
    ('"A literal string"', {}, (), "const string", "A literal string", ""),
    ("0xffffffffffffffff", {}, (), "const known Bits<64>", 18446744073709551615, ""),
    ("0xffs", {}, (), "signed const known Bits<9>", 255, ""),
    ("63s", {}, (), "signed const known Bits<7>", 63, ""),
    ("-1s", {}, (), "signed const known Bits<2>", -1, ""),
    ("4'b10x1", {}, (), "const Bits<4>", "4'b10x1", ""),
    ("8'hxf", {}, (), "const Bits<8>", "8'bxxxx1111", ""),
    ("6'o1x", {}, (), "const Bits<6>", "4'b1xxx", ""),
    ("4'bX011", {}, (), "const Bits<4>", "4'bx011", ""),
    ("MXLEN'5", {}, (), "const known Bits<unknown>", 5, ""),
    ("0xFF_FF", {}, (), "const known Bits<16>", 65535, ""),
    ("017", {}, (), "const known Bits<4>", 15, ""),
    ("8'sd200", {}, (), "signed const known Bits<8>", -56, ""),
    (
        "-(4'd5)",
        {},
        (),
        "const known Bits<4>",
        11,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  -(4'd5) is truncated due to insufficient bit width (from -5 to 11).\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("!true", {}, (), "Boolean", False, ""),
    ("~(4'hf)", {}, (), "const known Bits<4>", 0, ""),
    ("-(4'shf)", {}, (), "signed const known Bits<4>", 1, ""),
    (
        "8'hff + 8'h01",
        {},
        (),
        "const known Bits<8>",
        0,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '8'hff + 8'h01' is truncated from 256 to 0 because the result is only 8 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("8'hff `+ 8'h01", {}, (), "const known Bits<9>", 256, ""),
    ("4'h0 `- 4'h1", {}, (), "const known Bits<5>", -1, ""),
    ("8'hff `* 8'h02", {}, (), "const known Bits<16>", 510, ""),
    ("4'hf `<< 2", {}, (), "const known Bits<6>", 60, ""),
    (
        "8'hff * 8'h02",
        {},
        (),
        "const known Bits<8>",
        254,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '8'hff * 8'h02' is truncated from 510 to 254 because the result is only 8 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    (
        "1 << 100",
        {},
        (),
        "const known Bits<1>",
        0,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '1 << 100' is truncated from 1267650600228229401496703205376 to 0 because the result is only 1 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("0xff >> 100", {}, (), "const known Bits<8>", 0, ""),
    (
        "a << b",
        {"a": 4, "b": 100},
        (),
        "Bits<3>",
        0,
        "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of 'a << b' is truncated from 5070602400912917605986812821504 to 0 because the result is only 3 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
    ),
    ("4 / 0", {}, (), "const known Bits<3>", "<unknown>", ""),
    ("4 % 0", {}, (), "const known Bits<3>", "<unknown>", ""),
    ("a / b", {"a": 10, "b": 3}, (), "Bits<4>", 3, ""),
    ("8'hff == 0xff", {}, (), "const Boolean", True, ""),
    ("true != false", {}, (), "Boolean", True, ""),
    ("(4 >= 4) && (4 <= 4)", {}, (), "const Boolean", True, ""),
    ("false && (1 / 0 == 0)", {}, (), "const Boolean", False, ""),
    ("true || (1 / 0 == 0)", {}, (), "const Boolean", True, ""),
    ("0xf0 & 0x0f", {}, (), "const known Bits<8>", 0, ""),
    ("0xf0 | 0x0f", {}, (), "const known Bits<8>", 255, ""),
    ("0xff ^ 0x0f", {}, (), "const known Bits<8>", 240, ""),
    ("true ? 1 : 2", {}, (), "known Bits<2>", 1, ""),
    ("a ? 1 : 2", {"a": True}, (), "known Bits<2>", 1, ""),
    ("true ? 8'h1 : 16'h1", {}, (), "known Bits<16>", 1, ""),
    ("{4'hf, 4'h0}", {}, (), "const known Bits<8>", 240, ""),
    ("{1'b1, 2'b01, 1'b0}", {}, (), "const known Bits<4>", 10, ""),
    ("{4{1'b1}}", {}, (), "known Bits<4>", 15, ""),
    ("[1'd1, 1'd0, 1'd1]", {}, (), "array of const known Bits<1>", [1, 0, 1], ""),
    ("[42]", {}, (), "array of const known Bits<6>", [42], ""),
    ("(8'hff)[0]", {}, (), "Bits<1>", 1, ""),
    ("(8'hff)[7]", {}, (), "Bits<1>", 1, ""),
    ("(8'hff)[7:4]", {}, (), "known Bits<4>", 15, ""),
    ("(8'hff)[3:3]", {}, (), "known Bits<1>", 1, ""),
    ("([1'd1, 1'd0, 1'd1])[1]", {}, (), "const known Bits<1>", 0, ""),
    ("$signed(8'hff)", {}, (), "const known signed Bits<8>", -1, ""),
    ("$signed(8'h00)", {}, (), "const known signed Bits<8>", 0, ""),
    ("$width(8'hff)", {}, (), "Bits<4>", 8, ""),
    ("$width(a)", {"a": 5}, (), "Bits<2>", 3, ""),
    ('"hello"', {}, (), "const string", "hello", ""),
    ('""', {}, (), "const string", "", ""),
    ("((((1))))", {}, (), "const known Bits<1>", 1, ""),
    ("flag", {"flag": True}, (), "Boolean", True, ""),
    ("s", {"s": "abc"}, (), "string", "abc", ""),
    ("n + 1", {"n": 5}, (), "Bits<3>", 6, ""),
    ("(4'hf)[10:0]", {}, (), "known Bits<11>", 15, ""),
    ("{a, 1'b1}", {"a": 5}, (), "Bits<4>", 11, ""),
    ("{1'b1, 1'b0}", {}, (), "const known Bits<2>", 2, ""),
    ("PrivilegeMode::M", {}, ("PrivilegeMode",), "enum PrivilegeMode", 3, ""),
    ("$enum_size(PrivilegeMode)", {}, ("PrivilegeMode",), "const known Bits<2>", 3, ""),
    ("$enum_element_size(PrivilegeMode)", {}, ("PrivilegeMode",), "const known Bits<2>", 2, ""),
    (
        "$enum_to_a(PrivilegeMode)",
        {},
        ("PrivilegeMode",),
        "const array of const known Bits<2>",
        [3, 1, 0],
        "",
    ),
    ("$enum(PrivilegeMode, 3'd3)", {}, ("PrivilegeMode",), "enum PrivilegeMode", 3, ""),
    ("$array_includes?($enum_to_a(PrivilegeMode), 1)", {}, ("PrivilegeMode",), "Boolean", True, ""),
    (
        "$array_includes?($enum_to_a(PrivilegeMode), 7)",
        {},
        ("PrivilegeMode",),
        "Boolean",
        False,
        "",
    ),
    ("$bits(PrivilegeMode::M)", {}, ("PrivilegeMode",), "known Bits<2>", 3, ""),
    (
        "a.lo",
        {
            "a": {
                "bitfield": {"name": "Foo", "width": 8, "fields": {"lo": [0, 3], "hi": [4, 7]}},
                "value": 181,
            }
        },
        (),
        "Bits<4>",
        5,
        "",
    ),
    (
        "a.hi",
        {
            "a": {
                "bitfield": {"name": "Foo", "width": 8, "fields": {"lo": [0, 3], "hi": [4, 7]}},
                "value": 181,
            }
        },
        (),
        "Bits<4>",
        11,
        "",
    ),
    (
        "$bits(a)",
        {
            "a": {
                "bitfield": {"name": "Foo", "width": 8, "fields": {"lo": [0, 3], "hi": [4, 7]}},
                "value": 181,
            }
        },
        (),
        "known Bits<8>",
        181,
        "",
    ),
    (
        "s.x",
        {
            "s": {
                "struct": {"name": "Point", "members": {"x": 8, "y": 8}},
                "value": {"x": 3, "y": 4},
            }
        },
        (),
        "Bits<8>",
        3,
        "",
    ),
    ("$pc", {}, (), "Bits<64>", "<unknown>", ""),
]

# (text, parameters, enums, type error message)
TYPE_ERRORS = [
    (
        "true + 1",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> true + 1 << **HERE**\n\nA type error occurred\n  Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?\n",
    ),
    (
        "$bogus(1)",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $bogus(1) << **HERE**\n\nA type error occurred\n  $bogus is not a builtin function\n",
    ),
    (
        "X + 1",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> X << **HERE** + 1\n\nA type error occurred\n  Symbol 'X' not found\n",
    ),
    (
        "0'd0",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> 0'd0 << **HERE**\n\nA type error occurred\n  integer width must be positive (is 0)\n",
    ),
    (
        "(-1s) < 1",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> (-1s) < 1 << **HERE**\n\nA type error occurred\n  (-1s) (type = signed const known Bits<2>) and 1 (type = const known Bits<1>) are not comparable\n",
    ),
    (
        "0xffffffffffffffffs < 0",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> 0xffffffffffffffffs < 0 << **HERE**\n\nA type error occurred\n  0xffffffffffffffffs (type = signed const known Bits<65>) and 0 (type = const known Bits<1>) are not comparable\n",
    ),
    (
        "{0{1'b1}}",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> {0{1'b1}} << **HERE**\n\nA type error occurred\n  replication amount must be positive (0)\n",
    ),
    (
        "[1, 2, 3]",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> [1, 2, 3] << **HERE**\n\nA type error occurred\n  Array elements must be identical\n",
    ),
    (
        "(8'hff)[8]",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> (8'hff)[8] << **HERE**\n\nA type error occurred\n  Bits element index (8) out of range (max 7) in access '(8'hff)[8]'\n",
    ),
    (
        "(8'hff)[3:7]",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> (8'hff)[3:7] << **HERE**\n\nA type error occurred\n  zero/negative range (3:7)\n",
    ),
    (
        "([1'd1, 1'd0, 1'd1])[5]",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> ([1'd1, 1'd0, 1'd1])[5] << **HERE**\n\nA type error occurred\n  Array index out of range\n",
    ),
    (
        "$bits(true)",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $bits(true) << **HERE**\n\nA type error occurred\n  Boolean Cannot be cast to bits\n",
    ),
    (
        "$bits(false)",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $bits(false) << **HERE**\n\nA type error occurred\n  Boolean Cannot be cast to bits\n",
    ),
    (
        "totally_unknown_symbol_xyz",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> totally_unknown_symbol_xyz << **HERE**\n\nA type error occurred\n  no symbol named 'totally_unknown_symbol_xyz'\n",
    ),
    (
        '"x" - 1',
        {},
        (),
        'In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> "x" - 1 << **HERE**\n\nA type error occurred\n  Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?\n',
    ),
    (
        "$notreal(1)",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $notreal(1) << **HERE**\n\nA type error occurred\n  $notreal is not a builtin function\n",
    ),
    (
        "{true, 1'b0}",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> {true, 1'b0} << **HERE**\n\nA type error occurred\n  Concatenation only supports Bits<> types\n",
    ),
    (
        '(true ? 1 : "x")',
        {},
        (),
        'In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: (**HERE** >> true ? 1 : "x" << **HERE**)\n\nA type error occurred\n  True and false options must be same type (have const known Bits<1> and const string)\n',
    ),
    (
        "PrivilegeMode::NotAMode",
        {},
        ("PrivilegeMode",),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> PrivilegeMode::NotAMode << **HERE**\n\nA type error occurred\n  PrivilegeMode has no member 'NotAMode'\n",
    ),
    (
        "$enum(PrivilegeMode, 3'd2)",
        {},
        ("PrivilegeMode",),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $enum(PrivilegeMode, 3'd2) << **HERE**\n\nA type error occurred\n  2 is not a value in enum PrivilegeMode\n",
    ),
    (
        "$enum(PrivilegeMode, true)",
        {},
        ("PrivilegeMode",),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $enum(PrivilegeMode, true) << **HERE**\n\nA type error occurred\n  Can only cast from Bits<N> to enum\n",
    ),
    (
        "a.nope",
        {
            "a": {
                "bitfield": {"name": "Foo", "width": 8, "fields": {"lo": [0, 3], "hi": [4, 7]}},
                "value": 181,
            }
        },
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> a.nope << **HERE**\n\nA type error occurred\n  nope is not a member of bitfield Foo\n",
    ),
    (
        "s.z",
        {
            "s": {
                "struct": {"name": "Point", "members": {"x": 8, "y": 8}},
                "value": {"x": 3, "y": 4},
            }
        },
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> s.z << **HERE**\n\nA type error occurred\n  z is not a member of struct Point\n",
    ),
    (
        "$bogus_builtin_var",
        {},
        (),
        "In file [EXPRESSION]\nOn line 1\nIn the code:\n\n  0: **HERE** >> $bogus_builtin_var << **HERE**\n\nA type error occurred\n  Not a builtin variable\n",
    ),
]


def _bind(symtab: SymbolTable, name: str, value: Any) -> None:
    if isinstance(value, bool):
        symtab.add(name, Var(name, Type(TypeKind.BOOLEAN), value))
    elif isinstance(value, int):
        symtab.add(name, Var(name, Type(TypeKind.BITS, width=value.bit_length() or 1), value))
    elif isinstance(value, str):
        symtab.add(name, Var(name, Type(TypeKind.STRING), value))
    elif "bitfield" in value:
        spec = value["bitfield"]
        fields = spec["fields"]
        ranges = tuple(range(lo, hi + 1) for lo, hi in fields.values())
        bitfield = BitfieldType(spec["name"], spec["width"], tuple(fields), ranges)
        symtab.add(name, Var(name, bitfield, value["value"]))
    else:
        spec = value["struct"]
        members = spec["members"]
        widths = tuple(Type(TypeKind.BITS, width=width) for width in members.values())
        symtab.add(
            name, Var(name, StructType(spec["name"], widths, tuple(members)), value["value"])
        )


def _symtab(params: dict[str, Any], enums: tuple[str, ...]) -> SymbolTable:
    symtab = SymbolTable(IdlEnvironment(builtin_enums=tuple(ENUMS[name] for name in enums)))
    if params:
        symtab.push(None)
        for name, value in params.items():
            _bind(symtab, name, value)
    return symtab


def _encode(value: Any) -> Any:
    if isinstance(value, UnknownLiteral):
        return str(value)
    if isinstance(value, list):
        return [_encode(item) for item in value]
    if isinstance(value, dict):
        return {key: _encode(item) for key, item in value.items()}
    return value


@pytest.mark.parametrize(("text", "params", "enums", "type_", "value", "warning"), EVALUATIONS)
def test_expression_type_and_value(text, params, enums, type_, value, warning):
    symtab = _symtab(params, enums)
    node = parser.parse_expression(text, label=EXPRESSION_LABEL)
    node.type_check(symtab, strict=False)
    assert str(node.type(symtab)) == type_
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        try:
            actual = _encode(node.value(symtab))
        except IdlValueUnknown:
            actual = UNKNOWN
    assert actual == value
    assert "".join(str(item.message) for item in caught) == warning


@pytest.mark.parametrize(("text", "params", "enums", "message"), TYPE_ERRORS)
def test_expression_type_error(text, params, enums, message):
    node = parser.parse_expression(text, label=EXPRESSION_LABEL)
    with pytest.raises(IdlTypeError) as error:
        node.type_check(_symtab(params, enums), strict=False)
        node.type(_symtab(params, enums))
    assert error.value.message == message


# --- Regression tests ---------------------------------------


def _eval(text: str, symtab: SymbolTable) -> tuple[str, Any]:
    node = parser.parse_expression(text, label=EXPRESSION_LABEL)
    node.type_check(symtab, strict=False)
    return str(node.type(symtab)), node.value(symtab)


def test_id_type_follows_the_current_scope() -> None:
    # An identifier's type is not memoized, so a shadowing binding changes the type.
    node = parser.parse_expression("a + 1", label=EXPRESSION_LABEL)
    symtab = SymbolTable(IdlEnvironment())
    symtab.push(None)
    symtab.add("a", Var("a", Type(TypeKind.BITS, width=2), 2))
    assert (str(node.type(symtab)), node.value(symtab)) == ("Bits<2>", 3)
    symtab.push(None)
    symtab.add("a", Var("a", Type(TypeKind.BITS, width=8), 128))
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        assert (str(node.type(symtab)), node.value(symtab)) == ("Bits<8>", 129)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A negative shift count reverses the shift direction.
        ("$signed(8'd255) << $signed(8'd255)", -1),
        ("$signed(8'd254) >> $signed(8'd255)", -4),
        # A negative bit index reads 0.
        ("8'd255[$signed(8'd255)]", 0),
        # Arithmetic shift with a negative count.
        ("$signed(8'd255) >>> $signed(8'd255)", -2),
        ("8'd128 >>> $signed(8'd255)", -256),
    ],
)
def test_negative_shift_amounts(text: str, expected: int) -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert _eval(text, symtab)[1] == expected


@pytest.mark.parametrize(
    "text",
    [
        *(
            f"4'b10x1 {op} 4'd1"
            for op in ["+", "-", "*", "/", "%", "^", ">>", ">>>", "<", ">", ">="]
        ),
        *(f"4'd1 {op} 4'b10x1" for op in ["+", "&", "|", "<", "<=", ">>>"]),
    ],
)
def test_unknown_bit_operands_give_an_unknown_value(text: str) -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        with pytest.raises(IdlValueUnknown):
            _eval(text, symtab)


def test_shifting_unknown_bits_truncates_both_masks() -> None:
    symtab = SymbolTable(IdlEnvironment())
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        assert _eval("4'b10x1 << 4'd4", symtab)[1] == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # Truncating toward zero (RISC-V DIV/REM semantics, matching div.yaml and rem.yaml).
        ("$signed(8'hF9) / $signed(8'h02)", -3),
        ("$signed(8'hF9) % $signed(8'h02)", -1),
        ("$signed(8'h07) / $signed(8'hFE)", -3),
        ("$signed(8'h07) % $signed(8'hFE)", 1),
        ("$signed(8'hF9) / $signed(8'hFE)", 3),
        ("$signed(8'hF9) % $signed(8'hFE)", -1),
        ("$signed(8'h07) / $signed(8'h02)", 3),
        ("$signed(8'h07) % $signed(8'h02)", 1),
        ("$signed(8'hFA) / $signed(8'h02)", -3),
        ("$signed(8'hFA) % $signed(8'h02)", 0),
        ("$signed(8'h00) / $signed(8'hFE)", 0),
        ("$signed(8'h00) % $signed(8'hFE)", 0),
        ("8'd7 / 8'd2", 3),
        ("8'd7 % 8'd2", 1),
        # Avoid float precision loss on wide signed integers.
        ("$signed(64'h8000000000000001) / $signed(64'h0000000000000002)", -(2**62) + 1),
        ("$signed(64'h8000000000000001) % $signed(64'h0000000000000002)", -1),
    ],
)
def test_signed_division_and_remainder_truncate_toward_zero(text: str, expected: int) -> None:
    symtab = SymbolTable(IdlEnvironment())
    assert _eval(text, symtab)[1] == expected


def test_unsized_unknown_bit_literal_evaluates_to_its_partial_value() -> None:
    # The unsized literal gives the same partially known value as the sized literal.
    symtab = SymbolTable(IdlEnvironment())
    unsized = parser.parse_expression("'b10x1", label=EXPRESSION_LABEL)
    sized = parser.parse_expression("4'b10x1", label=EXPRESSION_LABEL)
    assert isinstance(unsized.value(symtab), UnknownLiteral)
    assert unsized.value(symtab) == sized.value(symtab)
