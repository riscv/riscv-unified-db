# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""CSR storage, views, software semantics and dependency-ordered reset."""

from graphlib import TopologicalSorter

from riscv_udb.conditions.expressions import XlenTerm
from riscv_udb.generators.cpp_hart.conditions import condition_cpp
from riscv_udb.generators.cpp_hart.emitter import Emitter
from riscv_udb.generators.cpp_hart.instructions import macros
from riscv_udb.generators.cpp_hart.types import CppGenerationError, literal
from riscv_udb.idl import ast
from riscv_udb.idl.errors import IdlValueUnknown
from riscv_udb.idl.passes import referenced_csrs


def _body_terminates(node):
    """Whether every control-flow path through ``node`` ends in a ``return``.

    Mirrors the pruning pass's private ``_terminates`` helper so the C++
    generator can decide whether a generated function/lambda body already
    guarantees a value-returning exit. When this returns ``False`` the
    caller must append a defensive tail return to avoid emitting a
    "control reaches end of non-void function" warning (or worse, actual
    undefined behavior) in the generated C++.
    """
    if isinstance(node, (ast.ReturnStatement, ast.ReturnExpression)):
        return True
    if isinstance(node, ast.Statement):
        action = node.action
        return isinstance(action, ast.FunctionCallExpression) and action.name == "raise"
    if isinstance(node, (ast.IfBody, ast.FunctionBody)):
        return bool(node.children) and _body_terminates(node.children[-1])
    if isinstance(node, ast.If):
        if isinstance(node.if_cond, ast.TrueExpression):
            return _body_terminates(node.if_body)
        return (
            _body_terminates(node.if_body)
            and all(_body_terminates(branch.body) for branch in node.elseifs)
            and _body_terminates(node.final_else_body)
        )
    return False


def _with_tail_return(body_cpp, body_ast, default_return):
    """Append *default_return* when the pruned IDL body may fall through.

    The generated C++ construct (a ``_sw_read``/lambda returning a value, a
    ``type()`` accessor, etc.) must end in a ``return`` on every path. The
    IDL source typically returns on every branch, but the pruner can leave
    control flow the C++ compiler cannot prove exhaustive (for instance an
    ``if``/``else if`` chain with no final ``else``, or a branch that was
    specialized to a fall-through). Adding the defensive return keeps the
    generated code warning-free without changing observable behavior for
    bodies that already terminate.
    """
    if _body_terminates(body_ast):
        return body_cpp
    return f"{body_cpp}\nreturn {default_return};"


def _body_terminates(node):
    """Whether every control-flow path through ``node`` ends in a ``return``.

    Mirrors the pruning pass's private ``_terminates`` helper so the C++
    generator can decide whether a generated function/lambda body already
    guarantees a value-returning exit. When this returns ``False`` the
    caller must append a defensive tail return to avoid emitting a
    "control reaches end of non-void function" warning (or worse, actual
    undefined behavior) in the generated C++.
    """
    if isinstance(node, (ast.ReturnStatement, ast.ReturnExpression)):
        return True
    if isinstance(node, ast.Statement):
        action = node.action
        return isinstance(action, ast.FunctionCallExpression) and action.name == "raise"
    if isinstance(node, (ast.IfBody, ast.FunctionBody)):
        return bool(node.children) and _body_terminates(node.children[-1])
    if isinstance(node, ast.If):
        if isinstance(node.if_cond, ast.TrueExpression):
            return _body_terminates(node.if_body)
        return (
            _body_terminates(node.if_body)
            and all(_body_terminates(branch.body) for branch in node.elseifs)
            and _body_terminates(node.final_else_body)
        )
    return False


def _with_tail_return(body_cpp, body_ast, default_return):
    """Append *default_return* when the pruned IDL body may fall through.

    The generated C++ construct (a ``_sw_read``/lambda returning a value, a
    ``type()`` accessor, etc.) must end in a ``return`` on every path. The
    IDL source typically returns on every branch, but the pruner can leave
    control flow the C++ compiler cannot prove exhaustive (for instance an
    ``if``/``else if`` chain with no final ``else``, or a branch that was
    specialized to a fall-through). Adding the defensive return keeps the
    generated code warning-free without changing observable behavior for
    bodies that already terminate.
    """
    if _body_terminates(body_ast):
        return body_cpp
    return f"{body_cpp}\nreturn {default_return};"


