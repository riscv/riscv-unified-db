# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Privilege-mode behavior of the real ``sret`` operation on a hart with H."""

import copy
from dataclasses import dataclass, field
from pathlib import Path

import pytest

from riscv_udb import Configuration, Database

ROOT = Path(__file__).resolve().parents[3]


class _Raised(Exception):
    pass


@dataclass
class _Hart:
    """Steps through a compiled operation. CSR writes cannot run in the IDL evaluator."""

    mode: str
    csrs: dict[str, dict[str, int]]
    pc: str | None = None
    variables: dict[str, object] = field(default_factory=dict)
    # CSR state seen by each set_mode() call, which re-evaluates pending interrupts
    at_set_mode: list[dict[str, dict[str, int]]] = field(default_factory=list)

    def call(self, name, args):
        match name:
            case "implemented?":
                return args[0] == "H"
            case "mode":
                return self.mode
            case "virtual_mode?":
                return self.mode in {"VS", "VU"}
            case "set_mode":
                self.mode = args[0]
                self.at_set_mode.append(copy.deepcopy(self.csrs))
                return None
            case "raise":
                raise _Raised(args[0])
        raise AssertionError(f"unexpected call to {name}")

    def run(self, node):
        match node.kind:
            case "function_body" | "if_body":
                for statement in node.stmts:
                    self.run(statement)
            case "stmt":
                self.run(node.action)
            case "if_stmt":
                branches = [(node.children[0], node.if_body)]
                branches += [(branch.condition, branch.children[1]) for branch in node.elseifs]
                for condition, body in branches:
                    if self.run(condition):
                        return self.run(body)
                self.run(node.final_else_body)
            case "csr_field_assignment":
                target = node.csr_field
                self.csrs[target.csr_name()][target.field_name] = self.run(node.write_value)
            case "pc_assignment":
                self.pc = self.run(node.rhs)
            case "var_decl_init":
                self.variables[node.lhs.name] = self.run(node.rhs)
            case "funcall_expr":
                return self.call(node.name, [self.run(arg) for arg in node.args])
            case "csr_funcall_expr":
                assert node.function_name == "sw_read"
                return node.children[0].csr_name
            case "csr_field_read_expr":
                return self.csrs[node.csr_name()][node.field_name]
            case "ternary_operator_expr":
                condition, if_true, if_false = node.children
                return self.run(if_true if self.run(condition) else if_false)
            case "binary_operator_expr":
                lhs, rhs = self.run(node.lhs), self.run(node.rhs)
                return {"==": lhs == rhs, "&&": lhs and rhs, "||": lhs or rhs}[node.op]
            case "unary_operator_expr":
                assert node.op == "!"
                return not self.run(node.children[0])
            case "paren_expr":
                return self.run(node.children[0])
            case "enum_reference_expr":
                return node.member_name
            case "bits_literal":
                return node.value(None)
            case "id":
                return self.variables[node.name]
            case "builtin_var_expr":
                return node.name
            case _:
                raise AssertionError(f"unexpected {node.kind}: {node.to_idl()}")
        return None


@pytest.fixture(scope="module", params=(32, 64), ids=("rv32", "rv64"))
def sret(request):
    architecture = Database.bundled().configure(
        Configuration.load(ROOT / "cfgs" / f"rv{request.param}.yaml")
    )
    return architecture.instruction_operation("sret", effective_xlen=request.param).ast


def _hart(mode, *, spp=0, spv=0, tsr=0, vtsr=0, spie=1):
    """A hart whose HS-level and VS-level ``SPP``/``SPIE`` differ, so mixing them up is visible."""
    virtual = mode in {"VS", "VU"}
    active = {"SPP": spp, "SPIE": spie, "SIE": 1 - spie}
    other = {"SPP": 1 - spp, "SPIE": 1 - spie, "SIE": spie}
    return _Hart(
        mode,
        {
            "mstatus": {**(other if virtual else active), "TSR": tsr},
            "vsstatus": active if virtual else other,
            "hstatus": {"SPV": spv, "VTSR": vtsr},
        },
    )


@pytest.mark.parametrize("tsr", (0, 1))
@pytest.mark.parametrize("spie", (0, 1))
@pytest.mark.parametrize(("spp", "new_mode"), ((0, "VU"), (1, "VS")))
def test_sret_in_vs_mode_returns_to_vsstatus_spp(sret, spp, new_mode, spie, tsr):
    hart = _hart("VS", spp=spp, spie=spie, tsr=tsr)
    before = copy.deepcopy(hart.csrs)
    hart.run(sret)
    assert (hart.mode, hart.pc) == (new_mode, "vsepc")
    assert hart.csrs == {**before, "vsstatus": {"SPP": 0, "SIE": spie, "SPIE": 1}}
    # set_mode() must see the restored vsstatus.SIE
    assert hart.at_set_mode == [hart.csrs]


@pytest.mark.parametrize("mode", ("M", "S"))
@pytest.mark.parametrize(
    ("spv", "spp", "new_mode"), ((0, 0, "U"), (0, 1, "S"), (1, 0, "VU"), (1, 1, "VS"))
)
def test_sret_outside_vs_mode_returns_to_spv_and_spp(sret, mode, spv, spp, new_mode):
    hart = _hart(mode, spv=spv, spp=spp)
    before = copy.deepcopy(hart.csrs)
    hart.run(sret)
    assert (hart.mode, hart.pc) == (new_mode, "sepc")
    assert hart.csrs == {
        "mstatus": {"SPP": 0, "SIE": 1, "SPIE": 1, "TSR": 0},
        "vsstatus": before["vsstatus"],
        "hstatus": {"SPV": 0, "VTSR": 0},
    }


@pytest.mark.parametrize("tsr", (0, 1))
@pytest.mark.parametrize("vtsr", (0, 1))
@pytest.mark.parametrize("mode", ("M", "S", "U", "VS", "VU"))
def test_sret_access_checks(sret, mode, tsr, vtsr):
    traps = {
        "U": "IllegalInstruction",
        "S": "IllegalInstruction" if tsr else None,
        "VS": "VirtualInstruction" if vtsr else None,
        "VU": "VirtualInstruction",
    }
    hart = _hart(mode, tsr=tsr, vtsr=vtsr)
    before = copy.deepcopy(hart.csrs)
    expected = traps.get(mode)
    if expected is None:
        hart.run(sret)
    else:
        with pytest.raises(_Raised, match=expected):
            hart.run(sret)
        assert (hart.mode, hart.pc, hart.csrs) == (mode, None, before)
