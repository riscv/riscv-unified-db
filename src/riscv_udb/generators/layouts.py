# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Repository authoring support for layout-derived architecture files.

The layouts use the template language in :mod:`riscv_udb.generators.templates`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from importlib import metadata
from pathlib import Path, PurePosixPath
from typing import Any

from riscv_udb.errors import LayoutError
from riscv_udb.generators.files import AuthoringPlan, GeneratedFile
from riscv_udb.generators.layout_collections import (
    LayoutCollection,
    LayoutJob,
    _relative_path,
    get_layout_collection,
)
from riscv_udb.generators.templates import parse, render
from riscv_udb.progress import ProgressCallback, report_progress
from riscv_udb.resources import package_data_root


def _recipe_values(source: Path, supplied: Mapping[str, object]) -> dict[str, object]:
    values = dict(supplied)
    size = values.get("size")
    aq = values.get("aq")
    rl = values.get("rl")
    if size is not None:
        if source.name == "lSIZE.AQRL.layout":
            aq = values["aq"] = True
        elif source.name == "sSIZE.AQRL.layout":
            rl = values["rl"] = True
        if type(aq) is not bool or type(rl) is not bool:
            raise LayoutError(f"{source}: 'aq' and 'rl' must be booleans")
        common_sizes = {
            "b": {"name": "byte", "long_name_suffix": "Byte", "bits": 8, "funct3": "000"},
            "h": {"name": "halfword", "long_name_suffix": "Halfword", "bits": 16, "funct3": "001"},
            "w": {"name": "word", "long_name_suffix": "Word", "bits": 32, "funct3": "010"},
            "d": {
                "name": "doubleword",
                "long_name_suffix": "Doubleword",
                "bits": 64,
                "funct3": "011",
            },
            "q": {"name": "quadword", "long_name_suffix": "Quadword", "bits": 128, "funct3": "100"},
        }
        if size not in common_sizes:
            raise LayoutError(f"{source}: unsupported size {size!r}")
        allowed_sizes = (
            {"b", "h", "w", "d", "q"}
            if source.name == "amocas.SIZE.AQRL.layout"
            else {"w", "d"}
            if source.name in {"lr.SIZE.AQRL.layout", "sc.SIZE.AQRL.layout"}
            else {"b", "h", "w", "d"}
        )
        if size not in allowed_sizes:
            raise LayoutError(f"{source}: size {size!r} is not valid for this layout")
        current = dict(common_sizes[str(size)])
        if source.name == "sc.SIZE.AQRL.layout":
            current["long_name_suffix"] = str(current["long_name_suffix"]).lower()
        current.update(
            operation_bits=str(current["bits"]),
            align_bits=str(current["bits"]),
            load_reserved_bits=str(current["bits"]),
            aq_not="0" if aq else "1",
            rl_not="0" if rl else "1",
            extension="Zabha" if size in {"b", "h"} else "Zacas",
        )
        values["current_size"] = current
        values["aq_rl_suffix"] = ".aqrl" if aq and rl else ".aq" if aq else ".rl" if rl else ""
        values["aq_bit"] = "1" if aq else "0"
        values["rl_bit"] = "1" if rl else "0"
        values["aq_bit_val"] = "1'b1" if aq else "1'b0"
        values["rl_bit_val"] = "1'b1" if rl else "1'b0"
        values["aq_bool"] = "1'b1" if aq else "1'b0"
        values["rl_bool"] = "1'b1" if rl else "1'b0"
        values["alignment_bytes"] = int(current["bits"]) // 8
        values["acquire_suffix"] = " Acquire" if aq else ""
        values["release_suffix"] = " Release" if rl else ""
        values["store_slice"] = "" if size == "d" else f"[{int(current['bits']) - 1}:0]"
        values["ordering_parenthetical"] = (
            " (acquire-release)"
            if aq and rl
            else " (acquire)"
            if aq
            else " (release)"
            if rl
            else ""
        )
        values["ordering_description"] = (
            " with acquire and release ordering"
            if aq and rl
            else " with acquire ordering"
            if aq
            else " with release ordering"
            if rl
            else ""
        )
        values["load_result_description"] = (
            "sign-extended value" if size in {"b", "h", "w"} else "loaded value"
        )
        values["operand_description"] = (
            f"least-significant {current['name']} of register"
            if size in {"b", "h", "w"}
            else "value of register"
        )
        values["amo_extension"] = "Zabha" if size in {"b", "h"} else "Zaamo"
        values["sign_extend_prefix"] = "sext(" if size in {"b", "h", "w"} else ""
        values["value_slice"] = f"[{int(current['bits']) - 1}:0]" if size in {"b", "h", "w"} else ""
        values["sign_extend_suffix"] = f", {current['bits']})" if size in {"b", "h", "w"} else ""
    if "pmpaddr_num" in values:
        number = int(values["pmpaddr_num"])
        if number not in range(64):
            raise LayoutError(f"{source}: pmpaddr_num must be between 0 and 63")
        values["pmpcfg_num_32"] = number // 4
        values["pmpcfg_num_64"] = (number // 8) * 2
        values["address"] = f"{0x3B0 + number:X}"
        values["pmp_presence"] = "greaterThan: 0" if number < 16 else "greaterThan: 16"
    if "pmpcfg_num" in values:
        number = int(values["pmpcfg_num"])
        if number not in range(16):
            raise LayoutError(f"{source}: pmpcfg_num must be between 0 and 15")
        values["address"] = f"{0x3A0 + number:X}"
        values["pmpcfg_is_odd"] = number % 2 == 1
        values["pmpcfg_name"] = f"pmpcfg{number}"
        values["pmp_presence"] = "greaterThan: 0" if number < 4 else "greaterThan: 16"
        values["pmpcfg_fields"] = tuple(range(4 if number % 2 else 8))
    if "hpm_num" in values:
        number = int(values["hpm_num"])
        if number not in range(3, 32):
            raise LayoutError(f"{source}: hpm_num must be between 3 and 31")
        values["hpm_parameter_name"] = f"HPM_COUNTER{number}_WIDTH"
        values["mhpmcounter_name"] = (
            f"mhpmcounter{number}{'h' if source.name.endswith('Nh.layout') else ''}"
        )
        values["mhpmevent_name"] = (
            f"mhpmevent{number}{'h' if source.name.endswith('Nh.layout') else ''}"
        )
        address_bases = {
            "hpmcounterN.layout": (0xC00, ""),
            "hpmcounterNh.layout": (0xC80, ""),
            "mhpmcounterN.layout": (0xB00, "0x"),
            "mhpmcounterNh.layout": (0xB80, "0x"),
            "mhpmeventN.layout": (0x320, "0x"),
            "mhpmeventNh.layout": (0x720, ""),
        }
        if source.name in address_bases:
            base, prefix = address_bases[source.name]
            values["address"] = f"{prefix}{base + number:X}"
        if source.name.startswith("mhpm"):
            values["indirect_address"] = f"0x{0x40 + number:X}"
    if "n" in values:
        number = int(values["n"])
        if source.name == "mop.r.N.layout":
            if number not in range(32):
                raise LayoutError(f"{source}: n must be between 0 and 31")
            values["match"] = (
                f"1{number >> 4 & 1}00{number >> 3 & 1}{number >> 2 & 1}0111"
                f"{number >> 1 & 1}{number & 1}-----100-----1110011"
            )
        elif source.name == "mop.rr.N.layout":
            if number not in range(8):
                raise LayoutError(f"{source}: n must be between 0 and 7")
            values["match"] = (
                f"1{number >> 2 & 1}00{number >> 1 & 1}{number & 1}1----------100-----1110011"
            )
        elif source.name == "c.mop.N.layout":
            if number not in range(1, 16, 2):
                raise LayoutError(f"{source}: n must be odd and between 1 and 15")
            index = (number - 1) // 2
            values["match"] = f"01100{index >> 2 & 1}{index >> 1 & 1}{index & 1}10000001"
    values["hpm_numbers"] = tuple(range(3, 32))
    return values


def render_layout(source: Path, values: Mapping[str, object]) -> str:
    """Render one layout using its typed recipe values."""

    template = _read_layout_text(source, source)
    return _render_template(template, source, values)


def _render_template(template: str, source: Path, values: Mapping[str, object]) -> str:
    return render(parse(template, source), _recipe_values(source, values), source)


def _with_source_warning(rendered: str, source: PurePosixPath) -> str:
    first_line, separator, remainder = rendered.partition("\n")
    if not separator:
        raise LayoutError(f"{source}: generated output must contain a newline")
    return f"{first_line}\n\n# WARNING: This file is auto-generated from {source}\n\n{remainder}"


def iter_layout_jobs(
    root: Path, *, collections: Sequence[LayoutCollection] | None = None
) -> tuple[LayoutJob, ...]:
    """Return deterministic jobs; omitted collections retain the standard recipe set."""

    del root
    if collections is not None:
        collections = tuple(collections)
        if not collections or any(not isinstance(item, LayoutCollection) for item in collections):
            raise LayoutError("layout job selection requires at least one LayoutCollection")
        return tuple(
            LayoutJob(
                collection.source_root / job.source,
                collection.output_root / job.target,
                job.values,
            )
            for collection in collections
            for job in collection.jobs
        )
    jobs: list[LayoutJob] = []

    def add(source: str, target: str, **values: object) -> None:
        jobs.append(
            LayoutJob(
                PurePosixPath("spec/std/isa") / source,
                PurePosixPath("spec/std/isa") / target,
                values,
            )
        )

    for number in range(3, 32):
        for stem in ("mhpmcounter", "mhpmevent", "hpmcounter"):
            add(f"csr/Zihpm/{stem}N.layout", f"csr/Zihpm/{stem}{number}.yaml", hpm_num=number)
            add(f"csr/Zihpm/{stem}Nh.layout", f"csr/Zihpm/{stem}{number}h.yaml", hpm_num=number)
        add(
            "param/HPM_COUNTERN_WIDTH.layout",
            f"param/HPM_COUNTER{number}_WIDTH.yaml",
            hpm_num=number,
        )
    for number in range(64):
        add("csr/I/pmpaddrN.layout", f"csr/I/pmpaddr{number}.yaml", pmpaddr_num=number)
    for number in range(16):
        add("csr/I/pmpcfgN.layout", f"csr/I/pmpcfg{number}.yaml", pmpcfg_num=number)
    for path in (
        "csr/I/mcounteren",
        "csr/S/scounteren",
        "csr/Sscofpmf/scountovf",
        "csr/H/hcounteren",
        "csr/Zicntr/mcountinhibit",
        "csr/Smcdeleg/scountinhibit",
    ):
        add(f"{path}.layout", f"{path}.yaml")

    variants = (
        ("", False, False),
        (".aq", True, False),
        (".rl", False, True),
        (".aqrl", True, True),
    )
    for operation in (
        "amoadd",
        "amoand",
        "amomax",
        "amomaxu",
        "amomin",
        "amominu",
        "amoor",
        "amoswap",
        "amoxor",
    ):
        for size in ("b", "h", "w", "d"):
            directory = "Zabha" if size in {"b", "h"} else "Zaamo"
            for suffix, aq, rl in variants:
                add(
                    f"inst/Zaamo/{operation}.SIZE.AQRL.layout",
                    f"inst/{directory}/{operation}.{size}{suffix}.yaml",
                    size=size,
                    aq=aq,
                    rl=rl,
                )
    for size in ("b", "h", "w", "d", "q"):
        directory = "Zacas" if size in {"w", "d", "q"} else "Zabha"
        for suffix, aq, rl in variants:
            add(
                "inst/Zacas/amocas.SIZE.AQRL.layout",
                f"inst/{directory}/amocas.{size}{suffix}.yaml",
                size=size,
                aq=aq,
                rl=rl,
            )
    for operation in ("lr", "sc"):
        for size in ("w", "d"):
            for suffix, aq, rl in variants:
                add(
                    f"inst/Zalrsc/{operation}.SIZE.AQRL.layout",
                    f"inst/Zalrsc/{operation}.{size}{suffix}.yaml",
                    size=size,
                    aq=aq,
                    rl=rl,
                )
    for size in ("b", "h", "w", "d"):
        for suffix, rl in ((".aq", False), (".aqrl", True)):
            add(
                "inst/Zalasr/lSIZE.AQRL.layout",
                f"inst/Zalasr/l{size}{suffix}.yaml",
                size=size,
                rl=rl,
            )
        for suffix, aq in ((".rl", False), (".aqrl", True)):
            add(
                "inst/Zalasr/sSIZE.AQRL.layout",
                f"inst/Zalasr/s{size}{suffix}.yaml",
                size=size,
                aq=aq,
            )
    for number in range(32):
        add("inst/Zimop/mop.r.N.layout", f"inst/Zimop/mop.r.{number}.yaml", n=number)
    for number in range(8):
        add("inst/Zimop/mop.rr.N.layout", f"inst/Zimop/mop.rr.{number}.yaml", n=number)
    for number in range(1, 16, 2):
        add("inst/Zcmop/c.mop.N.layout", f"inst/Zcmop/c.mop.{number}.yaml", n=number)
    return tuple(jobs)


def render_job(
    job: LayoutJob,
    root: Path,
    *,
    repository_sources: bool | None = None,
    resource: PurePosixPath | None = None,
) -> str:
    """Render a job and add its stable source ownership header."""

    source = Path(job.source.as_posix())
    template = _layout_text(
        root, job.source, repository_sources=repository_sources, resource=resource
    )
    rendered = _render_template(template, source, job.values)
    return _with_source_warning(rendered, job.source)


def _layout_text(
    root: Path,
    source: PurePosixPath,
    *,
    repository_sources: bool | None = None,
    resource: PurePosixPath | None = None,
) -> str:
    repository_source = root.joinpath(*source.parts)
    if repository_sources is True or (repository_sources is None and repository_source.is_file()):
        if not repository_source.is_file():
            raise LayoutError(f"layout source does not exist: {repository_source}")
        if not repository_source.resolve().is_relative_to(root.resolve()):
            raise LayoutError(f"layout source escapes source root: {repository_source}")
        return _read_layout_text(repository_source, repository_source)
    resource = _relative_path(source if resource is None else resource)
    try:
        bundled = package_data_root().joinpath(*resource.parts)
    except metadata.PackageNotFoundError as error:
        raise LayoutError("the installed riscv-udb distribution could not be located") from error
    if not bundled.is_file():
        raise LayoutError(f"{source}: bundled layout source does not exist: {resource}")
    return _read_layout_text(bundled, Path(source.as_posix()))


def _read_layout_text(resource: Any, source: Path) -> str:
    try:
        return resource.read_text(encoding="utf-8")
    except UnicodeDecodeError as error:
        raise LayoutError(f"{source}: layout source is not valid UTF-8: {error}") from error
    except OSError as error:
        raise LayoutError(f"{source}: cannot read layout source: {error}") from error


def layout_plan(
    root: Path,
    *,
    collections: Sequence[LayoutCollection] | None = None,
    source_root: Path | None = None,
) -> AuthoringPlan:
    """Plan selected layouts, optionally reading an explicit separate source tree."""

    selected = (
        tuple(collections) if collections is not None else (get_layout_collection("standard"),)
    )
    if not selected or any(not isinstance(item, LayoutCollection) for item in selected):
        raise LayoutError("layout planning requires at least one LayoutCollection")
    inputs = root if source_root is None else source_root
    outputs: list[GeneratedFile] = []
    input_paths: set[Path] = set()
    for collection in selected:
        sources = tuple(sorted({collection.source_root / job.source for job in collection.jobs}))
        present = tuple(source for source in sources if inputs.joinpath(*source.parts).exists())
        repository_sources = source_root is not None or bool(present)
        if repository_sources and len(present) != len(sources):
            missing = next(source for source in sources if source not in present)
            raise LayoutError(f"repository layout source does not exist: {inputs / missing}")
        parsed: dict[PurePosixPath, tuple[object, ...]] = {}
        for job in collection.jobs:
            relative = collection.source_root / job.source
            source = Path(relative.as_posix())
            if relative not in parsed:
                template = _layout_text(inputs, relative, repository_sources=repository_sources)
                if repository_sources:
                    input_paths.add(inputs / relative)
                parsed[relative] = parse(template, source)
            rendered = render(parsed[relative], _recipe_values(source, job.values), source)
            outputs.append(
                GeneratedFile(
                    path=collection.output_root / job.target,
                    content=_with_source_warning(rendered, relative).encode("utf-8"),
                    owner=f"layout:{relative}",
                    dependencies=(relative, *collection.dependencies),
                )
            )
    try:
        resolved_inputs = {source.resolve(): source for source in input_paths}
        input_inodes = {
            (status.st_dev, status.st_ino): source
            for source in input_paths
            for status in (source.stat(),)
        }
        for output in outputs:
            target = root / output.path
            source = resolved_inputs.get(target.resolve(strict=False))
            if source is None and target.exists():
                status = target.stat()
                source = input_inodes.get((status.st_dev, status.st_ino))
            if source is not None:
                raise LayoutError(f"{output.path}: generated output aliases layout source {source}")
    except OSError as error:
        raise LayoutError(f"cannot inspect layout source/output paths: {error}") from error
    return AuthoringPlan(tuple(outputs))


def generate_layouts(
    root: Path,
    *,
    check: bool = False,
    collections: Sequence[LayoutCollection] | None = None,
    source_root: Path | None = None,
    progress: ProgressCallback | None = None,
) -> tuple[PurePosixPath, ...]:
    """Generate every layout output, or return drift without writing in check mode."""

    resolved_root = root.resolve()
    report_progress(progress, "layouts", "Planning layout outputs", completed=0, total=2)
    plan = layout_plan(resolved_root, collections=collections, source_root=source_root)
    report_progress(progress, "layouts", "Generating layout outputs", completed=1, total=2)
    result = plan.apply(resolved_root, check=check)
    report_progress(
        progress,
        "layouts",
        "Generating layouts",
        completed=2,
        total=2,
        finished=True,
    )
    return result


def layout_sources(
    root: Path, *, collections: Sequence[LayoutCollection] | None = None
) -> tuple[PurePosixPath, ...]:
    """Return all layout source dependencies used by the generation plan."""

    return tuple(sorted({job.source for job in iter_layout_jobs(root, collections=collections)}))
