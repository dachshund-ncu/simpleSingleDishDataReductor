# Release preparation

The release workflow stages a draft. Only a maintainer publishes. A manual
dispatch builds artifacts and reports without writing to Releases.

1. Update the version in pyproject.toml and refresh uv.lock with uv 0.11.7.
   Commit, push and check Verify. Use Git LFS and UV_GIT_LFS=true.
2. Push a matching new annotated tag as described in AGENTS.md.
3. Review the Release installers summary, COMPLIANCE.md, inventory, source
   manifest and CycloneDX 1.6 file. Check the draft against the tag SHA.
4. Resolve the items below, supply the remaining cleared resources, verify
   the complete set and add the scientific notes. Keep the distribution
   terms and source directions beside the installer links.
5. Check every source download and checksum from a clean directory, rebuild
   from the extracted input set, and test the modified-library procedure.
   Publish the draft as stable and latest only after the release owner has
   cleared it. Recheck public downloads, GitHub's latest endpoint and the
   previous desktop version's browser handoff. Keep all source accessible
   for as long as the binaries are offered.

## Logo and visual identity

`src/simpleSingleDishDataReductor/artwork.py` supplies the About credit,
draft text, distribution notices and plain-text SSDDR-artwork.txt in the
license archive. Keep the matching README and THIRD_PARTY_NOTICES sections
in sync. The maintainer confirmed ownership. Record explicit redistribution
permission separately under `artwork`. Reserve `branding` for the NCU mark.

## Evidence and status

The native jobs inspect the mounted Mac application, the installed Windows
application before uninstall and the final extracted RPM/DEB contents.
They preserve the shipped notices and independent native and resource
hashes. The checksum job verifies the installer matrix, compares native
files against locked wheels and managed Python, and builds deterministic
archives from Git blobs and digest-pinned upstream sources. Mach-O comparisons
cover executable sections because signing and load commands can change.
The inventory reports the comparison method and both path and origin.
Names inferred from paths are hints until matched. Runtime and Qt build
options still require review where vendor recipes are unavailable.

The workflow uses a content-addressed cache and rechecks every download.
Only the tag draft job has contents write access. It refuses to modify
published releases or overwrite files. Existing editorial text survives.
A conflicting asset needs explicit reconciliation. Never move a tag to
make the draft pass. Actions artifacts expire and cannot serve as the
public source location.

| Status | Action |
| --- | --- |
| PASS | Technical checks and recorded policy decisions match. Complete final human sign-off. |
| WARNING | Inspect the advisory. A warning alone allows staging the full set. |
| REVIEW_REQUIRED | Investigate the changed evidence or obtain the named decision. Keep the draft unpublished. |
| BLOCKED | Restore missing sources or notices, reconcile a mismatch or resolve a rejected decision. Do not publish. |

Unexpected archive membership, failed downloads, bad digests or invalid
Git objects stop preparation. Retry transient errors. Check the upstream
release, tag and signed metadata before correcting a pin. Never approve a
checksum mismatch. If correcting a released binary is necessary, build
a new revision and tag.

## Reproducing preparation

Use Python 3.11+ on Linux. Download the eight raw artifacts to an empty
installers directory, SHA256SUMS.txt beside it and merge the eight evidence
artifacts into evidence/<target>/. Use the native collection command
below to recover missing evidence from extracted files. ROOT is the
filesystem root for a Linux package, the folder containing SSDDR.app on
macOS, or the directory containing ssddr.exe on Windows.

```sh
python3 packaging/compliance/collect.py ROOT TARGET evidence INSTALLER
revision=$(git rev-parse 'v1.44.1^{commit}')  # choose the release tag
python3 packaging/compliance/prepare.py "$revision" installers SHA256SUMS.txt \
  evidence supplement dist/source-cache
(cd supplement && sha256sum -c SOURCE-SHA256SUMS.txt)
```

Use a clean checkout with matching LFS content. Git sources are selected by
full revision. The application archive omits observation fixtures, guide
screenshots and development tests. The models archive is staged independently when the exact weight
fingerprint passes and each installed pair matches. See the [authorization](records/rt32-run-001.md).
The separate resource archive is created locally
but withheld from the upload list during review. Never upload that directory
wholesale. The manifest contains the local resource checksum even when
the archive is withheld. For an existing draft, regenerate locally after
clearance and compare with its immutable checksums. Upload a separately
checksummed resource supplement and an updated sign-off note when resolving
a hold. Do not overwrite any previously verified archive. For a fresh draft
the command used by CI is

```sh
python3 packaging/compliance/draft.py TAG FULL_SHA installers SHA256SUMS.txt supplement
```

Use this only for the checked-out project version with an authorized
GitHub CLI account. Re-running with identical assets is a no-op.

## Component and decision maintenance

* In policy.json use normalized distribution names. Maintain licenses,
  sdists, Git path selections, exact native source URLs and SHA-256,
  runtime archive identities and version conditions. Classify a new
  dependency using the actual shipped license. Include patches and
  build instructions for covered components. Add native rules and wheel
  checks as needed. Do not infer license scope from a filename.
* baseline.json records the observed initial fingerprints only. A changed
  version, notice, origin, binary, asset or distribution condition requires
  a fresh comparison. Inspect changes before recording a new baseline.
  Never use a baseline as a substitute for a permission decision.
* In policy.json under decisions, use the exact key and fingerprint from
  the inventory's reviews object. Store a durable evidence reference,
  reviewer and decision. The following illustrates the schema only.

```json
{
  "models": {
    "fingerprint": "<exact fingerprint from the reviewed inventory>",
    "decision": "approved",
    "reviewer": "<authorized reviewer>",
    "evidence": "<reference and scope of the written decision>"
  }
}
```

Use rejected for an explicit refusal. Keep private records outside Git.
An unchanged documented decision is reused. Recheck conditions when a grant
expires, a provider changes terms or new distribution channels are added.
Native filenames alone cannot establish provenance. Keep the inventory
and documented decision records with each release. A new component with
source obligations must have a matching entry in the source rules.

## Native checks without rebuilding

The replacement workflow tests Windows and both Mac architectures on
disposable runners. Update replay.json with verified raw Actions artifact
IDs, names and digests before those artifacts expire. Select a compatible
replacement wheel in replay.py when Qt changes. The workflow checks the
current checkout's version and SALSA lock. The Windows environment workflow
reports candidate DLL hashes and the Inno compiler engine version. Compare
only matching hashes and runner images. These checks do not grant rights.

Run `uv run --locked --no-sync pytest -q tests/unit/test_release_compliance.py`
and lint the workflows with actionlint. For a historical result, see
the revision-specific notes under records/.
