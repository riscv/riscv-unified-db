# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""The IDL syntax tree: node classes, ``to_h``/``to_idl`` serialization, and ``from_h``.

Every class that can appear in a parsed IDL syntax tree is defined here, with
``to_h`` (dict serialization), its ``from_h`` counterpart, and ``to_idl``
(re-emit as IDL source, used for round-trip testing).

Design notes
------------
* Every node is an immutable (frozen, ``__slots__``) dataclass. All
  constructor arguments are keyword-only (``kw_only=True``), so subclasses may
  freely add required fields after :class:`Node`'s own defaulted ones.
* ``children`` is always a ``tuple[Node, ...]``; a private, mutable ``_cache``
  dict (excluded from equality/repr) is reserved for later semantic-analysis
  memoization (e.g. a memoized ``type()`` result) -- mutating its *contents*
  does not violate the frozen dataclass, since only attribute *rebinding* is
  blocked.
* ``(start, end)`` is a half-open interval into ``source.text``; ``text``
  defaults to that slice. A handful of leaf classes (:class:`Id`,
  :class:`IntLiteral`, :class:`StringLiteral`, :class:`Comment`,
  :class:`UserTypeName`, :class:`BuiltinVariable`) store an explicit string
  field and override ``text`` to return it instead.
* Two kind strings are shared by two Python classes each:
  ``"stmt"`` (:class:`Statement` / :class:`ReturnStatement`) and
  ``"conditional_stmt"`` (:class:`ConditionalStatement` /
  :class:`ConditionalReturnStatement`); the module-level :func:`from_h`
  disambiguates by inspecting the nested ``"expr"``'s own kind
  (``"return_expr"`` selects the *Return* variant). Likewise
  ``"builtin_type"``/``"bits_type"`` both reconstruct a :class:`BuiltinTypeName`.
* Code that needs "either kind of type name" should annotate with
  ``UserTypeName | BuiltinTypeName``.
* :meth:`IncludeStatement.to_h` returns ``{"kind": "include", "filename": ...}``,
  so :meth:`Isa.to_h` needs no special-casing.
