# UnifiedDB Contribution Guide

Thank you for your interest in UnifiedDB. We accept all contributions that obey our
[code of conduct](CODE_OF_CONDUCT.md).

## Ways to contribute

- **Bug reports and feature requests:** open a
  [GitHub issue](https://github.com/riscv/riscv-unified-db/issues) with the applicable template.
- **Bug fixes, new data, tools, and features:** open a pull request. Link it to an issue with
  `Fixes #<number>` or `Closes #<number>` in the description.

If you do not know where to start, look for issues with the "good first issue" label.

## Development workflow

See [Develop UDB](README.md#develop-udb) to set up a checkout. Then:

1. Make your change.
2. Run `mise run test`. Run `mise run test:slow -- <paths>` for slow tests near your change.
3. If you changed a `.layout` template, a schema, or a profile, run `mise run gen` and commit
   the regenerated files.
4. Commit. The pre-commit hooks run on each commit. If a hook changes a file, `git add` the
   change and commit again. Run `mise run lint` to run all hooks on all files.

### Tests

- Tests are in `tests/` and use pytest.
- Mark a test that takes more than a few seconds with `@pytest.mark.slow`. `mise run test`
  does not run slow tests.
- Mark a test that needs an external program with `@pytest.mark.needs_tool("<program>")`. The
  test is skipped when the program is not on `PATH`. CI sets `UDB_REQUIRE_TOOLS=1`, which makes
  a missing tool an error.
- Native and ISA tests are mise tasks: `test:hart`, `test:native-bits`, `test:riscv-tests`,
  `test:riscv-vector-tests`, and `test:llvm`.

### Tasks and CI

- Short tasks are in `mise.toml`. Longer tasks are shell scripts in `mise-tasks/`; the path
  gives the task name (`mise-tasks/test/hart` is `test:hart`).
- CI is in `.github/workflows/regress.yml`. Its jobs call the same mise tasks that you run
  locally. The `CI complete` job is the required check.
- CI runs every task of `mise run check`, `check:idl` for every configuration in `cfgs/`, and
  every slow test file. `tests/python/test_ci.py` fails if a new check task, configuration, or
  slow test file is not in CI.
- CI also builds the artifacts that `.github/workflows/pages.yml` publishes to GitHub Pages. It
  uploads them only on `main`.

### Releases

The `riscv-udb` package is published to PyPI with the **Release** workflow
(`.github/workflows/release.yml`). It uses
[trusted publishing](https://docs.pypi.org/trusted-publishers/), so there are no API tokens.

1. Open a pull request that sets the new version: `uv version <version>` or
   `uv version --bump minor`. Merge it.
2. Run the **Release** workflow on `main` (Actions tab, *Run workflow*):
   - `none` builds and tests the wheel and the sdist only.
   - `testpypi` also publishes to TestPyPI.
   - `pypi` publishes to TestPyPI, then to PyPI, then creates the tag `v<version>` and a GitHub
     release. The release has the wheel, the sdist, and the resolved database archive.

The workflow fails if the tag for the version already exists.

One-time setup (maintainers): on PyPI and on TestPyPI, add a trusted publisher for the project
`riscv-udb` with the repository `riscv/riscv-unified-db`, the workflow `release.yml`, and the
environments `pypi` and `testpypi`. In the GitHub repository settings, create the environments
`pypi` and `testpypi`. Add required reviewers to `pypi`.

## Pull requests

All pull requests must:

- Pass CI.
- Have a clear title and description. We squash-merge, so the title and description become the
  commit message. We prefer [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0)
  style, but do not enforce it.
- Have a sign-off on each commit (see [DCO](#developer-certificate-of-origin-dco)).
- Have a cryptographic signature on each commit (see [Commit signing](#commit-signing)).
- Get approval from at least one maintainer.

### Developer Certificate of Origin (DCO)

UnifiedDB uses the [Developer Certificate of Origin](https://developercertificate.org/). When you
add a `Signed-off-by` line to a commit, you certify that you wrote the contribution or have the
right to submit it under the project [license](LICENSE-BSD-3-Clause-Clear.txt).

Each commit must have a line in this form, with your real name and your git email address:

```text
Signed-off-by: Jane Developer <jane@example.com>
```

Use `git commit -s` to add the line. To add it to commits that do not have it:

```bash
git commit --amend --no-edit -s                                 # most recent commit
git rebase --exec 'git commit --amend --no-edit -s' upstream/main  # all commits on the branch
git push --force-with-lease
```

The sign-off is different from a cryptographic signature. Both are necessary.

### Commit signing

Sign all commits with an SSH or GPG key, so that GitHub shows them as **Verified**. See
[managing commit signature verification](https://docs.github.com/en/authentication/managing-commit-signature-verification).
Your commit email must be a verified email on your GitHub account. Use `git commit -S`, or set
`commit.gpgsign` to `true`. Check the result with `git log --show-signature -1`.

## Legal

Contributions are made under the [BSD-3-Clause-Clear license](LICENSE-BSD-3-Clause-Clear.txt)
by default. The contributors hold the copyrights. The project does not track copyrights other
than through git history.

Code under a different license can be added in special cases, for example code from an existing
project. Such contributions get extra review, and must have a
[REUSE-compatible identifier](https://reuse.software/tutorial/#step-2). We never accept
contributions under a [copyleft license](https://en.wikipedia.org/wiki/copyleft).

## Maintainers

- Derek Hower (@dhower-qc)
- Paul Clarke (@ThinkOpenly)
