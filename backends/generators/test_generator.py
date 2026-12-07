"""Unit tests for the shared instruction loader in generator.py."""

from c_header.generate_encoding import calculate_mask
from generator import load_instructions, parse_match

# andn written with the type/subtype schema: a 'format' field and no 'encoding' field
FORMAT_ONLY_INSTRUCTION = """\
kind: instruction
name: andn
definedBy: Zbb
format:
  opcodes:
    funct7:
      display_name: ANDN
      location: 31-25
      value: 0b0100000
    funct3:
      display_name: ANDN
      location: 14-12
      value: 0b111
    opcode:
      display_name: OP
      location: 6-0
      value: 0b0110011
  variables:
    xs2:
      location: 24-20
    xs1:
      location: 19-15
    xd:
      location: 11-7
"""


def test_format_only_instruction_is_loaded(tmp_path):
    (tmp_path / "andn.yaml").write_text(FORMAT_ONLY_INSTRUCTION, encoding="utf-8")

    instructions = load_instructions(str(tmp_path), [], include_all=True, target_arch="BOTH")

    assert "andn" in instructions
    match = instructions["andn"]["match"]
    assert match == "0100000----------111-----0110011"
    assert parse_match(match) == 0x40007033
    assert calculate_mask(match) == 0xFE00707F
