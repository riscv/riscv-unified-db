#!/usr/bin/env python3
# Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause-Clear

"""Check that generated schemas match already-published schema URLs.

Each resolved schema either has a new ``$id`` URL that is not published yet, or
it must be byte-for-byte identical to the content currently available at that
URL. This keeps published schema versions immutable.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[2]
GEN_SCHEMAS_DIR = ROOT / "gen" / "schemas"
TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 4
RETRY_DELAY_SECONDS = 2


def fetch(url: str) -> tuple[int, bytes | None]:
    """Return the HTTP status and body for ``url``, with retries on transient errors."""
    request = Request(url, headers={"User-Agent": "riscv-unified-db-schema-check"})
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                return response.status, response.read()
        except HTTPError as error:
            if error.code != 429 and error.code < 500:
                return error.code, None
            failure: Exception = error
        except (TimeoutError, URLError) as error:
            failure = error
        if attempt == MAX_ATTEMPTS:
            raise failure
        delay = RETRY_DELAY_SECONDS * 2 ** (attempt - 1)
        print(f"Retrying {url} in {delay}s after: {failure}", file=sys.stderr)
        time.sleep(delay)
    raise AssertionError("unreachable")


def schema_check_failed(schema_file: Path) -> bool:
    schema_data = json.loads(schema_file.read_text(encoding="utf-8"))
    published_id = schema_data.get("$id")
    if published_id is None:
        print(f"ERROR: {schema_file} has no '$id' field", file=sys.stderr)
        return True

    try:
        status, remote_content = fetch(published_id)
    except HTTPError as error:
        status, remote_content = error.code, None
    except (TimeoutError, URLError) as error:
        print(f"ERROR: Could not reach {published_id}: {error}", file=sys.stderr)
        return True

    if status == 200:
        if remote_content != schema_file.read_bytes():
            print(
                f"Schema mismatch for {published_id}:\n"
                f"  Local:  {schema_file}\n"
                f"  Remote: {published_id}\n"
                "  The published schema differs from the local version.\n"
                "  To fix: bump the schema version ($id) to a new version number.\n"
                "  Note: new versions are published automatically when merged to main.",
                file=sys.stderr,
            )
            return True
        print(f"OK (matches published): {published_id}")
        return False

    if status == 404:
        print(f"OK (not yet published): {published_id}")
        return False

    print(f"ERROR: Unexpected HTTP {status} for {published_id}", file=sys.stderr)
    return True


def main() -> None:
    if not GEN_SCHEMAS_DIR.is_dir():
        raise FileNotFoundError("gen/schemas does not exist; run 'mise run gen:schemas' first")

    schema_files = sorted(path for path in GEN_SCHEMAS_DIR.rglob("*.json") if path.is_file())
    failed = False
    for schema_file in schema_files:
        failed |= schema_check_failed(schema_file)

    if failed:
        raise RuntimeError("One or more schema version checks failed.")

    print("All schema version checks passed.")


if __name__ == "__main__":
    main()
