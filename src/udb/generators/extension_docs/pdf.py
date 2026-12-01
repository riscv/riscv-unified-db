# SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Explicit official external PDF rendering, with Python-owned preparation."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
from collections.abc import Sequence
from importlib.resources import files
from pathlib import Path
from uuid import uuid4

from udb.generators.extension_docs.model import ExtensionDocumentError
from udb.generators.extension_docs.render_assets import HIGHLIGHT_ROLES, prepare_render_source
from udb.generators.extension_docs.source_assets import expand_render_includes
from udb.progress import ProgressCallback, report_progress


class PdfRenderError(ExtensionDocumentError):
    """Missing official renderer/resource, failed rendering or invalid artifact."""


class PdfToolError(PdfRenderError):
    """asciidoctor-pdf is not installed, or it failed."""


_COMMAND = "asciidoctor-pdf"
_TIMEOUT = 600
_THEMES = {"riscv": "riscv-pdf.yml", "qc": "qc-pdf.yml"}


def copy_resources(directory: Path) -> None:
    """Copy a manifest-closed resource tree from the package, never a checkout."""
    root = files("udb.generators.extension_docs").joinpath("assets")
    try:
        manifest = json.loads(root.joinpath("manifest.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as error:
        raise PdfRenderError(f"Cannot read packaged PDF resource manifest: {error}") from error
    if not isinstance(manifest, list):
        raise PdfRenderError("Packaged PDF resource manifest must be an array")
    for entry in manifest:
        if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
            raise PdfRenderError("Invalid packaged PDF resource declaration")
        name = entry["path"]
        path = Path(name)
        if path.is_absolute() or ".." in path.parts:
            raise PdfRenderError(f"Invalid packaged resource path {name!r}")
        target = directory / path
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            data = root.joinpath(*path.parts).read_bytes()
        except OSError as error:
            raise PdfRenderError(f"Cannot read packaged PDF resource {name}: {error}") from error
        import hashlib

        if hashlib.sha256(data).hexdigest() != entry.get("sha256"):
            raise PdfRenderError(f"Packaged rendering resource failed integrity: {name}")
        target.write_bytes(data)


def _run_renderer(args, *, timeout, **kwargs):
    process = subprocess.Popen(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        start_new_session=True,
        **kwargs,
    )
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        process.communicate()
        raise
    return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)


def render_extension_pdf(
    source: str | Path,
    output: str | Path,
    *,
    theme: str | Path = "riscv",
    progress: ProgressCallback | None = None,
) -> Path:
    """Render the AsciiDoc file *source* to the PDF file *output* with asciidoctor-pdf.

    *theme* is ``"riscv"``, ``"qc"``, or the path of an asciidoctor-pdf theme file.
    If rendering fails, an existing *output* does not change.
    """
    if shutil.which(_COMMAND) is None:
        raise PdfToolError("asciidoctor-pdf is not installed")
    source_path = Path(source).absolute()
    target = Path(output).absolute()
    if source_path.resolve() == target.resolve():
        raise PdfRenderError("PDF output must not overwrite its AsciiDoc input")
    try:
        text = source_path.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise PdfRenderError(f"Cannot read AsciiDoc input {source_path}: {error}") from error
    target.parent.mkdir(parents=True, exist_ok=True)
    scratch = target.parent / (".udb-pdf-" + uuid4().hex)
    scratch.mkdir()
    try:
        report_progress(progress, "pdf", "Preparing PDF resources", completed=0, total=2)
        resources = scratch / "resources"
        copy_resources(resources)
        if isinstance(theme, str) and theme in _THEMES:
            theme_file = resources / "themes" / _THEMES[theme]
        else:
            theme_file = Path(theme).absolute()
            if not theme_file.is_file():
                raise PdfRenderError(f"Missing PDF theme file: {theme_file}")
        prepared = scratch / "document.adoc"
        expanded = expand_render_includes(text, (source_path.parent, resources))
        prepared.write_text(prepare_render_source(expanded, scratch), encoding="utf-8")
        # An official theme overlay supplies our ported lexer colors while
        # retaining caller theme/font/image behavior.
        overlay = scratch / "highlight-theme.yml"
        overlay.write_text(
            "extends:\n  - " + json.dumps(str(theme_file)) + "\n" + HIGHLIGHT_ROLES,
            encoding="utf-8",
        )
        result = scratch / "result.pdf"
        args: Sequence[str] = (
            _COMMAND,
            "-w",
            "-a",
            "toc",
            "-a",
            "compress",
            "-a",
            "allow-uri-read!",
            "-a",
            "pdf-theme=" + str(overlay),
            "-a",
            "pdf-fontsdir=" + str(resources / "fonts"),
            "-a",
            "imagesdir=" + str(resources / "images"),
            "-a",
            "docdir=" + str(source_path.parent),
            "-o",
            str(result),
            str(prepared),
        )
        environment = dict(os.environ)
        environment["TMPDIR"] = str(scratch)
        report_progress(progress, "pdf", "Running PDF renderer", completed=1, total=2)
        try:
            completed = _run_renderer(
                args,
                cwd=source_path.parent,
                env=environment,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=_TIMEOUT,
            )
        except (OSError, ValueError, OverflowError, subprocess.TimeoutExpired) as error:
            raise PdfToolError(f"asciidoctor-pdf could not complete: {error}") from error
        if completed.returncode:
            raise PdfToolError(
                f"asciidoctor-pdf exited {completed.returncode}:\n"
                + (completed.stderr or completed.stdout)[-8000:]
            )
        if not result.is_file() or not result.read_bytes().startswith(b"%PDF-"):
            raise PdfToolError("asciidoctor-pdf did not produce a valid PDF")
        result.replace(target)
        report_progress(
            progress,
            "pdf",
            "Rendering PDF",
            completed=2,
            total=2,
            finished=True,
        )
        return target
    finally:
        shutil.rmtree(scratch)