def _field_dynamic(context, field):
    return context.multi and field.dynamic_location()


def _csr_dynamic(context, csr):
    return context.multi and Emitter._csr_dynamic(csr)


def _reset_order(graph):
    index = 0
    indices = {}
    lowlinks = {}
    stack = []
    active = set()
    components = []

    def visit(node):
        nonlocal index
        indices[node] = lowlinks[node] = index
        index += 1
        stack.append(node)
        active.add(node)
        for dependency in sorted(graph[node]):
            if dependency not in indices:
                visit(dependency)
                lowlinks[node] = min(lowlinks[node], lowlinks[dependency])
            elif dependency in active:
                lowlinks[node] = min(lowlinks[node], indices[dependency])
        if lowlinks[node] == indices[node]:
            component = []
            while True:
                member = stack.pop()
                active.remove(member)
                component.append(member)
                if member == node:
                    break
            components.append(tuple(sorted(component)))

    for node in sorted(graph):
        if node not in indices:
            visit(node)
    owner = {node: component for component in components for node in component}
    component_graph = {
        component: {
            owner[dependency]
            for node in component
            for dependency in graph[node]
            if owner[dependency] != component
        }
        for component in components
    }
    sorter = TopologicalSorter(
        {
            component: tuple(sorted(dependencies))
            for component, dependencies in sorted(component_graph.items())
        }
    )
    sorter.prepare()
    result = []
    while sorter.is_active():
        ready = sorted(sorter.get_ready())
        for component in ready:
            result.extend(component)
        sorter.done(*ready)
    return tuple(result)


def _bases(context, descriptor):
    return tuple(base for base in context.xlens if descriptor.defined_in_base(base))


def _fixed_xlen(context, record, csr):
    """The XLEN that sets the layout of a CSR whose layout does not change with XLEN.

    A configuration can allow both XLENs in some modes while the CSR has a known length: an
    MXLEN-length CSR when MXLEN is fixed, for example. The layout is then the one for that
    length, not the one for the smallest possible XLEN.
    """
    bases = _bases(context, csr)
    if len(bases) > 1 and record.get("length") in ("MXLEN", "SXLEN", "VSXLEN"):
        length = csr.length()
        if length in bases:
            return length
    return bases[0]


def _field_xlen(context, record, csr, field):
    """The XLEN that sets the layout of ``field`` when its location does not change."""
    xlen = _fixed_xlen(context, record, csr)
    return xlen if field.defined_in_base(xlen) else _bases(context, field)[0]


def _branch(bases, code, dynamic, fixed=None):
    if not dynamic:
        return code(bases[0] if fixed is None else fixed)
    return "\n".join(
        f"{'if' if index == 0 else 'else if'} (xlen == {base}_b) {{\n{code(base)}\n}}"
        for index, base in enumerate(bases)
    )


def _location(field, base):
    bits = field.location(base)
    return bits.stop - 1, bits.start, len(bits)


