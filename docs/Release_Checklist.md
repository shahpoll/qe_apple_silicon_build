# Release checklist for maintainers

The RC2 checkout is a local preview. The [published RC1 release](https://github.com/shahpoll/qe_apple_silicon_build/releases/tag/v2.0.0-rc.1) remains a separate baseline. Keep a record of the candidate commit, any uncommitted changes, toolchain, target platform and failed attempts.

## Local checks

1. Work in the source checkout. Check that the candidate includes new validation modules, guides, tests, the compatibility report template and workflow files. Repeat the checks from a clean copy of the exact candidate revision. A package built from a working directory can include files missing from a commit.

```sh
bash -n install.sh
bash -n bin/qe-apple-silicon-build
bash -n .github/workflows/apple-install.sh
"${QE_PYTHON:-python3}" -B -m unittest discover -s tests -v
```

2. Build a [local test package](INSTALL.md#install-a-local-manager-package) using `--local-file`. Try dedicated paths with spaces and Unicode. Test first install, repeat install, upgrade, a relocated package and recovery. Verify that a bad checksum, an altered stored release or an unrelated public command prevents activation. Check that the installed guides resolve their relative links offline.
3. Exercise the installed command outside the checkout. Run `doctor --deep`, fetch into an empty cache, then build with `--offline --profile core --jobs 2` in a new QE prefix separate from the manager. Verify `INACTIVE` in the receipt and run a two-rank smoke test against its exact candidate path.
4. On a prepared Mac with four available MPI slots, run the full core check. Test activation and rollback with matching evidence in an isolated prefix. Record any failed or blocked cases. Use fresh [manual and PWTK workflows](Workflow_Basics.md) with matching binary hashes and ranks for comparison claims.

## CI evidence

| Workflow | Expected coverage |
|---|---|
| `checks.yml` | Fast shell and Python tooling checks on pull requests, pushes to `main` and manual runs. These exercise the installer and validators. |
| [hosted-install.yml](../.github/workflows/hosted-install.yml) | Opt-in native macOS 15 and 26 jobs. Each prepares dependencies on its disposable runner, installs the local package, warms a fresh cache, builds offline and checks two-rank silicon SCF. No four-rank qualification is claimed. |
| [migration-check.yml](../.github/workflows/migration-check.yml) | Manual prepared self-hosted macOS ARM64 job with existing tools. Requires at least four logical CPUs and runs the additional core campaign using ranks 1, 2 and 4. |

A feature branch push alone starts none of these jobs. To test before merging, review the revision on a same-repository pull request targeting `main`. With maintainer approval, create the `test-mac-install` label if needed and apply it to that pull request. This requests both hosted jobs. New commits require another review and removal and reapplication of the label. Confirm the tested merge SHA before relying on the result. Forks do not qualify for the hosted build job.

[Manual dispatch](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) requires the workflow definition on the default branch. The self-hosted device workflow stays manual. Confirm the revision and runner before an authorized run. The [shared script](../.github/workflows/apple-install.sh) and workflow definitions in the manager package are included for offline inspection.

Record run URLs, commit IDs, actual host architecture, OS, tool versions, numerical results and failures. Download the evidence before artifact expiry. The opt-in jobs request 14 days of retention and exclude the bulky build working tree. A workflow definition or a green tooling badge alone cannot confirm another Mac installation.

## Prepare release assets

From the source checkout, create a **new distribution package** without `--local-file`. A test manifest containing a local file URL is unsuitable for publication.

```sh
stage=$(mktemp -d "$HOME/qe-release.XXXXXXXX")
"${QE_PYTHON:-python3}" scripts/package_release.py --out-dir "$stage/assets" \
  --release-tag v2.0.0-rc.2 --repository shahpoll/qe_apple_silicon_build
(cd "$stage/assets" && shasum -a 256 -c SHA256SUMS)
bash "$stage/assets/install.sh" --help
```

Verify that the generated installer, its copy inside `qe-manager.tar.gz`, `manager.json` and the intended tag all identify the same release. Repeat the packaging step in a fresh directory and compare hashes. Review the package inventory in `release.json`. Keep `install.sh`, `manager.json`, `qe-manager.tar.gz` and `SHA256SUMS` together.

Document what passed, failed or remains untested in [compatibility](COMPATIBILITY.md) and [validation status](VALIDATION.md). Obtain independent review of numerical claims. Comprehensive workstation qualification requires its own complete evidence and accepted review.

Packaging leaves the release unpublished. Commit, push, tag or publish only with authorization. For an actual release, align `CITATION.cff`, the changelog, guide status and tag with the release decision, then rebuild and verify the final package. After publication, independently download and verify the released assets and run the published installation path before recommending that URL.