"""

from __future__ import annotations

__lazy_modules__ = [
    "riscv_udb.idl.ast._aggregates",
    "riscv_udb.idl.ast._assignments",
    "riscv_udb.idl.ast._base",
    "riscv_udb.idl.ast._builtins",
    "riscv_udb.idl.ast._csr",
    "riscv_udb.idl.ast._declarations",
    "riscv_udb.idl.ast._functions",
    "riscv_udb.idl.ast._leaves",
    "riscv_udb.idl.ast._operators",
    "riscv_udb.idl.ast._registry",
    "riscv_udb.idl.ast._statements",
    "riscv_udb.idl.ast._toplevel",
    "riscv_udb.idl.errors",
    "riscv_udb.idl.source",
    "riscv_udb.idl.symbols",
    "riscv_udb.idl.types",
]

import operator as operator
import re as re
import warnings as warnings
from collections.abc import Iterable as Iterable
from collections.abc import Mapping as Mapping
from dataclasses import dataclass as dataclass
from dataclasses import field as field
from typing import Any as Any
from typing import ClassVar as ClassVar
from typing import NoReturn as NoReturn

from riscv_udb.idl.ast._aggregates import (
    ArrayLiteral,
    AryElementAccess,
    AryRangeAccess,
    ConcatenationExpression,
    FieldAccessExpression,
    FunctionCallExpression,
    PostDecrementExpression,
    PostIncrementExpression,
    ReplicationExpression,
)
from riscv_udb.idl.ast._assignments import (
    AryElementAssignment,
    AryRangeAssignment,
    CsrFieldAssignment,
    FieldAssignment,
    MultiVariableAssignment,
    PcAssignment,
    VariableAssignment,
)
from riscv_udb.idl.ast._base import RESERVED_WORDS as RESERVED_WORDS
from riscv_udb.idl.ast._base import Node
from riscv_udb.idl.ast._builtins import (
    ArrayIncludes,
    ArraySize,
    BitsCast,
    EnumArrayCast,
    EnumCast,
    EnumElementSize,
    EnumSize,
    ImplicationExpression,
    SignCast,
    WidthReveal,
)
from riscv_udb.idl.ast._csr import (
    CsrFieldReadExpression,
    CsrFunctionCall,
    CsrReadExpression,
    CsrSoftwareWrite,
    CsrWrite,
)
from riscv_udb.idl.ast._declarations import (
    BitfieldDefinition,
    BitfieldFieldDefinition,
    BuiltinEnumDefinition,
    EnumDefinition,
    Global,
    GlobalWithInitialization,
    MultiVariableDeclaration,
    StructDefinition,
    VariableDeclaration,
    VariableDeclarationWithInitialization,
)
from riscv_udb.idl.ast._functions import FunctionBody, FunctionDef
from riscv_udb.idl.ast._leaves import (
    BuiltinTypeName,
    BuiltinVariable,
    Comment,
    DontCareLvalue,
    DontCareReturn,
    EnumRef,
    FalseExpression,
    Id,
    IntLiteral,
    Noop,
    StringLiteral,
    TrueExpression,
    UnknownLiteral,
    UserTypeName,
)
from riscv_udb.idl.ast._operators import (
    BinaryExpression,
    ParenExpression,
    TernaryOperatorExpression,
    UnaryOperatorExpression,
)
from riscv_udb.idl.ast._registry import from_h
from riscv_udb.idl.ast._statements import (
    ConditionalReturnStatement,
    ConditionalStatement,
    ElseIf,
    ForLoop,
    If,
    IfBody,
    ImplicationStatement,
    ReturnExpression,
    ReturnStatement,
    Statement,
)
from riscv_udb.idl.ast._toplevel import (
    ConstraintBody,
    Fetch,
    IncludeStatement,
    Isa,
    ParseTimeDetectedTypeError,
)
from riscv_udb.idl.errors import IdlInternalError as IdlInternalError
from riscv_udb.idl.errors import IdlTypeError as IdlTypeError
from riscv_udb.idl.errors import IdlValueUnknown as IdlValueUnknown
from riscv_udb.idl.source import IdlSource as IdlSource
from riscv_udb.idl.symbols import SymbolTable as SymbolTable
from riscv_udb.idl.symbols import Var as Var
from riscv_udb.idl.types import BITS_UNKNOWN_TYPE as BITS_UNKNOWN_TYPE
from riscv_udb.idl.types import BOOL_TYPE as BOOL_TYPE
from riscv_udb.idl.types import CONST_BOOL_TYPE as CONST_BOOL_TYPE
from riscv_udb.idl.types import POSSIBLY_UNKNOWN_BITS1_TYPE as POSSIBLY_UNKNOWN_BITS1_TYPE
from riscv_udb.idl.types import WIDTH_UNKNOWN as WIDTH_UNKNOWN
from riscv_udb.idl.types import BitfieldType as BitfieldType
from riscv_udb.idl.types import EnumerationType as EnumerationType
from riscv_udb.idl.types import Qualifier as Qualifier
from riscv_udb.idl.types import RegFileElementType as RegFileElementType
from riscv_udb.idl.types import StructType as StructType
from riscv_udb.idl.types import Type as Type
from riscv_udb.idl.types import TypeKind as TypeKind

__all__ = [
    "ArrayIncludes",
    "ArrayLiteral",
    "ArraySize",
    "AryElementAccess",
    "AryElementAssignment",
    "AryRangeAccess",
    "AryRangeAssignment",
    "BinaryExpression",
    "BitfieldDefinition",
    "BitfieldFieldDefinition",
    "BitsCast",
    "BuiltinEnumDefinition",
    "BuiltinTypeName",
    "BuiltinVariable",
    "Comment",
    "ConcatenationExpression",
    "ConditionalReturnStatement",
    "ConditionalStatement",
    "ConstraintBody",
    "CsrFieldAssignment",
    "CsrFieldReadExpression",
    "CsrFunctionCall",
    "CsrReadExpression",
    "CsrSoftwareWrite",
    "CsrWrite",
    "DontCareLvalue",
    "DontCareReturn",
    "ElseIf",
    "EnumArrayCast",
    "EnumCast",
    "EnumDefinition",
    "EnumElementSize",
    "EnumRef",
    "EnumSize",
    "FalseExpression",
    "Fetch",
    "FieldAccessExpression",
    "FieldAssignment",
    "ForLoop",
    "FunctionBody",
    "FunctionCallExpression",
    "FunctionDef",
    "Global",
    "GlobalWithInitialization",
    "Id",
    "If",
    "IfBody",
    "ImplicationExpression",
    "ImplicationStatement",
    "IncludeStatement",
    "IntLiteral",
    "Isa",
    "MultiVariableAssignment",
    "MultiVariableDeclaration",
    "Node",
    "Noop",
    "ParenExpression",
    "ParseTimeDetectedTypeError",
    "PcAssignment",
    "PostDecrementExpression",
    "PostIncrementExpression",
    "ReplicationExpression",
    "ReturnExpression",
    "ReturnStatement",
    "SignCast",
    "Statement",
    "StringLiteral",
    "StructDefinition",
    "TernaryOperatorExpression",
    "TrueExpression",
    "UnaryOperatorExpression",
    "UnknownLiteral",
    "UserTypeName",
    "VariableAssignment",
    "VariableDeclaration",
    "VariableDeclarationWithInitialization",
    "WidthReveal",
    "from_h",
]