def _field_header(context, record, csr, field):
    name = context.symbol("csr_field", record.name, field.name)
    hart = context.symbol("hart")
    bases = _bases(context, field)
    fixed = _field_xlen(context, record, csr, field)
    width = max(field.width(base) for base in bases)
    dynamic = _field_dynamic(context, field)
    locations = []
    if dynamic:
        for base in bases:
            high, low, _ = _location(field, base)
            locations.append(f"m_location_{base}({high}, {low})")
        location = "xlen == 32_b ? m_location_32 : m_location_64"
        storage = "const CsrFieldLocation m_location_32;\nconst CsrFieldLocation m_location_64;"
    else:
        high, low, _ = _location(field, fixed)
        locations.append(f"m_location({high}, {low})")
        location = "m_location"
        storage = "const CsrFieldLocation m_location;"

    def extract(base):
        _, low, count = _location(field, base)
        return f"return (csr_value & 0x{((1 << count) - 1) << low:x}_b) >> {low}_b;"

    extract_cpp = _branch(bases, extract, context.multi and len(bases) > 1)
    if context.multi and len(bases) > 1:
        # ``_branch`` emits an ``if (xlen == 32_b) {...} else if (xlen == 64_b)
        # {...}`` chain with no terminal ``else``. The C++ compiler cannot see
        # that every path returns, so append a defensive tail return that
        # yields a zero-extended ``PossiblyUnknownBits<MAX_POSSIBLE_XLEN>`` --
        # a legal ``extract`` result that matches the behavior of the single-
        # xlen branches for an all-zero field.
        extract_cpp = f"{extract_cpp}\nreturn PossiblyUnknownBits<MAX_POSSIBLE_XLEN>{{0_b}};"
    write_cpp = _branch(
        bases,
        lambda base: f"m_value = value & 0x{(1 << field.width(base)) - 1:x}_b;",
        dynamic,
        fixed,
    )
    param = "const PossiblyUnknownBits<8>& xlen" if dynamic else ""
    extra = ", xlen" if dynamic else ""
    location_param = "const Bits<8>& xlen" if dynamic else ""
    return f"""
template <SocModel SocType>
class {name} : public CsrFieldBase {{
public:
  using ValueType = PossiblyUnknownBits<{width}>;
  {name}({hart}<SocType>* hart) : m_hart(hart), {", ".join(locations)} {{}}
  const CsrFieldLocation location(const Bits<8>& xlen) const override {{ return {location}; }}
  const CsrFieldLocation _location({location_param}) const {{ return {location}; }}
  void reset() override;
  PossiblyUnknownBits<MAX_POSSIBLE_XLEN> hw_read(const Bits<8>& xlen) const override {{ return m_value; }}
  ValueType _hw_read() const {{ return m_value; }}
  PossiblyUnknownBits<MAX_POSSIBLE_XLEN> extract(const PossiblyUnknownBits<MAX_POSSIBLE_XLEN>& csr_value, const Bits<8>& xlen) const override {{ {extract_cpp} }}
  void hw_write(const PossiblyUnknownBits<MAX_POSSIBLE_XLEN>& value, const Bits<8>& xlen) override {{ _hw_write(value{extra}); }}
  void _hw_write(const ValueType& value{", " + param if param else ""}) {{ {write_cpp} }}
  CsrFieldType type(const Bits<8>& xlen) const override;
private:
  {hart}<SocType>* m_hart;
  {storage}
  ValueType m_value;
}};
"""


def _field_impl(context, record, csr, field):
    name = context.symbol("csr_field", record.name, field.name)
    bases = _bases(context, field)
    data = record["fields"][field.name]

    def access(base):
        if "type" in data:
            return "return CsrFieldType::" + data["type"].replace("-", "") + ";"
        try:
            value = field.type(base)
        except IdlValueUnknown:
            body = context.field_body(record.name, field.name, "type()", base)
            # ``type()`` must yield a ``CsrFieldType`` on every path. Fall back
            # to the most restrictive value if the pruned IDL body cannot be
            # proven exhaustive by the C++ compiler.
            return _with_tail_return(body.cpp(), body.ast, "CsrFieldType::RO")
        return "return CsrFieldType::" + value.replace("-", "") + ";"

    type_cpp = _branch(bases, access, context.multi and len(bases) > 1)
    if context.multi and len(bases) > 1:
        # ``_branch`` emits a chain of ``if (xlen == 32_b) {...} else if ...``
        # with no final else, so the compiler cannot see that every path
        # returns. Guard the function with a defensive tail return.
        type_cpp = f"{type_cpp}\nreturn CsrFieldType::RO;"
    extra = ", m_hart->xlen().to_defined()" if _field_dynamic(context, field) else ""
    try:
        reset = field.reset_value
        reset_cpp = (
            "m_value = ValueType{};"
            if reset in ("UNDEFINED_LEGAL", "UNDEFINED_LEGAL_DETERMINISTIC")
            else f"_hw_write({literal(reset)}{extra});"
        )
    except IdlValueUnknown:
        body = context.field_body(
            record.name, field.name, "reset_value()", _field_xlen(context, record, csr, field)
        )
        width = max(field.width(base) for base in bases)
        reset_body_cpp = _with_tail_return(
            body.cpp(), body.ast, f"PossiblyUnknownBits<{width + 1}>{{}}"
        )
        reset_cpp = (
            f"auto value = [this]() -> PossiblyUnknownBits<{width + 1}> {{\n"
            f"{reset_body_cpp}\n}}();\n_hw_write(value{extra});"
        )
    return f"""
template <SocModel SocType>
CsrFieldType {name}<SocType>::type(const Bits<8>& xlen) const {{ {type_cpp} }}
template <SocModel SocType>
void {name}<SocType>::reset() {{ {reset_cpp} }}
"""


