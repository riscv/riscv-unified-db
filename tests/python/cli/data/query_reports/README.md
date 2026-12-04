<!--
Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# Query/report goldens

The `*.stdout.txt` files are reviewed goldens for reports made from the real
repository data. After a data change, run:

```bash
mise run gen:goldens -- tests/python/cli/test_query_reports.py
```

Review the diff before you commit it.

`disasm-malformed.stderr.txt`, `condition-observations.json`, the custom
configurations and `overlay/` are hand-written inputs and expectations. The
update option does not change them.

All files are compared byte for byte. Formatting hooks must not change them.
`REUSE.toml` gives the attribution for all files in this directory.
