# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""CI must run every check, every slow test file, and every configuration."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path, PurePosixPath

from ruamel.yaml import YAML

ROOT = Path(__file__).parents[2]
WORKFLOW = ROOT / ".github/workflows/regress.yml"


def _workflow() -> dict:
    return YAML(typ="safe").load(WORKFLOW.read_text(encoding="utf-8"))


def test_ci_runs_every_check_task():
    tasks = tomllib.loads((ROOT / "mise.toml").read_text(encoding="utf-8"))["tasks"]
    text = WORKFLOW.read_text(encoding="utf-8")
    # A pre-commit hook in the lint job runs check:csrs.
    missing = [
        task
        for task in tasks["check"]["depends"]
        if task != "check:csrs" and not re.search(rf"(mise run |- ){re.escape(task)}\b", text)
    ]
    assert not missing, f"regress.yml does not run {missing}"


def test_ci_type_checks_every_configuration():
    text = WORKFLOW.read_text(encoding="utf-8")
    checked = set(re.findall(r"check:idl -c (\S+)", text))
    configurations = {path.relative_to(ROOT).as_posix() for path in (ROOT / "cfgs").rglob("*.yaml")}
    assert checked == configurations


def test_ci_runs_every_slow_test_file():
    # A slow test file runs if the workflow names it or one of its directories.
    words = set(WORKFLOW.read_text(encoding="utf-8").split())
    slow = [
        path.relative_to(ROOT).as_posix()
        for path in sorted((ROOT / "tests").rglob("test_*.py"))
        if "pytest.mark.slow" in path.read_text(encoding="utf-8")
    ]
    missing = [
        path
        for path in slow
        if not words & {path, *(parent.as_posix() for parent in PurePosixPath(path).parents)}
    ]
    assert not missing, f"regress.yml does not run the slow tests in {missing}"


def test_ci_complete_needs_every_job():
    jobs = _workflow()["jobs"]
    assert set(jobs["ci-complete"]["needs"]) == set(jobs) - {"ci-complete"}