def _views(context, record, csr):
    out = []
    name = context.symbol("csr", record.name) + "View"
    out.append(f"template <unsigned XLEN> class {name};")
    for base in _bases(context, csr):
        length = csr.length(base)
        fields = [field for field in csr.fields if field.defined_in_base(base)]
        init = ", ".join(f"{field.name}(*this)" for field in fields)
        init = ", " + init if init else ""
        members = "\n".join(
            f"BitfieldMember<{length}, {field.location(base).start}, {field.width(base)}> {field.name};"
            for field in fields
        )
        out.append(f"""
template <> class {name}<{base}> : public Bitfield<{length}> {{
public:
  {name}() = default;
  {name}(const PossiblyUnknownBits<{length}>& value) : Bitfield<{length}>(value){init} {{}}
  {members}
}};
""")
    return "\n".join(out)


def _csr_header(context, record, csr, fields):
    name, hart = context.symbol("csr", record.name), context.symbol("hart")
    dynamic = _csr_dynamic(context, csr)
    bases = _bases(context, csr)
    xlen_param = "const Bits<8>& xlen" if dynamic else ""
    extra = ", xlen" if dynamic else ""
    call = "xlen" if dynamic else ""
    width = csr.max_length
    indirect = "indirect_address" in record
    addr_type = "Indirect" if indirect else "Direct"
    address = (
        f"return {record['address']};"
        if not indirect
        else f'throw CsrAddressTypeError("{record.name} is not direct addressible.");'
    )
    indirect_address = (
        f"return {record['indirect_address']};"
        if indirect
        else f'throw CsrAddressTypeError("{record.name} is not indirect.");'
    )
    indirect_slot = (
        f"return {record['indirect_slot']};"
        if indirect
        else f'throw CsrAddressTypeError("{record.name} is not indirect.");'
    )
    address_static = (
        f"static constexpr Bits<12> _address() {{ return {record['address']}_b; }}"
        if "address" in record
        else ""
    )
    declarations, friends, resets, members = [], [], [], []
    for field in fields:
        cls = context.symbol("csr_field", record.name, field.name)
        friends.append(f"friend class {cls}<SocType>;")
        resets.append(f"m_{field.name}.reset();")
        declarations.append(f"{cls}<SocType>& {field.name}() {{ return m_{field.name}; }}")
        members.append(f"{cls}<SocType> m_{field.name};")

    def read(base):
        terms = []
        for field in fields:
            if not field.defined_in_base(base):
                continue
            value = f"m_{field.name}._hw_read()"
            if _field_dynamic(context, field):
                value = f"({value} & 0x{(1 << field.width(base)) - 1:x}_b)"
            terms.append(f"({value}.template widening_sll<{field.location(base).start}>())")
        return "return " + (" | ".join(terms) or "0_b") + ";"

    hw_read_body = _branch(bases, read, dynamic, _fixed_xlen(context, record, csr))
    if dynamic:
        # ``_branch`` emits an ``if (xlen == 32_b) {...} else if (xlen == 64_b)
        # {...}`` chain with no terminal ``else``. Append a defensive tail
        # return of a zero-initialized ``ValueType`` so the inline
        # ``_hw_read`` is value-returning on every path.
        hw_read_body = f"{hw_read_body}\nreturn ValueType{{0_b}};"
    defined = condition_cpp(context.condition(record), context, parent="m_parent")
    return f"""
template <SocModel SocType>
class {name} : public CsrBase {{
  {" ".join(friends)}
public:
  template <unsigned XLEN> using View = {name}View<XLEN>;
  using ValueType = PossiblyUnknownBits<{width}>;
  {name}({hart}<SocType>* parent);
  CsrAddressType address_type() const override {{ return CsrAddressType::{addr_type}; }}
  unsigned address() const override {{ {address} }}
  uint64_t indirect_address() const override {{ {indirect_address} }}
  uint8_t indirect_slot() const override {{ {indirect_slot} }}
  {address_static}
  const std::string name() const override {{ return "{record.name}"; }}
  PrivilegeMode mode() const override {{ return PrivilegeMode::{record.get("priv_mode", "M")}; }}
  bool writable() const override {{ return {str(record.get("writable", True)).lower()}; }}
  bool defined() override {{ return {defined}; }}
  void reset() override {{ if (defined()) {{ {" ".join(resets)} }} }}
  PossiblyUnknownBits<MAX_POSSIBLE_XLEN> hw_read(const Bits<8>& xlen) const override {{ return _hw_read({call}); }}
  ValueType _hw_read({xlen_param}) const {{ {hw_read_body} }}
  PossiblyUnknownBits<MAX_POSSIBLE_XLEN> sw_read(const Bits<8>& xlen) const override {{ return _sw_read({call}); }}
  ValueType _sw_read({xlen_param}) const;
  void hw_write(const PossiblyUnknownBits<MAX_POSSIBLE_XLEN>& value, const Bits<8>& xlen) override {{ _hw_write(value{extra}); }}
  void _hw_write(const ValueType& value{", const PossiblyUnknownBits<8>& xlen" if dynamic else ""});
  bool sw_write(const PossiblyUnknownBits<MAX_POSSIBLE_XLEN>& value, const Bits<8>& xlen) override {{ return _sw_write(value{extra}); }}
  bool _sw_write(const ValueType& value{", " + xlen_param if dynamic else ""});
  bool implemented_without_Q_(const ExtensionName&) const override;
  {" ".join(declarations)}
private:
  {hart}<SocType>* m_parent;
  {" ".join(members)}
}};
"""


