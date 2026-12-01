# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""IDL statement type checking and evaluation.

Each case gives the input, the facts to observe, and the expected facts. An error case gives the
type error reason.
"""

from __future__ import annotations

import pytest

from udb.idl import IdlTypeError

from .semantics_helpers import compile_func_body, compile_isa, make_symtab, run_semantic_case

UNKNOWN = "<unknown>"


def _value(observed):
    return observed["value"] if observed["known"] else UNKNOWN


def summarize(result):
    """Reduce a semantic observation to the facts that a case checks."""
    if not result["ok"]:
        return {"error": result["message"].split("A type error occurred")[-1].strip()}
    out = {}
    if result["warnings"]:
        out["warnings"] = result["warnings"]
    for key in ("const_eval", "satisfied"):
        if key in result:
            out[key] = result[key]
    if "type" in result:
        out["type"] = result["type"]["text"]
    for key in ("value", "values", "execute"):
        if key in result:
            out[key] = _value(result[key])
    if "return_type" in result:
        out["return"] = (result["return_type"]["text"], _value(result["return_value"]))
        values = _value(result["return_values"])
        if values != [out["return"][1]]:
            out["return_values"] = values
    if "symbols" in result:
        out["symbols"] = {
            name: None if symbol is None else (symbol["type"]["text"], _value(symbol["value"]))
            for name, symbol in result["symbols"].items()
        }
    if "functions" in result:
        out["functions"] = [
            (
                function["name"],
                tuple(f"{type_['text']} {name}" for type_, name in function["arguments"]),
                function["return_type"]["text"],
                function["const_eval"],
            )
            for function in result["functions"]
        ]
    return out


XLENS = {"possible_xlens": [32, 64]}
MOCK_CSR = {
    "mxlen": 64,
    "possible_xlens": [32, 64],
    "csrs": [
        {
            "name": "mockcsr",
            "address": 768,
            "length": 64,
            "fields": [
                {"name": "RO", "width": 8, "value": 5, "type": "RO"},
                {"name": "RW", "width": 8, "type": "RW"},
            ],
        }
    ],
}
REGISTER_FILES = {
    "mxlen": 64,
    "register_files": [
        {"name": "X", "width": 64, "count": 32},
        {"name": "F", "width": 64, "count": 32},
    ],
    "vars": [
        {"name": "rs1", "type": "Bits<5>", "value": 3},
        {"name": "rd", "type": "Bits<5>", "value": 7},
        {"name": "value", "type": "Bits<64>"},
    ],
}


def case(id, root, text, expected, *, setup=None, returns=None, strict=False, observe=None):
    """Return a case: parse *text* as *root*, observe the *observe* facts, and get *expected*."""
    return pytest.param(root, text, setup or {}, returns, strict, observe or {}, expected, id=id)


def expression_type(id, text, expected):
    """Return a case that type-checks an expression. *expected* is a type or a result."""
    expected = {"type": expected} if isinstance(expected, str) else expected
    return case(id, "expression", text, expected, setup=XLENS, observe={"type": True})


def isa_case(id, text, expected=None):
    """Return a case that compiles an ISA. Without *expected*, it must compile."""
    return case(id, "isa", text, expected or {})


def body_return(id, text, returns, expected):
    """Return a case that runs a function body and observes its return type and value."""
    return case(
        id, "function_body", text, {"return": expected}, returns=returns, observe={"return": True}
    )


CASES = [
    expression_type("type__primitive_types_bits__bits_literal_32", "32'd0", "const known Bits<32>"),
    expression_type("type__primitive_types_bits__bits_literal_64", "64'd0", "const known Bits<64>"),
    expression_type("type__primitive_types_bits__bits_literal_8", "8'hFF", "const known Bits<8>"),
    expression_type(
        "type__primitive_types_bits__bits_literal_no_width_decimal",
        "'d13",
        "const known Bits<unknown>",
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_no_width_hex", "'hFF", "const known Bits<unknown>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_decimal", "13", "const known Bits<4>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_hex", "0xd", "const known Bits<4>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_octal", "015", "const known Bits<4>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_binary", "0b1101", "const known Bits<4>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_signed",
        "-13s",
        "signed const known Bits<5>",
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_signed_hex",
        "-0xds",
        "signed const known Bits<5>",
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_zero", "0", "const known Bits<1>"
    ),
    expression_type(
        "type__primitive_types_bits__bits_literal_c_style_large", "0xfff", "const known Bits<12>"
    ),
    expression_type("type__primitive_types_boolean_true__boolean_literal_true", "true", "Boolean"),
    expression_type(
        "type__primitive_types_boolean_false__boolean_literal_false", "false", "Boolean"
    ),
    expression_type(
        "type__operators_binary__binary_add_width_extension", "4'hF + 8'h01", "const known Bits<8>"
    ),
    expression_type(
        "type__operators_binary__binary_subtract_width_extension",
        "8'hFF - 4'h1",
        "const known Bits<8>",
    ),
    expression_type(
        "type__operators_comparison__comparison_greater_than", "4'h5 > 4'h3", "const Boolean"
    ),
    expression_type(
        "type__operators_comparison__comparison_less_than", "4'h3 < 4'h5", "const Boolean"
    ),
    expression_type(
        "type__operators_comparison__comparison_greater_equal", "4'h5 >= 4'h3", "const Boolean"
    ),
    expression_type(
        "type__operators_comparison__comparison_less_equal", "4'h3 <= 4'h5", "const Boolean"
    ),
    expression_type("type__operators_equality__equality_equal", "4'h5 == 4'h5", "const Boolean"),
    expression_type(
        "type__operators_equality__equality_not_equal", "4'h5 != 4'h3", "const Boolean"
    ),
    expression_type("type__operators_logical__logical_and", "true && false", "const Boolean"),
    expression_type("type__operators_logical__logical_or", "true || false", "const Boolean"),
    expression_type(
        "type__operators_widening__widening_multiply", "4'hF `* 4'hF", "const known Bits<8>"
    ),
    expression_type(
        "type__operators_widening__widening_add", "4'hF `+ 4'h1", "const known Bits<5>"
    ),
    expression_type(
        "type__operators_widening__widening_left_shift", "4'hF `<< 2", "const known Bits<6>"
    ),
    expression_type("type__operators_bit_extraction__single_bit_extraction", "8'hFF[3]", "Bits<1>"),
    expression_type(
        "type__operators_bit_extraction__range_extraction", "8'hFF[7:4]", "known Bits<4>"
    ),
    expression_type(
        "type__operators_concatenation__concatenation", "{4'hF, 4'h0}", "const known Bits<8>"
    ),
    expression_type("type__operators_concatenation__replication", "{4{2'b10}}", "known Bits<8>"),
    expression_type(
        "type__casting_signed__signed_cast", "$signed(4'b1111)", "const known signed Bits<4>"
    ),
    expression_type(
        "type__type_conversions__implicit_width_conversion_unsigned",
        "4'b1111 + 8'b00000001",
        "const known Bits<8>",
    ),
    expression_type("type__operators_bitwise__bitwise_and", "8'hFF & 8'h0F", "const known Bits<8>"),
    expression_type("type__operators_bitwise__bitwise_or", "8'hF0 | 8'h0F", "const known Bits<8>"),
    expression_type("type__operators_bitwise__bitwise_xor", "8'hFF ^ 8'hAA", "const known Bits<8>"),
    expression_type("type__operators_bitwise__bitwise_not", "~8'hFF", "const known Bits<8>"),
    expression_type("type__operators_shift__left_shift", "8'h01 << 4", "const known Bits<8>"),
    expression_type(
        "type__operators_shift__right_shift_logical", "8'hFF >> 4", "const known Bits<8>"
    ),
    expression_type(
        "type__operators_shift__right_shift_arithmetic", "8'hFF >>> 4", "const known Bits<8>"
    ),
    expression_type(
        "type__operators_multiply_divide__multiply_preserves_width",
        "4'hF * 4'hF",
        "const known Bits<4>",
    ),
    expression_type(
        "type__operators_multiply_divide__divide_preserves_width",
        "8'hFF / 4'h2",
        "const known Bits<8>",
    ),
    expression_type(
        "type__operators_multiply_divide__modulo_preserves_width",
        "8'hFF % 4'h3",
        "const known Bits<8>",
    ),
    expression_type("type__operators_unary__unary_minus", "-8'h10", "const known Bits<8>"),
    expression_type("type__operators_unary__logical_not", "!true", "Boolean"),
    expression_type(
        "type__operators_ternary__ternary_basic", "true ? 8'hFF : 8'h00", "known Bits<8>"
    ),
    expression_type(
        "type__operators_ternary__ternary_same_width", "false ? 4'hF : 4'h0", "known Bits<4>"
    ),
    expression_type(
        "type__casting_bits__bits_cast_preserves_width", "$bits(8'hFF)", "const known Bits<8>"
    ),
    expression_type(
        "type__type_conversions_signed__signed_unsigned_mix", "4'sd7 + 4'd1", "const known Bits<4>"
    ),
    expression_type(
        "type__type_conversions_signed__signed_preserves_when_both_signed",
        "4'sd7 + 4'sd1",
        "const signed known Bits<4>",
    ),
    expression_type(
        "type__edge_cases_width_one__width_one_addition", "1'b1 + 1'b1", "const known Bits<1>"
    ),
    expression_type(
        "type__edge_cases_width_one__width_one_bitwise", "1'b1 & 1'b0", "const known Bits<1>"
    ),
    expression_type(
        "type__edge_cases_large_widths__large_width_64",
        "64'hFFFFFFFFFFFFFFFF + 64'h1",
        "const known Bits<64>",
    ),
    expression_type(
        "type__edge_cases_large_widths__large_width_128", "128'd1 << 127", "const known Bits<128>"
    ),
    expression_type(
        "type__complex_expressions__nested_arithmetic",
        "(4'hF + 4'h1) * 4'h2",
        "const known Bits<4>",
    ),
    expression_type(
        "type__complex_expressions__mixed_operators",
        "(8'hFF & 8'h0F) + 8'h01",
        "const known Bits<8>",
    ),
    expression_type(
        "type__complex_expressions__comparison_in_ternary",
        "(4'h5 > 4'h3) ? 8'hFF : 8'h00",
        "known const Bits<8>",
    ),
    expression_type(
        "type__complex_expressions__nested_ternary",
        "true ? (false ? 4'h1 : 4'h2) : 4'h3",
        "known Bits<4>",
    ),
    expression_type(
        "type__complex_expressions__chained_comparisons",
        "(4'h5 > 4'h3) && (4'h2 < 4'h4)",
        "const Boolean",
    ),
    expression_type(
        "type__operators_concatenation_extended__triple_concatenation",
        "{4'hF, 4'h0, 4'h5}",
        "const known Bits<12>",
    ),
    expression_type(
        "type__operators_concatenation_extended__mixed_width_concatenation",
        "{8'hFF, 4'hF, 2'b11}",
        "const known Bits<14>",
    ),
    expression_type(
        "type__operators_concatenation_extended__nested_concatenation",
        "{{2'b11, 2'b00}, 4'hF}",
        "const known Bits<8>",
    ),
    expression_type(
        "type__operators_bit_extraction_extended__full_range_extraction",
        "8'hFF[7:0]",
        "known Bits<8>",
    ),
    expression_type(
        "type__operators_bit_extraction_extended__single_bit_high", "8'hFF[7]", "Bits<1>"
    ),
    expression_type(
        "type__operators_bit_extraction_extended__middle_range_extraction",
        "16'hABCD[11:4]",
        "known Bits<8>",
    ),
    expression_type("type__literals_formats__binary_literal", "8'b11110000", "const known Bits<8>"),
    expression_type("type__literals_formats__decimal_literal", "8'd255", "const known Bits<8>"),
    expression_type("type__literals_formats__hex_literal", "16'hABCD", "const known Bits<16>"),
    expression_type(
        "type__literals_formats__signed_decimal_literal", "8'sd127", "signed const known Bits<8>"
    ),
    expression_type(
        "type__literals_formats__signed_hex_literal", "8'sh7F", "signed const known Bits<8>"
    ),
    expression_type(
        "type__operators_widening_extended__widening_subtract",
        "4'hF `- 4'h1",
        "const known Bits<5>",
    ),
    expression_type(
        "type__operators_widening_extended__widening_with_different_widths",
        "8'hFF `+ 4'hF",
        "const known Bits<9>",
    ),
    expression_type(
        "type__operator_precedence__precedence_multiply_add",
        "4'h2 + 4'h3 * 4'h4",
        "const known Bits<4>",
    ),
    expression_type(
        "type__operator_precedence__precedence_shift_add",
        "8'h01 << 2 + 8'h01",
        "const known Bits<8>",
    ),
    expression_type(
        "type__operator_precedence__precedence_parentheses",
        "(8'h01 + 8'h02) * 8'h03",
        "const known Bits<8>",
    ),
    expression_type("type__string_literals__string_literal_basic", '"hello"', "const string"),
    expression_type("type__string_literals__string_literal_empty", '""', "const string"),
    expression_type(
        "type__string_literals__string_literal_with_spaces", '"hello world"', "const string"
    ),
    expression_type("type__edge_cases_extended__zero_value", "8'h00", "const known Bits<8>"),
    expression_type(
        "type__edge_cases_extended__alternating_bits", "8'b10101010", "const known Bits<8>"
    ),
    expression_type(
        "type__edge_cases_extended__power_of_two_width", "32'hFFFFFFFF", "const known Bits<32>"
    ),
    expression_type(
        "type__negative_tests__boolean_arithmetic_error",
        "true + false",
        {
            "error": "Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__logical_operator_requires_boolean",
        "1 && 0",
        {"error": "left-hand side of && needs to be boolean (is const known Bits<1>) (1 && 0)"},
    ),
    expression_type(
        "type__negative_tests__bitwise_on_boolean",
        "true & false",
        {
            "error": "Bitwise operation is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__ternary_condition_must_be_boolean",
        "1 ? 2 : 3",
        {"error": "ternary selector must be bool (maybe you meant '1 != 0'?)"},
    ),
    expression_type(
        "type__negative_tests__boolean_subtraction_error",
        "true - false",
        {
            "error": "Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_multiplication_error",
        "true * false",
        {
            "error": "Multiplication/division is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_division_error",
        "true / false",
        {
            "error": "Multiplication/division is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_shift_error",
        "true << 1",
        {"error": "Unsupported type for left shift: Boolean"},
    ),
    expression_type(
        "type__negative_tests__boolean_bitwise_or_error",
        "true | false",
        {
            "error": "Bitwise operation is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_bitwise_xor_error",
        "true ^ false",
        {
            "error": "Bitwise operation is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_bitwise_not_error",
        "~true",
        {"error": "Boolean does not support unary ~ operator"},
    ),
    expression_type(
        "type__negative_tests__comparison_result_in_arithmetic",
        "(4'h5 > 4'h3) + 1",
        {
            "error": "Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__bits_in_logical_and",
        "4'hF && 4'h0",
        {
            "error": "left-hand side of && needs to be boolean (is const known Bits<4>) (4'hF && 4'h0)"
        },
    ),
    expression_type(
        "type__negative_tests__bits_in_logical_or",
        "4'hF || 4'h0",
        {
            "error": "left-hand side of || needs to be boolean (is const known Bits<4>) (4'hF || 4'h0)"
        },
    ),
    expression_type(
        "type__negative_tests__logical_not_on_bits",
        "!4'hF",
        {
            "error": "const known Bits<4> does not support unary ! operator. Perhaps you want '4'hF != 0'?"
        },
    ),
    expression_type(
        "type__negative_tests__boolean_modulo_error",
        "true % false",
        {
            "error": "Multiplication/division is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests__unary_minus_on_boolean",
        "-true",
        {"error": "Boolean does not support unary - operator"},
    ),
    expression_type(
        "type__array_literals__array_literal_basic",
        "[4'h1, 4'h2, 4'h3]",
        "array of const known Bits<4>",
    ),
    expression_type(
        "type__array_literals__array_literal_nested",
        "[[4'h1, 4'h2], [4'h3, 4'h4]]",
        "array of array of const known Bits<4>",
    ),
    expression_type(
        "type__operators_ternary_extended__ternary_different_widths",
        "true ? 4'hF : 8'h00",
        "known Bits<8>",
    ),
    expression_type(
        "type__operators_ternary_extended__ternary_nested_condition",
        "(true ? false : true) ? 4'h1 : 4'h2",
        "known Bits<4>",
    ),
    expression_type(
        "type__operators_ternary_extended__ternary_with_comparison",
        "true ? (4'h5 > 4'h3) : (4'h2 < 4'h4)",
        "const Boolean",
    ),
    expression_type(
        "type__casting_extended__signed_cast_preserves_width",
        "$signed(16'hFFFF)",
        "const known signed Bits<16>",
    ),
    expression_type(
        "type__complex_expressions_extended__nested_bitwise_and_arithmetic",
        "((8'hFF & 8'h0F) + 8'h01) * 8'h02",
        "const known Bits<8>",
    ),
    expression_type(
        "type__complex_expressions_extended__shift_with_concatenation",
        "{4'hF, 4'h0} << 2",
        "const known Bits<8>",
    ),
    expression_type(
        "type__complex_expressions_extended__ternary_with_bitwise",
        "true ? (8'hFF & 8'h0F) : (8'hF0 | 8'h0F)",
        "known Bits<8>",
    ),
    expression_type(
        "type__complex_expressions_extended__comparison_with_arithmetic",
        "(4'h5 + 4'h3) > (4'h2 * 4'h4)",
        "const Boolean",
    ),
    expression_type(
        "type__complex_expressions_extended__logical_with_comparisons",
        "(4'h5 > 4'h3) && (4'h2 < 4'h4) || (4'h1 == 4'h1)",
        "const Boolean",
    ),
    expression_type(
        "type__signed_arithmetic__signed_subtraction", "4'sd7 - 4'sd1", "const signed known Bits<4>"
    ),
    expression_type(
        "type__signed_arithmetic__signed_multiplication",
        "4'sd7 * 4'sd2",
        "const signed known Bits<4>",
    ),
    expression_type("type__signed_arithmetic__signed_comparison", "4'sd7 > 4'sd3", "const Boolean"),
    expression_type(
        "type__signed_arithmetic__signed_negative_literal", "-4'sd5", "signed const known Bits<4>"
    ),
    expression_type(
        "type__operators_widening_comprehensive__widening_multiply_different_widths",
        "8'hFF `* 4'hF",
        "const known Bits<12>",
    ),
    expression_type(
        "type__operators_concat_replic_extended__replication_with_concatenation",
        "{{2{2'b10}}, 4'hF}",
        "known Bits<8>",
    ),
    expression_type(
        "type__operators_concat_replic_extended__nested_replication",
        "{2{{2{1'b1}}}}",
        "known Bits<4>",
    ),
    expression_type(
        "type__operators_concat_replic_extended__concatenation_with_extraction",
        "{8'hFF[7:4], 8'h00[3:0]}",
        "known Bits<8>",
    ),
    expression_type(
        "type__negative_tests_complex__string_in_arithmetic",
        '"hello" + 1',
        {
            "error": "Addition/subtraction is only defined for integral types. Maybe you forgot a $bits cast?"
        },
    ),
    expression_type(
        "type__negative_tests_complex__string_in_comparison",
        '"hello" == 1',
        {
            "error": '"hello" (type = const string) and 1 (type = const known Bits<1>) are not comparable'
        },
    ),
    expression_type(
        "type__negative_tests_complex__ternary_branch_type_mismatch",
        'true ? 4\'hF : "string"',
        {
            "error": "True and false options must be same type (have const known Bits<4> and const string)"
        },
    ),
    expression_type(
        "type__negative_tests_complex__concatenation_with_boolean",
        "{true, 4'hF}",
        {"error": "Concatenation only supports Bits<> types"},
    ),
    expression_type(
        "type__negative_tests_complex__replication_with_boolean",
        "{4{true}}",
        {"error": "value of replication must be a Bits type"},
    ),
    expression_type(
        "type__negative_tests_complex__signed_cast_on_boolean",
        "$signed(true)",
        {"error": "$signed cast only works on Bits types"},
    ),
    case(
        "type__initialization_declarations__variable_declaration_with_init",
        "function_body",
        "Bits<8> x = 8'hFF;",
        {"symbols": {"x": None}},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_declarations__variable_declaration_signed",
        "function_body",
        "Bits<8> x = 8'sd127;",
        {"symbols": {"x": None}},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_declarations__variable_declaration_with_expression",
        "function_body",
        "Bits<8> x = 8'hFF + 8'h01;",
        {"symbols": {"x": None}},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_declarations__variable_declaration_with_comparison",
        "function_body",
        "Boolean flag = (4'h5 > 4'h3);",
        {"symbols": {"flag": None}},
        setup=XLENS,
        observe={"symbols": ["flag"]},
    ),
    case(
        "type__initialization_declarations__variable_declaration_with_ternary",
        "function_body",
        "Bits<8> x = true ? 8'hFF : 8'h00;",
        {"symbols": {"x": None}},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_errors__declaration_type_mismatch_boolean_to_bits",
        "function_body",
        "Bits<8> x = true;",
        {"error": "Incompatible type (Bits<8>, Boolean) in assignment"},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_errors__declaration_type_mismatch_bits_to_boolean",
        "function_body",
        "Boolean flag = 8'hFF;",
        {"error": "Incompatible type (Boolean, const known Bits<8>) in assignment"},
        setup=XLENS,
        observe={"symbols": ["flag"]},
    ),
    case(
        "type__initialization_errors__declaration_width_mismatch",
        "function_body",
        "Bits<4> x = 8'hFF;",
        {"symbols": {"x": None}},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    case(
        "type__initialization_errors__declaration_string_to_bits",
        "function_body",
        'Bits<8> x = "hello";',
        {"error": "Incompatible type (Bits<8>, const string) in assignment"},
        setup=XLENS,
        observe={"symbols": ["x"]},
    ),
    expression_type(
        "type__edge_cases_boundaries__max_width_literal", "256'd1", "const known Bits<256>"
    ),
    expression_type(
        "type__edge_cases_boundaries__single_bit_all_operations",
        "(1'b1 & 1'b1) | (1'b0 ^ 1'b1)",
        "const known Bits<1>",
    ),
    expression_type(
        "type__edge_cases_boundaries__nested_parentheses_deep",
        "((((4'hF))))",
        "const known Bits<4>",
    ),
    expression_type(
        "type__edge_cases_boundaries__chained_ternary_operators",
        "true ? 4'h1 : false ? 4'h2 : true ? 4'h3 : 4'h4",
        "known Bits<4>",
    ),
    expression_type(
        "type__edge_cases_boundaries__mixed_signed_unsigned_complex",
        "(4'sd7 + 4'd1) * (4'sd2 - 4'd1)",
        "const known Bits<4>",
    ),
    expression_type(
        "type__edge_cases_boundaries__all_comparison_operators_chained",
        "(4'h5 > 4'h3) && (4'h2 < 4'h4) && (4'h1 <= 4'h2) && (4'h3 >= 4'h3) && (4'h1 == 4'h1) && (4'h2 != 4'h3)",
        "const Boolean",
    ),
    expression_type(
        "type__edge_cases_boundaries__widening_operators_chained",
        "4'hF `+ 4'h1 `+ 4'h1",
        "const known Bits<6>",
    ),
    expression_type(
        "type__edge_cases_boundaries__concatenation_with_single_bits",
        "{1'b1, 1'b0, 1'b1, 1'b0, 1'b1, 1'b0, 1'b1, 1'b0}",
        "const known Bits<8>",
    ),
    expression_type(
        "type__edge_cases_boundaries__nested_bit_extraction", "16'hABCD[15:8][7:4]", "known Bits<4>"
    ),
    expression_type(
        "type__signed_unsigned_mixing__signed_unsigned_comparison",
        "4'sd7 > 4'd3",
        {
            "error": "4'sd7 (type = signed const known Bits<4>) and 4'd3 (type = const known Bits<4>) are not comparable"
        },
    ),
    expression_type(
        "type__signed_unsigned_mixing__signed_unsigned_bitwise",
        "4'sd7 & 4'd3",
        "const known Bits<4>",
    ),
    expression_type(
        "type__signed_unsigned_mixing__signed_unsigned_shift",
        "4'sd7 << 4'd2",
        "signed const known Bits<4>",
    ),
    expression_type(
        "type__signed_unsigned_mixing__signed_unsigned_ternary",
        "true ? 4'sd7 : 4'd3",
        "known Bits<4>",
    ),
    expression_type(
        "type__signed_unsigned_mixing__cast_unsigned_to_signed_in_expression",
        "$signed(4'd7) + 4'sd1",
        "const signed known Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__deeply_nested_arithmetic",
        "((4'h1 + 4'h2) * (4'h3 - 4'h1)) / ((4'h2 + 4'h1) % 4'h2)",
        "const known Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__nested_ternary_with_arithmetic",
        "(4'h5 > 4'h3) ? (4'h1 + 4'h2) : ((4'h2 < 4'h4) ? (4'h3 * 4'h2) : (4'h4 - 4'h1))",
        "known const Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__concatenation_with_nested_operations",
        "{(4'hF & 4'h0F), (4'h0 | 4'h0F)}",
        "const known Bits<8>",
    ),
    expression_type(
        "type__complex_nested_expressions__bit_extraction_on_expression_result",
        "(8'hFF + 8'h01)[7:4]",
        "known Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__cast_on_complex_expression",
        "$signed((4'hF + 4'h1) * 4'h2)",
        "const known signed Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__logical_operators_with_nested_comparisons",
        "((4'h5 > 4'h3) && (4'h2 < 4'h4)) || ((4'h1 == 4'h1) && (4'h2 != 4'h3))",
        "const Boolean",
    ),
    expression_type(
        "type__complex_nested_expressions__widening_in_nested_expression",
        "(4'hF `+ 4'h1) `* 4'h2",
        "const known Bits<9>",
    ),
    expression_type(
        "type__complex_nested_expressions__mixed_operators_precedence_complex",
        "4'h1 + 4'h2 * 4'h3 - 4'h4 / 4'h2 % 4'h3",
        "const known Bits<4>",
    ),
    expression_type(
        "type__complex_nested_expressions__all_bitwise_operators_combined",
        "((8'hFF & 8'h0F) | (8'hF0 ^ 8'hAA)) & ~8'h55",
        "const known Bits<8>",
    ),
    case(
        "flow__if_statements__if_statement_basic",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (true) {\n  Bits<8> x = 8'hFF;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__if_statements__if_else_statement",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (4'h5 > 4'h3) {\n  Bits<8> x = 8'hFF;\n} else {\n  Bits<8> x = 8'h00;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__if_statements__if_elsif_else_statement",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (4'h5 > 4'h3) {\n  Bits<8> x = 8'hFF;\n} else if (4'h2 < 4'h4) {\n  Bits<8> x = 8'h0F;\n} else {\n  Bits<8> x = 8'h00;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__if_statements__nested_if_statements",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (true) {\n  if (false) {\n    Bits<8> x = 8'hFF;\n  }\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__if_statement_errors__if_condition_not_boolean",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (8'hFF) {\n  Bits<8> x = 8'h00;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"error": "'8'hFF' is not boolean. Maybe you meant 'if ((8'hFF) != 0)'?"},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__if_statement_errors__if_condition_integer",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nif (1) {\n  Bits<8> x = 8'h00;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"error": "'1' is not boolean. Maybe you meant 'if ((1) != 0)'?"},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__for_loops__for_loop_basic",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nfor (U32 i=0; i<10; i=i+1) {\n  Bits<8> x = 8'hFF;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__for_loops__for_loop_with_computation",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nBits<32> sum = 32'd0;\nfor (U32 i=0; i<10; i=i+1) {\n  sum = sum + 32'd1;\n}\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__variable_operations__variable_declaration_and_assignment",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nBits<8> x;\nx = 8'hFF;\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__variable_operations__multiple_variable_declarations",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nBits<8> x = 8'hFF;\nBits<8> y = 8'h00;\nBits<8> z = x + y;\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__variable_operations__variable_reassignment",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nBits<8> x = 8'hFF;\nx = 8'h00;\n\n    return 32'd0;\n  }\n}\n",
        {"functions": [("test_function", (), "Bits<32>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__variable_errors__assign_wrong_type",
        "isa",
        "%version: 1.0\n\nfunction test_function {\n  returns Bits<32>\n  description { semantic fixture }\n  body {\nBits<8> x = 8'hFF;\nx = true;\n\n    return 32'd0;\n  }\n}\n",
        {"error": "Incompatible type in assignment (Bits<8>, Boolean)"},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__return_statements__return_statement_basic",
        "isa",
        "%version: 1.0\n\nfunction get_value {\n  returns Bits<8>\n  description { descriptive }\n  body {\n    return 8'hFF;\n  }\n}\n",
        {"functions": [("get_value", (), "Bits<8>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__return_statements__conditional_return",
        "isa",
        "%version: 1.0\n\nfunction get_value {\n  returns Bits<8>\n  arguments Boolean flag\n  description { descriptive }\n  body {\n    if (flag) {\n      return 8'hFF;\n    } else {\n      return 8'h00;\n    }\n    }\n}\n",
        {"functions": [("get_value", ("Boolean flag",), "Bits<8>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__function_definitions__function_with_parameters",
        "isa",
        "%version: 1.0\n\nfunction add_values {\n  returns Bits<8>\n  arguments Bits<8> a, Bits<8> b\n  description { descriptive }\n  body {\n    return a + b;\n  }\n}\n",
        {"functions": [("add_values", ("Bits<8> a", "Bits<8> b"), "Bits<8>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__function_definitions__function_with_local_variables",
        "isa",
        "%version: 1.0\n\nfunction compute {\n  returns Bits<8>\n  description { descriptive }\n  body {\n    Bits<8> x = 8'hFF;\n    Bits<8> y = 8'h0F;\n    return x & y;\n  }\n}\n",
        {"functions": [("compute", (), "Bits<8>", True)]},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__enum_definitions__enum_definition_basic",
        "isa",
        "%version: 1.0\n\nenum PrivilegeMode {\n  User 0\n  Supervisor 1\n  Machine 3\n}\n",
        {"functions": []},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "flow__bitfield_definitions__bitfield_definition_basic",
        "isa",
        "%version: 1.0\n\nbitfield (64) Mstatus {\n  SD   63\n  MBE  37\n  SBE  36\n  SXL  35-34\n  UXL  33-32\n  TSR  22\n  TW   21\n  TVM  20\n  MXR  19\n  SUM  18\n  MPRV 17\n}\n",
        {"functions": []},
        setup=XLENS,
        observe={"functions": True},
    ),
    case(
        "adv_decl_bits_1",
        "function_body",
        "Bits<1> x = 1; return x;",
        {"const_eval": True, "return": ("Bits<1>", "1"), "symbols": {"x": ("Bits<1>", "1")}},
        returns="Bits<1>",
        observe={"return": True, "symbols": ["x"], "const_eval": True},
    ),
    case(
        "adv_decl_bits_2",
        "function_body",
        "Bits<2> x = 3; return x;",
        {"const_eval": True, "return": ("Bits<2>", "3"), "symbols": {"x": ("Bits<2>", "3")}},
        returns="Bits<2>",
        observe={"return": True, "symbols": ["x"], "const_eval": True},
    ),
    case(
        "adv_decl_bits_24",
        "function_body",
        "Bits<24> x = 4095; return x;",
        {
            "const_eval": True,
            "return": ("Bits<24>", "4095"),
            "symbols": {"x": ("Bits<24>", "4095")},
        },
        returns="Bits<24>",
        observe={"return": True, "symbols": ["x"], "const_eval": True},
    ),
    case(
        "adv_reassign_bits_2",
        "function_body",
        "Bits<2> x = 0; x = 2; return x;",
        {"return": ("Bits<2>", "2"), "symbols": {"x": ("Bits<2>", "2")}},
        returns="Bits<2>",
        observe={"return": True, "symbols": ["x"]},
    ),
    case(
        "adv_reassign_bits_17",
        "function_body",
        "Bits<17> x = 0; x = 17; return x;",
        {"return": ("Bits<17>", "17"), "symbols": {"x": ("Bits<17>", "17")}},
        returns="Bits<17>",
        observe={"return": True, "symbols": ["x"]},
    ),
    case(
        "adv_const_reassignment",
        "function_body",
        "Bits<8> Constant = 1; Constant = 2;",
        {"error": "Cannot assign to a const"},
    ),
    body_return(
        "adv_uninitialized_then_assign", "Bits<8> x; x = 3; return x;", "Bits<8>", ("Bits<8>", "3")
    ),
    case(
        "adv_assign_bool_to_bits",
        "function_body",
        "Bits<8> x = 0; x = true;",
        {"error": "Incompatible type in assignment (Bits<8>, Boolean)"},
    ),
    case(
        "adv_assign_bits_to_bool",
        "function_body",
        "Boolean x = false; x = 1;",
        {"error": "Incompatible type in assignment (Boolean, const known Bits<1>)"},
    ),
    body_return(
        "adv_shadow_inner_scope",
        "Bits<8> x = 1; if (true) { Bits<8> x = 2; } return x;",
        "Bits<8>",
        ("Bits<8>", "1"),
    ),
    case(
        "adv_duplicate_same_scope",
        "function_body",
        "Bits<8> x = 1; Bits<8> x = 2;",
        {"error": "Variable 'x' is already declared in this scope"},
    ),
    body_return(
        "adv_conditional_assignment_true",
        "Bits<8> x = 1; x = 7 if true; return x;",
        "Bits<8>",
        ("Bits<8>", "7"),
    ),
    body_return(
        "adv_conditional_assignment_false",
        "Bits<8> x = 1; x = 7 if false; return x;",
        "Bits<8>",
        ("Bits<8>", "1"),
    ),
    body_return(
        "adv_range_write", "Bits<16> x = 0; x[7:4] = 15; return x;", "Bits<16>", ("Bits<16>", "240")
    ),
    body_return("adv_bit_write", "Bits<8> x = 0; x[3] = 1; return x;", "Bits<8>", ("Bits<8>", "8")),
    case(
        "adv_range_write_bad_order",
        "function_body",
        "Bits<8> x = 0; x[2:5] = 0;",
        {"error": "MSB must be > LSB"},
    ),
    case(
        "adv_bit_write_bad_index",
        "function_body",
        "Bits<8> x = 0; x[8] = 1;",
        {"error": "Array index (8 = 8) out of range (< 8)"},
    ),
    case(
        "adv_truncation_warning_add",
        "expression",
        "4'hf + 4'h1",
        {
            "warnings": "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '4'hf + 4'h1' is truncated from 16 to 0 because the result is only 4 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
            "type": "const known Bits<4>",
            "value": "0",
        },
        observe={"type": True, "value": True},
    ),
    case(
        "adv_truncation_warning_subtract",
        "expression",
        "4'h0 - 4'h1",
        {
            "warnings": "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '4'h0 - 4'h1' is truncated from -1 to 15 because the result is only 4 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
            "type": "const known Bits<4>",
            "value": "15",
        },
        observe={"type": True, "value": True},
    ),
    case(
        "adv_truncation_warning_multiply",
        "expression",
        "4'hf * 4'hf",
        {
            "warnings": "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '4'hf * 4'hf' is truncated from 225 to 1 because the result is only 4 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
            "type": "const known Bits<4>",
            "value": "1",
        },
        observe={"type": True, "value": True},
    ),
    case(
        "adv_truncation_warning_left_shift",
        "expression",
        "4'hf << 2",
        {
            "warnings": "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  The value of '4'hf << 2' is truncated from 60 to 12 because the result is only 4 bits.\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
            "type": "const known Bits<4>",
            "value": "12",
        },
        observe={"type": True, "value": True},
    ),
    case(
        "adv_truncation_warning_unary",
        "expression",
        "-4'sd8",
        {
            "warnings": "In file [EXPRESSION]\nOn line 1\n  A value was truncated\n  -4'sd8 is truncated due to insufficient bit width (from 8 to -8).\n  Perhaps you want to use a widening operator (`+, `-, `*, `<<)?\n",
            "type": "signed const known Bits<4>",
            "value": "-8",
        },
        observe={"type": True, "value": True},
    ),
    case(
        "adv_array_write_0",
        "function_body",
        "Bits<8> ary[12]; ary[0] = 0; return ary[0];",
        {
            "return": ("Bits<8>", "0"),
            "symbols": {
                "ary": (
                    "array of Bits<8>",
                    ["0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0"],
                )
            },
        },
        returns="Bits<8>",
        observe={"return": True, "symbols": ["ary"]},
    ),
    case(
        "adv_array_write_11",
        "function_body",
        "Bits<8> ary[12]; ary[11] = 11; return ary[11];",
        {
            "return": ("Bits<8>", "11"),
            "symbols": {
                "ary": (
                    "array of Bits<8>",
                    ["0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "0", "11"],
                )
            },
        },
        returns="Bits<8>",
        observe={"return": True, "symbols": ["ary"]},
    ),
    case(
        "adv_array_bad_index",
        "function_body",
        "Bits<8> ary[4]; ary[4] = 1;",
        {"error": "Array index (4 = 4) out of range (< 4)"},
    ),
    case(
        "adv_array_bad_index_type",
        "function_body",
        "Bits<8> ary[4]; ary[true] = 1;",
        {"error": "Index must be integral"},
    ),
    case(
        "adv_array_bad_value_type",
        "function_body",
        "Bits<8> ary[4]; ary[0] = true;",
        {"error": "Incompatible type in array assignment"},
    ),
    body_return(
        "adv_nested_array_bit_write",
        "Bits<8> ary[2]; ary[1][3] = 1; return ary[1];",
        "Bits<8>",
        ("Bits<8>", "8"),
    ),
    body_return(
        "adv_nested_array_range_write",
        "Bits<16> ary[2]; ary[1][7:4] = 10; return ary[1];",
        "Bits<16>",
        ("Bits<16>", "160"),
    ),
    body_return(
        "adv_multi_declaration",
        "Bits<8> a, b, c; a = 1; b = 2; c = 3; return a + b + c;",
        "Bits<8>",
        ("Bits<8>", "6"),
    ),
    body_return(
        "adv_if_known_0", "if (true) { return 0; } else { return 1; }", "Bits<8>", ("Bits<8>", "0")
    ),
    body_return(
        "adv_conditional_return_0",
        "return 0 if true; return 1;",
        "Bits<8>",
        ("const known Bits<1>", "0"),
    ),
    body_return(
        "adv_if_known_1", "if (false) { return 1; } else { return 2; }", "Bits<8>", ("Bits<8>", "2")
    ),
    body_return(
        "adv_conditional_return_1",
        "return 1 if true; return 2;",
        "Bits<8>",
        ("const known Bits<1>", "1"),
    ),
    body_return(
        "adv_conditional_return_9",
        "return 9 if true; return 10;",
        "Bits<8>",
        ("const known Bits<4>", "9"),
    ),
    case(
        "adv_if_non_boolean_bits",
        "function_body",
        "if (1) { return 1; }",
        {"error": "'1' is not boolean. Maybe you meant 'if ((1) != 0)'?"},
        returns="Bits<8>",
    ),
    case(
        "adv_if_else_type_mismatch",
        "function_body",
        "if (true) { return 1; } else { return false; }",
        {},
        returns="Bits<8>",
    ),
    case(
        "adv_unknown_conditional_returns",
        "function_body",
        "if (flag) { return 1; } else { return 2; }",
        {"return": ("Bits<8>", "<unknown>"), "return_values": ["1", "2"]},
        setup={"vars": [{"name": "flag", "type": "Boolean"}]},
        returns="Bits<8>",
        observe={"return": True},
    ),
    case(
        "adv_missing_return_path",
        "function_body",
        "if (flag) { return 1; }",
        {"return": ("Bits<8>", "<unknown>"), "return_values": ["1"]},
        setup={"vars": [{"name": "flag", "type": "Boolean"}]},
        returns="Bits<8>",
        observe={"return": True},
    ),
    body_return(
        "adv_else_if_chain",
        "if (false) { return 1; } else if (true) { return 2; } else { return 3; }",
        "Bits<8>",
        ("Bits<8>", "2"),
    ),
    body_return(
        "adv_nested_if_shadow",
        "Bits<8> x = 1; if (true) { Bits<8> y = 2; if (true) { Bits<8> x = y; } } return x;",
        "Bits<8>",
        ("Bits<8>", "1"),
    ),
    body_return(
        "adv_loop_sum_1",
        "Bits<16> sum = 0; for (U32 i = 0; i < 1; i++) { sum = sum + 1; } return sum;",
        "Bits<16>",
        ("Bits<16>", "1"),
    ),
    body_return(
        "adv_loop_sum_2",
        "Bits<16> sum = 0; for (U32 i = 0; i < 2; i++) { sum = sum + 1; } return sum;",
        "Bits<16>",
        ("Bits<16>", "2"),
    ),
    body_return(
        "adv_loop_sum_12",
        "Bits<16> sum = 0; for (U32 i = 0; i < 12; i++) { sum = sum + 1; } return sum;",
        "Bits<16>",
        ("Bits<16>", "12"),
    ),
    case(
        "adv_loop_assignment_update",
        "for_loop",
        "for (U32 i = 0; i < 4; i = i + 1) { Bits<8> x = i; }",
        {"const_eval": True},
        observe={"const_eval": True},
    ),
    case(
        "adv_loop_decrement",
        "for_loop",
        "for (U32 i = 4; i > 0; i--) { Bits<8> x = i; }",
        {"const_eval": True},
        observe={"const_eval": True},
    ),
    case(
        "adv_loop_non_boolean_condition",
        "for_loop",
        "for (U32 i = 0; 4; i++) { Bits<8> x = i; }",
        {},
    ),
    case(
        "adv_loop_mutable_update_upper",
        "for_loop",
        "for (U32 I = 0; I < 4; I = I + step) { I = I + 1; }",
        {"error": "Assignment would make iteration variable non-const"},
        setup={"vars": [{"name": "step", "type": "Bits<4>"}]},
    ),
    case(
        "adv_loop_mutable_body_upper",
        "for_loop",
        "for (U32 I = 0; I < 4; I++) { I = I + step; }",
        {"error": "Assignment would make iteration variable non-const"},
        setup={"vars": [{"name": "step", "type": "Bits<4>"}]},
    ),
    case(
        "adv_loop_mutable_update_lower",
        "for_loop",
        "for (U32 i = 0; i < 4; i = i + step) { i = i + 1; }",
        {},
        setup={"vars": [{"name": "step", "type": "Bits<4>"}]},
    ),
    case(
        "adv_loop_scope_does_not_escape",
        "function_body",
        "for (U32 i = 0; i < 2; i++) { Bits<8> x = i; } return i;",
        {"error": "no symbol named 'i'"},
        returns="Bits<8>",
    ),
    body_return(
        "adv_nested_loops",
        "Bits<8> n = 0; for (U32 i = 0; i < 2; i++) { for (U32 j = 0; j < 3; j++) { n = n + 1; } } return n;",
        "Bits<8>",
        ("Bits<8>", "6"),
    ),
    case(
        "adv_function_arity_valid_0",
        "isa",
        "%version: 1.0\n\nfunction f { returns Bits<8>  description { f } body { return 0; } }\nfunction caller { returns Bits<8> description { caller } body { return f(); } }\n",
        {"functions": [("f", (), "Bits<8>", True), ("caller", (), "Bits<8>", True)]},
        observe={"functions": True},
    ),
    case(
        "adv_function_arity_valid_1",
        "isa",
        "%version: 1.0\n\nfunction f { returns Bits<8> arguments Bits<8> a0 description { f } body { return a0; } }\nfunction caller { returns Bits<8> description { caller } body { return f(0); } }\n",
        {"functions": [("f", ("Bits<8> a0",), "Bits<8>", True), ("caller", (), "Bits<8>", True)]},
        observe={"functions": True},
    ),
    case(
        "adv_function_arity_valid_6",
        "isa",
        "%version: 1.0\n\nfunction f { returns Bits<8> arguments Bits<8> a0, Bits<8> a1, Bits<8> a2, Bits<8> a3, Bits<8> a4, Bits<8> a5 description { f } body { return a0 + a1 + a2 + a3 + a4 + a5; } }\nfunction caller { returns Bits<8> description { caller } body { return f(0, 1, 2, 3, 4, 5); } }\n",
        {
            "functions": [
                (
                    "f",
                    (
                        "Bits<8> a0",
                        "Bits<8> a1",
                        "Bits<8> a2",
                        "Bits<8> a3",
                        "Bits<8> a4",
                        "Bits<8> a5",
                    ),
                    "Bits<8>",
                    True,
                ),
                ("caller", (), "Bits<8>", True),
            ]
        },
        observe={"functions": True},
    ),
    isa_case(
        "adv_function_missing_arg",
        "%version: 1.0\n\nfunction f { arguments Bits<8> a description { f } body { } }\nfunction c { description { c } body { f(); } }\n",
        {"error": "Wrong number of arguments to 'f' function call. Expecting 1, got 0"},
    ),
    isa_case(
        "adv_function_extra_arg",
        "%version: 1.0\n\nfunction f { description { f } body { } }\nfunction c { description { c } body { f(1); } }\n",
        {"error": "Wrong number of arguments to 'f' function call. Expecting 0, got 1"},
    ),
    isa_case(
        "adv_function_unknown_name",
        "%version: 1.0\n\nfunction c { description { c } body { missing(); } }\n",
        {"error": "No symbol missing"},
    ),
    case(
        "adv_builtin_definition",
        "isa",
        "%version: 1.0\n\nbuiltin function ext { returns Bits<8> arguments Bits<8> a description { ext } }\n",
        {"functions": [("ext", ("Bits<8> a",), "Bits<8>", False)]},
        observe={"functions": True},
    ),
    case(
        "adv_generated_definition",
        "isa",
        "%version: 1.0\n\ngenerated function ext { returns Bits<8> arguments Bits<8> a description { ext } }\n",
        {"functions": [("ext", ("Bits<8> a",), "Bits<8>", False)]},
        observe={"functions": True},
    ),
    isa_case(
        "adv_const_arg_literal",
        "%version: 1.0\n\nfunction f { arguments Bits<8> Const description { f } body { } }\nfunction c { description { c } body { f(3); } }\n",
    ),
    isa_case(
        "adv_const_arg_const_var",
        "%version: 1.0\n\nfunction f { arguments Bits<8> Const description { f } body { } }\nfunction c { description { c } body { Bits<8> Value = 3; f(Value); } }\n",
    ),
    isa_case(
        "adv_const_arg_mutable_var",
        "%version: 1.0\n\nfunction f { arguments Bits<8> Const description { f } body { } }\nfunction c { description { c } body { Bits<8> value = 3; f(value); } }\n",
        {"error": "You cannot pass a mutable expression to 'Const' const argument of f"},
    ),
    isa_case(
        "adv_const_arg_mutable_expression",
        "%version: 1.0\n\nfunction f { arguments Bits<8> Const description { f } body { } }\nfunction c { description { c } body { Bits<8> value = 3; f(value + 1); } }\n",
        {"error": "You cannot pass a mutable expression to 'Const' const argument of f"},
    ),
    case(
        "adv_multiple_return_direct",
        "isa",
        "%version: 1.0\n\nfunction pair { returns Bits<8>, Bits<8> description { pair } body { return 1, 2; } }\n",
        {"functions": [("pair", (), "(Bits<8>,Bits<8>)", True)]},
        observe={"functions": True},
    ),
    isa_case(
        "adv_multiple_return_destructure",
        "%version: 1.0\n\nfunction pair { returns Bits<8>, Bits<8> description { pair } body { return 1, 2; } }\nfunction c { returns Bits<8> description { c } body { Bits<8> a, b; (a, b) = pair(); return a + b; } }\n",
    ),
    isa_case(
        "adv_multiple_return_dontcare",
        "%version: 1.0\n\nfunction pair { returns Bits<8>, Bits<8> description { pair } body { return 1, 2; } }\nfunction c { description { c } body { Bits<8> a; (a, -) = pair(); } }\n",
    ),
    isa_case(
        "adv_multiple_return_arity_mismatch",
        "%version: 1.0\n\nfunction pair { returns Bits<8>, Bits<8> description { pair } body { return 1, 2; } }\nfunction c { description { c } body { Bits<8> a; (a, -, -) = pair(); } }\n",
        {"error": "function 'pair' returns 2 arguments, but  3 were specified"},
    ),
    isa_case(
        "adv_return_too_many",
        "%version: 1.0\n\nfunction f { returns Bits<8> description { f } body { return 1, 2; } }\n",
        {
            "error": "Return type ((const known Bits<1>,const known Bits<2>)) not convertible to expected return type (Bits<8>)"
        },
    ),
    isa_case(
        "adv_return_too_few",
        "%version: 1.0\n\nfunction f { returns Bits<8>, Bits<8> description { f } body { return 1; } }\n",
        {
            "error": "Return type (const known Bits<1>) not convertible to expected return type ((Bits<8>,Bits<8>))"
        },
    ),
    case(
        "adv_template_width_function",
        "isa",
        "%version: 1.0\n\nfunction identity { returns Bits<N> arguments Bits<N> value description { identity } body { return value; } }\nfunction caller { returns Bits<4> description { caller } body { return identity(3); } }\n",
        {},
        setup={"vars": [{"name": "N", "type": "const Bits<8>", "value": 4}]},
    ),
    isa_case(
        "adv_struct_write",
        "%version: 1.0\n\nstruct Pair { Bits<8> left; Bits<8> right; }\nfunction f { returns Bits<8> description { f } body { Pair p; p.left = 3; p.right = 4; return p.left + p.right; } }\n",
    ),
    isa_case(
        "adv_struct_bad_field",
        "%version: 1.0\n\nstruct Pair { Bits<8> left; }\nfunction f { description { f } body { Pair p; p.right = 3; } }\n",
        {"error": "right is not a member of struct Pair"},
    ),
    isa_case(
        "adv_struct_bad_field_type",
        "%version: 1.0\n\nstruct Pair { Boolean flag; }\nfunction f { description { f } body { Pair p; p.flag = 1; } }\n",
        {"error": "Incompatible type in assignment (Boolean, const known Bits<1>)"},
    ),
    isa_case(
        "adv_bitfield_write",
        "%version: 1.0\n\nbitfield (16) Fields { HI 15-8 LO 7-0 }\nfunction f { returns Bits<16> description { f } body { Fields x; x.HI = 18; x.LO = 52; return $bits(x); } }\n",
    ),
    isa_case(
        "adv_bitfield_bad_field",
        "%version: 1.0\n\nbitfield (8) Fields { LO 7-0 }\nfunction f { description { f } body { Fields x; x.NOPE = 1; } }\n",
        {"error": "NOPE is not a member of bitfield Fields"},
    ),
    isa_case(
        "adv_bitfield_const_write",
        "%version: 1.0\n\nbitfield (8) Fields { LO 7-0 }\nfunction f { description { f } body { Fields Value; Value.LO = 1; } }\n",
        {"error": "Constants must be initialized at declaration"},
    ),
    isa_case(
        "adv_bitfield_width_split_1",
        "%version: 1.0\n\nbitfield (16) B1 { A 15-1 B 0-0 }\nfunction f1 { description { f } body { B1 x; x.A = 0; x.B = 0; } }\n",
    ),
    isa_case(
        "adv_bitfield_width_split_12",
        "%version: 1.0\n\nbitfield (16) B12 { A 15-12 B 11-0 }\nfunction f12 { description { f } body { B12 x; x.A = 0; x.B = 0; } }\n",
    ),
    case(
        "adv_x_read",
        "function_body",
        "XReg v = X[rs1]; return v;",
        {},
        setup=REGISTER_FILES,
        returns="Bits<64>",
    ),
    case("adv_x_write", "function_body", "X[rd] = value;", {}, setup=REGISTER_FILES),
    case("adv_x_range_write", "function_body", "X[rd][7:0] = 8'hff;", {}, setup=REGISTER_FILES),
    case(
        "adv_f_read",
        "function_body",
        "FReg v = F[rs1]; return v;",
        {},
        setup=REGISTER_FILES,
        returns="Bits<64>",
    ),
    case("adv_f_write", "function_body", "F[rd] = value;", {}, setup=REGISTER_FILES),
    case(
        "adv_regfile_bad_index_type",
        "function_body",
        "X[true] = value;",
        {"error": "Index must be integral"},
        setup=REGISTER_FILES,
    ),
    case(
        "adv_regfile_bad_value_type",
        "function_body",
        "X[rd] = true;",
        {"error": "Incompatible type in array assignment"},
        setup=REGISTER_FILES,
    ),
    case(
        "adv_regfile_read_not_const",
        "expression",
        "X[0]",
        {"const_eval": False, "type": "XReg", "value": "<unknown>"},
        setup=REGISTER_FILES,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_read",
        "expression",
        "CSR[mockcsr]",
        {"const_eval": False, "type": "CSR[mockcsr]", "value": "<unknown>"},
        setup=MOCK_CSR,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_field_ro",
        "expression",
        "CSR[mockcsr].RO",
        {"const_eval": True, "type": "Bits<8>", "value": "5"},
        setup=MOCK_CSR,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_field_rw",
        "expression",
        "CSR[mockcsr].RW",
        {"const_eval": False, "type": "Bits<8>", "value": "<unknown>"},
        setup=MOCK_CSR,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_address",
        "expression",
        "CSR[mockcsr].address()",
        {"const_eval": True, "type": "const known Bits<12>", "value": "768"},
        setup=MOCK_CSR,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_sw_read",
        "expression",
        "CSR[mockcsr].sw_read()",
        {"const_eval": False, "type": "Bits<64>", "value": "<unknown>"},
        setup=MOCK_CSR,
        observe={"type": True, "const_eval": True, "value": True},
    ),
    case(
        "adv_csr_bad_function",
        "expression",
        "CSR[mockcsr].nope()",
        {"error": "'nope' is not a supported CSR function call"},
        setup=MOCK_CSR,
    ),
    case(
        "adv_csr_function_args",
        "expression",
        "CSR[mockcsr].address(1)",
        {"error": "unexpected argument(s)"},
        setup=MOCK_CSR,
    ),
    case(
        "adv_csr_unknown_name",
        "expression",
        "CSR[missing].address()",
        {"error": "CSR 'missing' is not defined"},
        setup=MOCK_CSR,
    ),
    case("adv_csr_field_write", "function_body", "CSR[mockcsr].RW = 3;", {}, setup=MOCK_CSR),
    case("adv_csr_sw_write", "function_body", "CSR[mockcsr].sw_write(64'd3);", {}, setup=MOCK_CSR),
    isa_case(
        "adv_reserved_variable_if",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> if; } }\n",
        {"error": "Cannot use reserved word 'if' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_if",
        "%version: 1.0\n\nfunction if { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'if' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_else",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> else; } }\n",
        {"error": "Cannot use reserved word 'else' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_else",
        "%version: 1.0\n\nfunction else { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'else' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_for",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> for; } }\n",
        {"error": "Cannot use reserved word 'for' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_for",
        "%version: 1.0\n\nfunction for { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'for' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_return",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> return; } }\n",
        {"error": "Cannot use reserved word 'return' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_return",
        "%version: 1.0\n\nfunction return { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'return' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_returns",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> returns; } }\n",
        {"error": "Cannot use reserved word 'returns' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_returns",
        "%version: 1.0\n\nfunction returns { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'returns' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_arguments",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> arguments; } }\n",
        {"error": "Cannot use reserved word 'arguments' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_arguments",
        "%version: 1.0\n\nfunction arguments { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'arguments' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_description",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> description; } }\n",
        {"error": "Cannot use reserved word 'description' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_description",
        "%version: 1.0\n\nfunction description { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'description' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_body",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> body; } }\n",
        {"error": "Cannot use reserved word 'body' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_body",
        "%version: 1.0\n\nfunction body { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'body' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_function",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> function; } }\n",
        {"error": "Cannot use reserved word 'function' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_function",
        "%version: 1.0\n\nfunction function { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'function' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_builtin",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> builtin; } }\n",
        {"error": "Cannot use reserved word 'builtin' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_builtin",
        "%version: 1.0\n\nfunction builtin { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'builtin' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_generated",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> generated; } }\n",
        {"error": "Cannot use reserved word 'generated' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_generated",
        "%version: 1.0\n\nfunction generated { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'generated' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_enum",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> enum; } }\n",
        {"error": "Cannot use reserved word 'enum' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_enum",
        "%version: 1.0\n\nfunction enum { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'enum' as function name"},
    ),
    isa_case(
        "adv_reserved_variable_bitfield",
        "%version: 1.0\n\nfunction ok { description { ok } body { Bits<8> bitfield; } }\n",
        {"error": "Cannot use reserved word 'bitfield' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_bitfield",
        "%version: 1.0\n\nfunction bitfield { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'bitfield' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_XReg",
        "%version: 1.0\n\nfunction XReg { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'XReg' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_Boolean",
        "%version: 1.0\n\nfunction Boolean { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'Boolean' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_String",
        "%version: 1.0\n\nfunction String { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'String' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_U64",
        "%version: 1.0\n\nfunction U64 { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'U64' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_U32",
        "%version: 1.0\n\nfunction U32 { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'U32' as function name"},
    ),
    isa_case(
        "adv_reserved_function_type_Bits",
        "%version: 1.0\n\nfunction Bits { description { bad } body { return; } }\n",
        {"error": "Cannot use reserved word 'Bits' as function name"},
    ),
    isa_case(
        "adv_valid_keyword_substring",
        "%version: 1.0\n\nfunction iffy { description { ok } body { Bits<8> returning = 1; } }\n",
    ),
    case(
        "adv_question_function_name",
        "isa",
        "%version: 1.0\n\nfunction isValid? { returns Boolean description { ok } body { return true; } }\n",
        {"functions": [("isValid?", (), "Boolean", True)]},
        observe={"functions": True},
    ),
    isa_case(
        "adv_reserved_struct_member",
        "%version: 1.0\n\nstruct S { Bits<8> if; }\n",
        {"error": "Cannot use reserved word 'if' as variable name"},
    ),
    isa_case(
        "adv_reserved_function_argument",
        "%version: 1.0\n\nfunction f { arguments Bits<8> if description { f } body { } }\n",
        {"error": "Cannot use reserved word 'if' as variable name"},
    ),
    isa_case(
        "adv_reserved_global",
        "%version: 1.0\n\nBits<8> if;\n",
        {"error": "Cannot use reserved word 'if' as variable name"},
    ),
    isa_case(
        "adv_reserved_loop_variable",
        "%version: 1.0\n\nfunction f { description { f } body { for (U32 if = 0; if < 2; if++) { return; } } }\n",
        {"error": "Cannot use reserved word 'if' as variable name"},
    ),
    isa_case(
        "adv_reserved_enum_member",
        "%version: 1.0\n\nenum E { CSR }\n",
        {"error": "Cannot use reserved word 'CSR' as enum member"},
    ),
    isa_case(
        "adv_reserved_bitfield_field",
        "%version: 1.0\n\nbitfield (8) B { if 7-0 }\n",
        {"error": "Cannot use reserved word 'if' as field name"},
    ),
    isa_case("adv_include_statement", '%version: 1.0\ninclude "other.idl"\n'),
]


@pytest.mark.parametrize(
    ("root", "text", "setup", "return_type", "strict", "observe", "expected"),
    CASES,
)
def test_statement(root, text, setup, return_type, strict, observe, expected, request):
    case = {
        "id": request.node.callspec.id,
        "root": root,
        "text": text,
        "setup": setup,
        "return_type": return_type,
        "strict": strict,
        "observe": observe,
    }
    assert summarize(run_semantic_case(case)) == expected


def test_post_decrement_assignment_rhs_is_rejected():
    with pytest.raises(
        IdlTypeError, match="Post-decrement is not a valid assignment right-hand side"
    ):
        compile_func_body("Bits<8> i = 3; Bits<8> a = 0; a = i--;", make_symtab())


def test_wrong_function_argument_type_has_diagnostic():
    text = (
        "%version: 1.0\n"
        "function f { arguments Boolean a description { f } body { } }\n"
        "function c { description { c } body { f(1); } }\n"
    )
    with pytest.raises(IdlTypeError, match="Wrong type for argument number 1"):
        compile_isa(text, make_symtab())
