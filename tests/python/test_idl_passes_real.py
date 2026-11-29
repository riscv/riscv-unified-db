# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import json
from pathlib import Path

import pytest
from idl_passes_helpers import analyze_real_sample

from udb import Configuration, Database
from udb.errors import DataError

ROOT = Path(__file__).parents[2]
DATA_FILE = Path(__file__).parent / "data" / "idl" / "passes.json"
DOCUMENT = json.loads(DATA_FILE.read_text(encoding="utf-8"))
SAMPLES = DOCUMENT["real_samples"]
GOLDEN_DIR = Path(__file__).parent / "data" / "idl" / "passes-real"


def golden_path(config_name: str) -> Path:
    return GOLDEN_DIR / f"{config_name}.json"


@pytest.fixture(scope="module", params=DOCUMENT["configs"])
def configured_architecture(request):
    name = request.param
    configuration = Configuration.from_file(ROOT / "cfgs" / f"{name}.yaml")
    overlays = ()
    if configuration.overlay is not None:
        overlays = (ROOT / "spec" / "custom" / "isa" / configuration.overlay,)
    database = Database.from_path(
        ROOT / "spec" / "std" / "isa",
        schemas_path=ROOT / "spec" / "schemas",
    ).resolve(overlays=overlays)
    architecture = database.configure(configuration)
    return name, architecture


@pytest.mark.slow
def test_real_database_passes_match_golden(configured_architecture, golden):
    """Run ``pytest -m slow --update-goldens`` to rewrite the goldens after a data change."""
    config_name, architecture = configured_architecture
    actual = []
    for sample in SAMPLES:
        try:
            value = analyze_real_sample(architecture, sample)
        except DataError as error:
            actual.append({"id": sample["id"], "ok": False, "error": str(error)})
        else:
            actual.append({"id": sample["id"], "ok": True, "value": value})
    golden(
        golden_path(config_name),
        json.dumps(actual, indent=2, sort_keys=True) + "\n",
    )