def _csr_impl(context, record, csr, fields):
    name, hart = context.symbol("csr", record.name), context.symbol("hart")
    scope = name + "<SocType>"
    dynamic = _csr_dynamic(context, csr)
    bases = _bases(context, csr)
    xlen_param = "const Bits<8>& xlen" if dynamic else ""
    init = ", ".join(["m_parent(parent)", *(f"m_{field.name}(parent)" for field in fields)])
    hw_read_call = "return _hw_read(" + ("xlen" if dynamic else "") + ");"

    def read(base):
        if "sw_read()" in record:
            body = context.csr_body(record.name, base)
            # If the IDL ``sw_read()`` body can fall through after pruning,
            # fall back to the raw hardware value so the C++ ``_sw_read``
            # always returns a defined ``ValueType``.
            return _with_tail_return(body.cpp(), body.ast, f"_hw_read({'xlen' if dynamic else ''})")
        return hw_read_call

    def hw_write(base):
        out = []
        for field in fields:
            if field.defined_in_base(base):
                high, low, _ = _location(field, base)
                extra = ", xlen" if _field_dynamic(context, field) else ""
                out.append(
                    f"m_{field.name}._hw_write(value.template extract<{high}, {low}>(){extra});"
                )
        return "\n".join(out)

    def sw_write(base):
        out = [f"View<{base}> csr_value(value);"]
        for field in fields:
            if not field.defined_in_base(base):
                continue
            extra = ", xlen" if _field_dynamic(context, field) else ""
            if "sw_write(csr_value)" in record["fields"][field.name]:
                body = context.field_body(record.name, field.name, "sw_write(csr_value)", base)
                # The lambda has a non-void return type (``PossiblyUnknownBits<N>``);
                # pruning can leave branches that the C++ compiler cannot
                # prove exhaustive, so fall back to the current field value
                # (an "unchanged" write) when control reaches the end.
                lambda_body = _with_tail_return(
                    body.cpp(),
                    body.ast,
                    f"PossiblyUnknownBits<{field.width(base)}>(csr_value.{field.name})",
                )
                out.append(
                    f"{{ auto wr_val = [this, &csr_value = std::as_const(csr_value)]() -> PossiblyUnknownBits<{field.width(base)}> {{\n{lambda_body}\n}}(); m_{field.name}._hw_write(wr_val{extra}); }}"
                )
            else:
                out.append(f"m_{field.name}._hw_write(csr_value.{field.name}{extra});")
        return "\n".join(out)

    # ``_sw_read`` returns ``ValueType`` on every path. ``_branch`` for
    # multi-xlen CSRs emits an ``if (xlen == 32_b) {...} else if (xlen == 64_b)
    # {...}`` chain the compiler cannot prove exhaustive, so append a
    # defensive fallback that delegates to ``_hw_read``.
    fixed = _fixed_xlen(context, record, csr)
    sw_read_body = _branch(bases, read, dynamic, fixed)
    if dynamic:
        sw_read_body = f"{sw_read_body}\n{hw_read_call}"
    return f"""
template <SocModel SocType>
{scope}::{name}({hart}<SocType>* parent) : CsrBase(), {init} {{}}
template <SocModel SocType>
typename {scope}::ValueType {scope}::_sw_read({xlen_param}) const {{ {sw_read_body} }}
template <SocModel SocType>
void {scope}::_hw_write(const ValueType& value{", const PossiblyUnknownBits<8>& xlen" if dynamic else ""}) {{ {_branch(bases, hw_write, dynamic, fixed)} }}
template <SocModel SocType>
bool {scope}::_sw_write(const ValueType& value{", " + xlen_param if dynamic else ""}) {{ {_branch(bases, sw_write, dynamic, fixed)} return true; }}
template <SocModel SocType>
bool {scope}::implemented_without_Q_(const ExtensionName& ext) const {{ return true; }}
"""


