<!--
SPDX-FileCopyrightText: 2026 Contributors to the RISCV UnifiedDB <https://github.com/riscv/riscv-unified-db>
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# Query/report goldens

The `*.stdout.txt` files are reviewed goldens for reports made from the real
repository data. `native-full-config.yaml` is a copy of
`cfgs/mc100-32-full-example.yaml` for `query_reports_installed_acceptance.py`.
After a data change, run:

```bash
uv run pytest --update-goldens tests/python/test_query_reports_native.py
```

Review the diff before you commit it.

`disasm-malformed.stderr.txt`, `native-condition-observations.json`, the custom
configurations and `overlay/` are hand-written inputs and expectations. The
update option does not change them.

All files are compared byte for byte. Formatting hooks must not change them.
Attribution is in `.license` sidecars.
