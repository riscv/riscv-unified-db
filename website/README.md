<!--
Copyright (c) Qualcomm Technologies, Inc. and/or its subsidiaries.
SPDX-License-Identifier: BSD-3-Clause-Clear
-->

# UDB Documentation

This directory holds the UDB documentation site. It uses [Docusaurus](https://docusaurus.io/).

Run these tasks from the repository root:

```bash
mise run docs:serve   # serve the site with live reload
mise run docs:build   # build the static site into website/build
```

Both tasks install the Node.js dependencies with `npm ci` first.

## Layout

| Path                   | Contents                                                          |
| ---------------------- | ----------------------------------------------------------------- |
| `docs/intro/`          | What UDB is, and the documentation status                         |
| `docs/getting-started/` | Guides for users, spec writers, and developers                   |
| `docs/concepts/`       | Concepts, such as configurations                                  |
| `docs/data/`           | Data format: layout, templates, conditions, versions, prose       |
| `docs/tools/`          | The `udb` command, generators, and the Python API                 |
| `docs/idl/`            | IDL language reference                                            |
| `docs/schemas/`        | Schema reference pages, made by the docs tasks; not committed     |
| `src/`                 | React components, custom pages, CSS, and the Prism IDL grammar    |
| `static/`              | Files served at the site root (images, favicon)                   |
| `docusaurus.config.ts` | Site configuration: navbar, footer, and link checks               |
| `sidebars.ts`          | Sidebar configuration                                             |

The sidebar is generated from the `docs/` directory. Each section directory has a
`_category_.json` file that sets its label and position. Each page sets its position with
`sidebar_position` in its front matter.

## Write a page

- Write pages in Markdown (`.md`) or MDX (`.mdx`). Docusaurus parses both as MDX. Thus, HTML
  comments are not allowed, and a `<` or `{` outside code must be escaped.
- Put license information for pages in `REUSE.toml`, not in the page.
- Link to other pages with site paths, for example `/docs/data/conditions`, or with relative
  file paths.
- The build fails on broken links. Run `mise run docs:build` before you open a pull request.