def csr_headers(context, *, progress=None):
    header = [
        '#pragma once\n#include "udb/util.hpp"\n#include "udb/bits.hpp"\n#include "udb/bitfield.hpp"\n#include "udb/csr.hpp"\n#include "udb/cpp_exceptions.hpp"\n#include "udb/version.hpp"\nnamespace udb {',
        f"template <SocModel SocType> class {context.symbol('hart')};",
    ]
    impl = [
        f'#pragma once\n#include "udb/cfgs/{context.name}/structs.hxx"\n#include "udb/cfgs/{context.name}/params.hxx"\nusing namespace std::literals;\nnamespace udb {{'
    ]
    total = len(context.csrs)
    for index, (record, csr) in enumerate(context.csrs, 1):
        if progress is not None:
            progress("csr_headers", index, total)
        fields = context.fields(record, csr)
        header += [_field_header(context, record, csr, field) for field in fields]
        header += [_views(context, record, csr), _csr_header(context, record, csr, fields)]
        macro, undef = macros(context, parent="m_hart", hart=True)
        impl += [macro, *(_field_impl(context, record, csr, field) for field in fields), undef]
        macro, undef = macros(context, parent="m_parent", hart=True)
        impl += [macro, _csr_impl(context, record, csr, fields), undef]
    header += [
        "}",
        f'#include "udb/cfgs/{context.name}/hart.hxx"\n#include "udb/inst.hpp"\n#include "udb/cfgs/{context.name}/csrs_impl.hxx"',
    ]
    impl.append("}")
    return "\n".join(header) + "\n", "\n".join(impl) + "\n"


def _mentions_xlen(condition):
    if isinstance(condition, XlenTerm):
        return True
    children = getattr(condition, "children", ())
    child = getattr(condition, "child", None)
    if child is not None:
        children = (*children, child)
    return any(_mentions_xlen(child) for child in children)


def csr_container(context):
    graph = {}
    members = []
    initializers = []
    name = context.symbol("csr_container")
    for record, csr in context.csrs:
        deps = set()
        fields = context.fields(record, csr)
        if _mentions_xlen(context.condition(record)) or any(
            _field_dynamic(context, field) for field in fields
        ):
            deps.update(("misa", "mstatus"))
        for field in fields:
            if "reset_value()" in record["fields"][field.name]:
                body = context.field_body(
                    record.name,
                    field.name,
                    "reset_value()",
                    _field_xlen(context, record, csr, field),
                )
                deps.update(referenced_csrs(body.ast))
        deps.discard(record.name)
        graph[record.name] = deps
        member = record.name.replace(".", "_")
        members.append(f"{context.symbol('csr', record.name)}<SocType> {member};")
        initializers.append(f"{member}(parent)")
    missing = {dep for deps in graph.values() for dep in deps if dep not in graph}
    if missing:
        raise CppGenerationError(f"CSR reset references unavailable CSRs: {sorted(missing)}")
    reset_order = _reset_order(graph)
    reset = "\n".join(f"{csr.replace('.', '_')}.reset();" for csr in reset_order)
    return f"""#pragma once
#include "udb/cfgs/{context.name}/csrs.hxx"
namespace udb {{
template <SocModel SocType> class {context.symbol("hart")};
template <SocModel SocType> struct {name} {{
  {" ".join(members)}
  {name}({context.symbol("hart")}<SocType>* parent){" : " + ", ".join(initializers) if initializers else ""} {{}}
  void reset() {{ {reset} }}
}};
}}
"""
