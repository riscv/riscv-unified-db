# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from layout_helpers import QC_ROOT, STANDARD_ROOT, generated_files
from ruamel.yaml import YAML

from udb.database.schema import SchemaStore
from udb.errors import AuthoringError, LayoutError
from udb.generators import layouts
from udb.generators.layout_collections import (
    LayoutJob,
    get_layout_collection,
)
from udb.generators.layouts import (
    generate_layouts,
    layout_plan,
    render_job,
)

ROOT = Path(__file__).parents[2]
QC = get_layout_collection("qc_iu")
QC_OUTPUTS = sorted(job.target.name for job in QC.jobs)


def test_original_qc_ruby_authoring_is_retired() -> None:
    assert not (ROOT / QC.source_root / "gen_mcliciX.rb").exists()


def test_qc_plan_owns_every_job_output() -> None:
    plan = layout_plan(ROOT, collections=(QC,))
    assert {path.name for path in plan.owned_paths} == set(QC_OUTPUTS)
    for output in plan.outputs:
        assert output.mode == 0o644
        assert output.dependencies[0].as_posix() == output.owner.removeprefix("layout:")
        assert output.dependencies[1:] == QC.dependencies


@pytest.mark.slow
@pytest.mark.parametrize("name", QC_OUTPUTS)
def test_every_qc_output_matches_tracked_bytes_and_semantics(name: str) -> None:
    job = next(job for job in QC.jobs if job.target.name == name)
    expanded = LayoutJob(QC.source_root / job.source, QC.output_root / job.target, job.values)
    generated = render_job(expanded, ROOT, repository_sources=True).encode()
    assert generated == (ROOT / QC.output_root / job.target).read_bytes()
    semantics = YAML(typ="safe").load(generated)
    assert semantics["$schema"] == "csr_schema.json#"
    assert semantics["kind"] == "csr"
    assert semantics["length"] == 32
    assert semantics["priv_mode"] == "M"
    assert semantics["writable"] is True
    assert semantics["name"] == name.removesuffix(".yaml")
    assert semantics["definedBy"]["allOf"][0] == {"xlen": 32}
    extension = {"name": "Xqciint"}
    if name.startswith(("qc.mclicilvl", "qc.mwp")):
        extension["version"] = ">=0.4"
    assert semantics["definedBy"]["allOf"][1] == {"extension": extension}
    number = job.values["number"]
    if name.startswith("qc.mclicip"):
        base, count, description = 0x7F0, 32, "pending"
    elif name.startswith("qc.mclicie"):
        base, count, description = 0x7F8, 32, "enabled"
    elif name.startswith("qc.mclicilvl"):
        base, count, description = 0xBC0, 8, "level"
    else:
        base = 0x7D0 if name.startswith("qc.mwpstartaddr") else 0x7D4
        count = 1
        description = "Watchpoint start address" if base == 0x7D0 else "Watchpoint end address"
    assert semantics["address"] == base + number
    if count == 1:
        fields = {
            "ADDR": {"type": "RW", "reset_value": 0, "location": "31-0", "description": description}
        }
    else:
        fields = {
            f"IRQ{number * count + field}": {
                "type": "RW",
                "reset_value": 0,
                "location": f"{field * 4 + 3}-{field * 4}" if count == 8 else field,
                "description": f"IRQ{number * count + field} {description}",
            }
            for field in range(count)
        }
    assert semantics["fields"] == fields


@pytest.mark.slow
def test_qc_plan_regenerates_only_owned_files_and_check_never_writes(tmp_path: Path) -> None:
    unowned = tmp_path / QC.output_root / "csr/Xqci/qc.unowned.yaml"
    unowned.parent.mkdir(parents=True)
    unowned.write_bytes(b"unowned\n")
    plan = layout_plan(tmp_path, collections=(QC,), source_root=ROOT)
    assert plan.apply(tmp_path, check=True) == plan.owned_paths
    assert list(tmp_path.rglob("*.yaml")) == [unowned]
    assert plan.apply(tmp_path) == plan.owned_paths
    assert plan.apply(tmp_path, check=True) == ()
    assert unowned.read_bytes() == b"unowned\n"
    for output in plan.outputs:
        assert (tmp_path / output.path).read_bytes() == output.content
        assert (tmp_path / output.path).stat().st_mode & 0o777 == 0o644
    drift = tmp_path / plan.owned_paths[-1]
    drift.chmod(0o644)
    drift.write_bytes(b"drift\n")
    assert plan.apply(tmp_path, check=True) == (plan.owned_paths[-1],)
    assert drift.read_bytes() == b"drift\n"
    assert plan.apply(tmp_path) == (plan.owned_paths[-1],)
    assert plan.apply(tmp_path, check=True) == ()


