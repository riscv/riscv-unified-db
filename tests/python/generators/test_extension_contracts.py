# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Selection presentation and complete typed encodings."""

from pathlib import Path

import pytest

from riscv_udb import Configuration, Database
from riscv_udb.conditions.expressions import (
    ParameterOperator,
    ParameterTerm,
)
from riscv_udb.database.schema import SchemaStore
from riscv_udb.generators.extension_docs import ExtensionDocumentError
from riscv_udb.generators.extension_docs.model import condition_adoc
from riscv_udb.generators.extension_docs.xqci import xqci_selectors

ROOT = Path(__file__).parents[3]
# The selectors that the original Xqci PDF script used.
XQCI_SCRIPT_SELECTORS = (
    "Xqci@0.13.0",
    "Xqcia@0.7.0",
    "Xqciac@0.3.0",
    "Xqcibi@0.2.0",
    "Xqcibm@0.8.0",
    "Xqcicli@0.3.0",
    "Xqcicm@0.2.0",
    "Xqcics@0.2.0",
    "Xqcicsr@0.4.0",
    "Xqciint@0.10.0",
    "Xqciio@0.1.0",
    "Xqcilb@0.2.0",
    "Xqcili@0.2.0",
    "Xqcilia@0.2.0",
    "Xqcilo@0.3.0",
    "Xqcilsm@0.6.0",
    "Xqcisim@0.2.0",
    "Xqcisls@0.2.0",
    "Xqcisync@0.3.0",
)


@pytest.mark.parametrize(
    "operator,value,expected",
    [
        ("equal", True, "`P` == true"),
        ("notEqual", 0, "`P` != 0"),
        ("lessThan", 2, "`P` < 2"),
        ("greaterThan", 2, "`P` > 2"),
        ("lessThanOrEqual", 2, "`P` <= 2"),
        ("greaterThanOrEqual", 2, "`P` >= 2"),
        ("includes", 32, "32 in `P`"),
        ("oneOf", (32, 64), "`P` in [32, 64]"),
        ("equal", (True, False), "`P` == [true, false]"),
    ],
)
def test_parameter_condition_symbols_match_native(operator, value, expected):
    assert condition_adoc(ParameterTerm("P", ParameterOperator(operator), value)) == expected


@pytest.mark.parametrize(
    "selector,expected",
    [
        ({"index": 2}, "`P[2]` == 3"),
        ({"size": True}, "`P.size` == 3"),
        ({"bit_range": (7, 2)}, "`P[7:2]` == 3"),
    ],
)
def test_parameter_selectors_are_not_silently_discarded(selector, expected):
    assert condition_adoc(ParameterTerm("P", ParameterOperator.EQUAL, 3, **selector)) == expected


def test_xqci_selection_matches_original_script():
    configuration = Configuration.load(
        ROOT / "cfgs/qc_iu.yaml", schema_store=SchemaStore(ROOT / "spec/schemas")
    )
    database = Database.from_path(
        ROOT / "spec/std/isa",
        schemas_path=ROOT / "spec/schemas",
        overlays=(ROOT / "spec/custom/isa" / configuration.overlay,),
    )
    expected = XQCI_SCRIPT_SELECTORS
    assert xqci_selectors(database, "0.13.0") == expected
    assert xqci_selectors(database) == expected
    with pytest.raises(ExtensionDocumentError, match="exact match"):
        xqci_selectors(database, "0.13")


def test_full_config_uses_native_open_instruction_but_closed_csr_and_extension_links():
    from riscv_udb.generators.extension_docs.links import LinkResolver

    configuration = Configuration.load(
        ROOT / "cfgs/mc100-32-full-example.yaml", schema_store=SchemaStore(ROOT / "spec/schemas")
    )
    database = Database.from_path(ROOT / "spec/std/isa", schemas_path=ROOT / "spec/schemas")
    resolver = LinkResolver(database.configure(configuration))
    assert resolver.resolve("`F` `fcsr` `fld` `c.fld` `satp`") == (
        "`F` `fcsr` xref:#udb-insn-fld[`fld`] xref:#udb-insn-c_fld[`c.fld`] `satp`"
    )
