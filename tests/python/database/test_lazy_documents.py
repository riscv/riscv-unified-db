# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

from collections.abc import Iterator, Mapping
from pathlib import Path, PurePosixPath
from typing import Any

import pytest
from ruamel.yaml import YAML

from riscv_udb.database.database import SourceDatabase, _group
from riscv_udb.errors import DataError, ResolutionError


def _write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_lazy_resolution_matches_eager_resolution(tmp_path: Path) -> None:
    _write(tmp_path, "ext/Xa.yaml", "kind: extension\nname: Xa\nbase: {value: 1}\n")
    _write(
        tmp_path,
        "ext/Xb.yaml",
        "kind: extension\nname: Xb\nderived:\n  $inherits: ext/Xa.yaml#/base\n  extra: 2\n",
    )
    _write(tmp_path, "param/P.yaml", "kind: parameter\nname: P\n")
    source = SourceDatabase.from_path(tmp_path)
    eager = source.resolve()
    lazy = source.resolve(lazy=True)

    assert sorted(lazy.documents) == sorted(eager.documents)
    for path in eager.documents:
        assert lazy.documents[path] == eager.documents[path]
        assert lazy.source_at(path, "name") == eager.source_at(path, "name")


def test_lazy_resolution_reports_duplicate_identities_on_first_use(tmp_path: Path) -> None:
    _write(tmp_path, "ext/Xa.yaml", "kind: extension\nname: Xa\n")
    _write(tmp_path, "ext/Xa2.yaml", "kind: extension\nname: Xa\n")
    lazy = SourceDatabase.from_path(tmp_path).resolve(lazy=True)
    with pytest.raises(ResolutionError, match="duplicate 'extension' identity 'Xa'"):
        lazy.documents["ext/Xa.yaml"]


def test_lazy_resolution_fails_the_same_way_on_retry(tmp_path: Path) -> None:
    _write(tmp_path, "ext/Xa.yaml", "kind: extension\nname: Xa\n")
    _write(tmp_path, "ext/Xa2.yaml", "kind: extension\nname: Xa\n")
    lazy = SourceDatabase.from_path(tmp_path).resolve(lazy=True)
    for _ in range(2):
        with pytest.raises(ResolutionError, match=r"first defined in ext/Xa\.yaml"):
            lazy.documents["ext/Xa.yaml"]


def test_lazy_resolution_does_not_parse_unused_groups(tmp_path: Path) -> None:
    _write(tmp_path, "ext/Xa.yaml", "kind: extension\nname: Xa\n")
    _write(tmp_path, "csr/bad.yaml", "kind: csr\nname: [unclosed\n")
    lazy = SourceDatabase.from_path(tmp_path).resolve(lazy=True)
    assert lazy.documents["ext/Xa.yaml"]["name"] == "Xa"
    with pytest.raises(DataError):
        lazy.documents["csr/bad.yaml"]


def test_lazy_resolution_rejects_overlays(tmp_path: Path) -> None:
    _write(tmp_path, "ext/Xa.yaml", "kind: extension\nname: Xa\n")
    with pytest.raises(ValueError, match="lazy"):
        SourceDatabase.from_path(tmp_path).resolve(lazy=True, validate=True)


@pytest.mark.slow
def test_bundled_lazy_database_matches_eager_resolution() -> None:
    source = SourceDatabase.bundled()
    eager = source.resolve()
    lazy = source.resolve(lazy=True)
    assert list(lazy.documents) == list(eager.documents)
    for path, document in eager.documents.items():
        assert lazy.documents[path] == document
        assert dict(lazy._resolved_sources[path]) == dict(eager._resolved_sources[path])


def _inherits_targets(value: Any) -> Iterator[str]:
    if isinstance(value, Mapping):
        for key, child in value.items():
            if key == "$inherits":
                yield from child if isinstance(child, list) else [child]
            else:
                yield from _inherits_targets(child)
    elif isinstance(value, list):
        for child in value:
            yield from _inherits_targets(child)


def test_bundled_inherits_stays_in_its_top_level_directory() -> None:
    """The bundled database resolves each top-level directory alone, when it is first used."""
    source = SourceDatabase.bundled()
    for path, text in source._read_documents(source.isa_root, layer="source", source_texts=None):
        if "$inherits" not in text:
            continue
        for target in _inherits_targets(YAML(typ="safe", pure=True).load(text)):
            document = target.split("#", 1)[0] if "#" in target else ""
            if document:
                assert _group(str(PurePosixPath(document))) == _group(path), (
                    f"{path}: $inherits {target!r} names a document in another top-level directory"
                )