@pytest.mark.slow
def test_qc_bundled_resources_generate_without_any_repository_source(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    resources = tmp_path / "installed-data"
    for relative in {job.source for job in QC.jobs}:
        destination = resources / QC.source_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / QC.source_root / relative, destination)
    monkeypatch.setattr(layouts, "package_data_root", lambda: resources)
    output_root = tmp_path / "outside-checkout"
    plan = layout_plan(output_root, collections=(QC,))
    assert len(generate_layouts(output_root, collections=(QC,))) == len(QC_OUTPUTS)
    assert generate_layouts(output_root, collections=(QC,), check=True) == ()
    assert len(tuple(resources.rglob("*.layout"))) == 5
    for output in plan.outputs:
        assert (output_root / output.path).read_bytes() == (ROOT / output.path).read_bytes()
    resource = resources / QC.source_root / QC.jobs[0].source
    resource.write_bytes(b"\xff")
    with pytest.raises(LayoutError, match="not valid UTF-8"):
        layout_plan(output_root, collections=(QC,))
    resource.unlink()
    with pytest.raises(LayoutError, match="bundled layout source does not exist"):
        layout_plan(output_root, collections=(QC,))


def test_partial_qc_sources_do_not_mix_with_bundled_resources(tmp_path: Path) -> None:
    source = tmp_path / QC.source_root / QC.jobs[0].source
    source.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / QC.source_root / QC.jobs[0].source, source)
    with pytest.raises(LayoutError, match="repository layout source does not exist"):
        layout_plan(tmp_path, collections=(QC,))
    assert not tuple(tmp_path.rglob("*.yaml"))


@pytest.mark.slow
def test_qc_and_standard_collections_preserve_all_standard_bytes() -> None:
    plan = layout_plan(ROOT, collections=(get_layout_collection("standard"), QC))
    expected = generated_files(STANDARD_ROOT) | generated_files(QC_ROOT)
    assert {output.path for output in plan.outputs} == expected
    assert sorted(plan.owned_paths) == sorted(expected)
    standard = [output for output in plan.outputs if output.path.is_relative_to(STANDARD_ROOT)]
    assert {output.path for output in standard} == generated_files(STANDARD_ROOT)
    assert all(output.content == (ROOT / output.path).read_bytes() for output in standard)


@pytest.mark.slow
def test_qc_tracked_outputs_are_exactly_the_current_layout_plan() -> None:
    assert generate_layouts(ROOT, collections=(QC,), check=True) == ()
    for output in layout_plan(ROOT, collections=(QC,)).outputs:
        assert (ROOT / output.path).read_bytes() == output.content


@pytest.mark.slow
def test_every_qc_output_validates_against_unchanged_current_schema() -> None:
    schemas = SchemaStore(ROOT / "spec/schemas")
    for output in layout_plan(ROOT, collections=(QC,)).outputs:
        schemas.validate(YAML(typ="safe").load(output.content), source=output.path)


def test_duplicate_collections_are_rejected_before_any_writes(tmp_path: Path) -> None:
    with pytest.raises(AuthoringError, match="owned by both"):
        generate_layouts(tmp_path, collections=(QC, QC), source_root=ROOT)
    assert not tuple(tmp_path.rglob("*.yaml"))


def test_qc_sources_cannot_escape_explicit_source_tree(tmp_path: Path) -> None:
    for relative in {job.source for job in QC.jobs}:
        destination = tmp_path / "source" / QC.source_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.symlink_to(ROOT / QC.source_root / relative)
    with pytest.raises(LayoutError, match="escapes source root"):
        layout_plan(tmp_path / "output", collections=(QC,), source_root=tmp_path / "source")
