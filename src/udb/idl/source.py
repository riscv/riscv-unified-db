# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The origin of a parsed IDL syntax tree.

This records where a tree came from: the raw text that was parsed, a label
used for diagnostics and ``to_h`` ``"source"`` dictionaries, the 0-based
line/column at which the text starts within some larger enclosing document,
and, optionally, a table mapping each line of ``text`` back to a byte offset
in a *different* underlying file -- used when IDL is embedded inside a
larger file (e.g. a YAML ``operation():`` block) and diagnostics should point
at the enclosing file rather than the extracted IDL snippet.

A single :class:`IdlSource` is shared by every node produced from one parse.
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["IdlSource"]

# Whitespace set for the trailing-whitespace trim in `source_dict`. This is narrower
# than Python's `str.isspace()` (which also matches things like U+2028), so it is
# spelled out explicitly.
_RUBY_WHITESPACE = " \t\r\n\f\v"


@dataclass(frozen=True, slots=True)
class IdlSource:
    """Immutable description of where a parsed IDL tree's text came from.

    Attributes:
        text: The exact string that was parsed (the same string every node's
            ``(start, end)`` interval indexes into).
        label: A logical origin label for diagnostics and ``to_h``'s
            ``source["file"]`` field. It is often a path, but can be any
            opaque id.
        starting_line: 0-based line number, within some larger enclosing
            document, that ``text`` starts at. Added to computed line numbers
            so diagnostics can point at the right place in that document.
        starting_offset: Byte offset, within some larger enclosing document,
            that ``text[0]`` corresponds to. Added to computed character
            offsets when ``line_file_offsets`` is not given.
        line_file_offsets: Optional per-line file-offset table. When set,
            entry ``i`` is the file byte offset of the first character of
            line ``i`` of ``text``; ``to_h``'s ``source`` dict is computed by
            mapping a position in ``text`` to a line/column and then adding
            ``line_file_offsets[line]``. This lets diagnostics for IDL
            embedded in a larger (e.g. YAML) file point at real file offsets
            even though `text` was extracted and possibly reflowed.
        line_start_columns: Optional one-based enclosing-file column for the first
            character of each extracted line. YAML scalars use this to restore
            stripped indentation in diagnostics without changing AST serialization.
    """

    text: str
    label: str
    starting_line: int = 0
    starting_offset: int = 0
    line_file_offsets: tuple[int, ...] | None = None
    line_start_columns: tuple[int, ...] | None = None

    def __post_init__(self) -> None:
        columns = self.line_start_columns
        if columns is not None:
            if not columns or any(
                not isinstance(column, int) or isinstance(column, bool) or column < 1
                for column in columns
            ):
                raise ValueError("line_start_columns must contain positive integer columns")
            object.__setattr__(self, "line_start_columns", tuple(columns))

    def lineno(self, pos: int) -> int:
        """1-based line number of character offset *pos* in ``text``.

        Counts newlines up to (and including) ``pos``, adds one (lines are 1-based), and adds
        ``starting_line``.
        """
        return self.text.count("\n", 0, pos + 1) + 1 + self.starting_line

    def failure_lineno(self, pos: int) -> int:
        """1-based line number of a syntax error at offset *pos*.

        Unlike :meth:`lineno`, this does not count a newline *at* ``pos``.
        """
        return self.text.count("\n", 0, pos) + 1 + self.starting_line

    def column(self, pos: int) -> int:
        """1-based source column, accounting for stripped YAML indentation."""
        line_start = self.text.rfind("\n", 0, pos) + 1
        if self.line_start_columns is None:
            return pos - line_start + 1
        line = self.text.count("\n", 0, pos)
        columns = self.line_start_columns
        start_column = columns[line] if line < len(columns) else columns[-1]
        return start_column + pos - line_start

    def _pos_to_file_offset(self, pos: int) -> int:
        """Map a position in ``text`` to a file byte offset via ``line_file_offsets``.

        Scans from the start
        of ``text`` counting newlines to determine the (0-based) line and
        column of ``pos``, then returns ``line_file_offsets[line] + column``
        (clamping to the last entry if ``text`` has more lines than the
        table).
        """
        lfo = self.line_file_offsets
        assert lfo is not None
        line = self.text.count("\n", 0, pos)
        line_start = self.text.rfind("\n", 0, pos) + 1
        col = pos - line_start
        line_offset = lfo[line] if line < len(lfo) else lfo[-1]
        return line_offset + col

    def source_dict(self, start: int, end: int) -> dict[str, object]:
        """The ``to_h`` ``"source"`` dictionary for the half-open interval ``[start, end)``.

        Two special cases:

        * A zero-size interval (``start == end``) is treated as if it had
          size 1 ending at ``start + 1`` (both with and without
          ``line_file_offsets``).
        * When ``line_file_offsets`` is set, the *end* of the interval is
          walked backwards over trailing whitespace before being mapped to a file offset, so the recorded range ends at
          the last non-whitespace character rather than including trailing
          whitespace that was part of the IDL-string interval only because of
          how the grammar captured it.
        """
        interval_end = start + 1 if end == start else end

        if self.line_file_offsets is not None:
            file_begin = self._pos_to_file_offset(start)
            if end == start:
                last_char = start + 1
            else:
                last_char = interval_end - 1
                while last_char > start and self.text[last_char] in _RUBY_WHITESPACE:
                    last_char -= 1
            file_end = self._pos_to_file_offset(last_char)
        else:
            file_begin = self.starting_offset + start
            file_end = self.starting_offset + interval_end

        return {"file": self.label, "begin": file_begin, "end": file_end}
