# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Build the sdist and wheel, then smoke-test the wheel in an isolated environment."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]


@pytest.mark.slow
@pytest.mark.needs_tool("uv")
def test_installed_wheel(tmp_path: Path) -> None:
    uv = shutil.which("uv")
    assert uv is not None
    dist = tmp_path / "dist"
    # uv builds the sdist first, then builds the wheel from that sdist.
    subprocess.run([uv, "build", "--out-dir", str(dist), str(ROOT)], check=True)
    wheel = next(dist.glob("*.whl"))
    work = tmp_path / "smoke"
    work.mkdir()
    shutil.copy2(ROOT / "tests/package/installed_smoke.py", work)
    shutil.copy2(ROOT / "cfgs/mc100-32-full-example.yaml", work / "full-config.yaml")
    # Hide the checkout environment and every tool on PATH from the installed wheel.
    environment = {
        name: value
        for name, value in os.environ.items()
        if not name.startswith(("PYTHON", "VIRTUAL_ENV", "UV_PROJECT"))
    }
    environment["PATH"] = ""
    subprocess.run(
        [
            uv,
            "run",
            "--isolated",
            "--no-project",
            "--python",
            sys.executable,
            "--with",
            str(wheel),
            "python",
            "-I",
            "installed_smoke.py",
            "--root",
            "output",
            "--full-config",
            "full-config.yaml",
        ],
        cwd=work,
        env=environment,
        check=True,
    )
