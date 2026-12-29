# GeoCSV publication workflow

The publisher owns snapshot creation, full-archive validation, report schema and
publication gating, transfer, and local archive recording. `mermaid-geocsv`
owns the public scientific APIs. `bathymetrix-site` owns its read-only Worker,
landing page and infrastructure; its hosting runbook remains authoritative for
that deployment. Upstream automaid generates GeoCSV and original waveforms.

```mermaid
flowchart TB
    upstream["automaid: scientific generation"] --> source["$MERMAID/processed — read only"]
    source --> create["mermaid-publisher/scripts/geocsv/create_snapshot.py"]
    inspect["inspect_snapshot.py — internal integrity checks"] -.-> create
    create --> snapshot["workspace/testing/snapshots/{ID}: frozen instrument scope"]
    snapshot --> validate["validate_snapshot.py"]
    source --> validate
    api["mermaid-geocsv: read → associate(create_sac_header=True)"] -.-> validate
    sac["ObsPy writing + _verify_sac.py guards"] -.-> validate
    validate --> report["testing/validation/{ID}/report.json"]
    report --> gate["gate_snapshot.py — current evidence"]
    snapshot --> gate
    source --> gate
    gate --> publish["publish_snapshot.py"]
    publish --> objects["Explicit testing destination: payloads → manifest → report"]
    objects --> checks["Exact HTTPS bytes and pinned fetch"]
    checks --> latest["Conditional latest update, confirmed last"]
    latest --> receipt["testing/publications/ — receipt and scoped local Git commit"]
    objects -.-> host["bathymetrix-site: read-only R2 Worker"]
```

Current consumers supply fresh SAC station location headers at association;
ObsPy supplies writing and the publisher verifies final-waveform consistency,
storage and round trips. See the
[SAC verification reference](sac-verification.md).

## Sources and archive

Creation and candidate inspection require first-line `# dataset: GeoCSV 2.0`,
the MERMAID 1.0.0-rc3 `schema` declaration and a literal six-digit
UTC `created` declaration, including recordless sources. Duplicate schema
declarations and comments after the column header raise; quoted multiline
values remain data.
Creation performs an identity preflight, not full payload validation: the
consumer's parser and exhaustive scientific checks must pass before publication.

Creation copies each `geo_DET_REQ.csv` verbatim to `<instrument_id>.csv`.
A corrected filename requires a new `created` timestamp, candidate and
validation report. Deploy and verify Worker support for `.csv` paths before
publishing the first snapshot using them.

`$MERMAID/processed` is canonical and protected. Never write to it. A source may
be an ordinary directory. If it is inside a Git working tree, require a clean
entire repository: no staged, unstaged or nonignored untracked changes. Record
full HEAD and the source directory relative to that repository; recheck both
cleanliness and HEAD before/after staging and during validation/gating. Linked
worktrees are supported. Git state does not account for ignored inputs: retain
all existing byte inventories and change checks.

Creation and validation accept ordinary local workspaces, including temporary
directories, without Git or an archive. They do not upload, commit or imply
publication intent. For actual publication, the workspace must be the `geocsv/`
directory in a dedicated persistent Git archive. The canonical archive is
`$MERMAID/publisher`:

```text
geocsv/
  testing/
    snapshots/{release component}/   <instrument_id>.csv, manifest.json, source_provenance.json
    staging/{release component}/     inventory.json, including recordless exclusions
    validation/{release component}/  exclusive, distinct report attempts
    bundles/{release component}/     MERMAID.geocsv.tar.gz
    publications/              successful-publication receipts
```

Retain production products and evidence indefinitely. Initial workflow-testing
snapshots may be retired after verification through an explicitly authorized
cleanup; they are not permanent scientific releases. Their bytes remain immutable
until retirement, and retired testing identities cannot be reused for different
bytes. Cleanup must account for testing objects/pointers, caches and local
artifacts; deleting working-tree files alone does not remove their Git history.
Do not delete or rewrite anything without that separate authorization.
Back up the archive while it is retained; Git history alone is not a backup.
No GitHub remote or automatic push is needed.
Original MiniSEED/SAC data and source Git objects are not copied. A full source
commit identifier is recorded, not a Git bundle. Unpublished candidates and
failed evidence remain distinguishable from successful publication receipts;
no automatic cleanup is implemented.

Remote testing URLs use `/geocsv/testing/` and R2 keys use `geocsv/testing/`.
The creator derives the local `testing/` namespace from the manifest’s
`testing_only: true` flag. `--workspace` remains the base directory (`geocsv/`
for the archive); do not append `testing/` to that argument. Staging, validation,
publication receipts and the publication lock share the testing collection.
Production manifests remain unsupported. Retirement is an operator procedure;
there is no deletion command in the publisher.

Source provenance is local, immutable and bound by report SHA-256. It is not in
the public manifest's GeoCSV files list and is not uploaded. An identical retry
must preserve both manifest and source-provenance bytes. Changed provenance
under the same ID raises. Do not edit frozen manifests or historical reports.

## Commands

### Local validation without publication

The current rc3 writer is automaid 4.12.1. Check
that all included GeoCSV files declare `1.0.0-rc3` and share one creation
timestamp. Use the MiniSEED/SAC pairs from that same rebuild, including the
original source filenames. The publisher requires consumer 0.34.0 or newer and
generates report schema 6.

Use an ordinary temporary workspace for a full-corpus check. Supply the
inventory with `--inventory` or set the private configuration directory in
`MERMAID_PUBLISHER_GEOCSV_CONFIG` as shown here.

```bash
GEOCSV_CHECK_WORKSPACE="$(mktemp -d)"
.venv/bin/python scripts/geocsv/create_snapshot.py \
  --source-root "$MERMAID/processed" \
  --workspace "$GEOCSV_CHECK_WORKSPACE"
```

Use the candidate path printed by creation with `validate_snapshot.py` and put
`--report` outside the frozen candidate, for example under
`$GEOCSV_CHECK_WORKSPACE/testing/validation/`. Omit `--instruments` for the full
corpus; add `--instruments P0006 P0045` to check only that batch. No Git initialization,
archive copying or publication is required. Disposable check products may be
removed when no longer needed; published artifacts retain their archival policy.

### Publication candidate

Use this checkout's `.venv` and an existing dedicated publication archive. A new
archive requires explicit initialization and a `.gitattributes` rule
`* -text -filter -ident` to preserve exact blob bytes. Do not overwrite an
existing archive's attributes or configuration.

```bash
.venv/bin/python scripts/geocsv/create_snapshot.py \
  --source-root "$MERMAID/processed" \
  --workspace "$MERMAID/publisher/geocsv" \
  --previous-manifest /path/to/verified-previous-manifest.json
```

These examples use `instruments.csv` in `$MERMAID_PUBLISHER_GEOCSV_CONFIG`.
Pass `--inventory /path/to/reviewed-instruments.csv` to select another file;
one of these inputs is required. The reviewed CSV has exactly
`instrument_serial,instrument_id` columns. Every
source serial must be accounted for even with an explicit selection; Station
must agree for in-scope instruments. Selection happens only at creation and
is immutable. Unknown or duplicate IDs raise. Recordless sources in scope
are excluded and inventoried. Supply `--previous-manifest` after the first
publication under the current contract to detect unexpectedly missing
instruments. Pause upstream processing first.

Create, validate and publish use the same frozen manifest. For the first rc3
testing publication with `.csv` filenames, omit `--previous-manifest` during
creation and use `--initial-baseline` during publication. This records all rc3
rows as additions with a null comparison predecessor, retains prior immutable
snapshots, and selects latest only after verification. Subsequent comparisons
use the selected snapshot under the current contract and omit
`--initial-baseline`. Publishing has no
instrument-selection switch. Omit `--instruments` at creation for the complete
corpus; use an explicit selection only for an authorized subset. Every frozen
inventory needs its own matching report. The archive retains that candidate's
payloads and evidence; original waveform archives are not copied into it.

Within one local or hosted collection, a timestamp identifies exactly one
immutable inventory. Changing selection under an existing timestamp raises;
use separate local workspaces for different check batches. Expanding an already
hosted inventory requires a new upstream timestamp.

Using the candidate ID printed by creation, set a task-specific shell variable:

```bash
GEOCSV_CANDIDATE="$MERMAID/publisher/geocsv/testing/snapshots/<release-component>"
GEOCSV_REPORT="$MERMAID/publisher/geocsv/testing/validation/<release-component>/validation-new-attempt.json"
.venv/bin/python scripts/geocsv/validate_snapshot.py \
  --candidate "$GEOCSV_CANDIDATE" --source-root "$MERMAID/processed" \
  --report "$GEOCSV_REPORT"
.venv/bin/python scripts/geocsv/publish_snapshot.py \
  --candidate "$GEOCSV_CANDIDATE" --report "$GEOCSV_REPORT" \
  --source-root "$MERMAID/processed" \
  --base-url https://bathymetrix.com/geocsv/testing/ \
  --object-prefix geocsv/testing --plan
```

`--plan` performs no uploads or commits. With report/source arguments it applies
the scientific gate. Without both arguments it exits nonzero. Validation
uses bounded batches, strict original-segment association and independent SAC
references. It does not calibrate, merge, repair or copy waveform archives.

An actual publication requires explicit testing-upload authorization, approved
data licensing and any required citation, a deployed service, local Git author
configuration, and SDK credentials resolved outside the checkout. Replace
`--plan` with `--endpoint-url "$GEOCSV_S3_ENDPOINT"`
and `--bucket "$GEOCSV_BUCKET"` only for an authorized operation. Both public
URL and storage prefix are explicit; URL must end in `/testing/` and prefix in
`/testing`. Production activation is currently rejected. The existing R2/S3
transport requires equivalent conditional writes, exact bytes and safe activation
from any alternative endpoint; changing a hostname alone does not establish that.

### Local revalidation after a consumer update

An existing published candidate can be revalidated locally without recreating
it or changing its hosted evidence. Inspect the actual consumer revision and
public imports, verify dataset-first rc3 support and the freshly installed consumer
before running validation. Retain previous reports unchanged: the acceptance
gate rejects reports whose software fingerprints differ from the current
installation, even when the package version is unchanged.

Use the existing candidate and read-only source with `validate_snapshot.py`;
select a distinct, unused `--report` filename in that candidate's validation
directory. The report is created exclusively. Validate the complete frozen
instrument scope, then run `publish_snapshot.py --plan` with that new report
and the explicit testing destination, as above. Neither command needs storage
credentials for this local check. Do not run creation, expand the instrument
scope or rerun a separate full-corpus snapshot for this operation.

A passing local gate establishes scientific acceptance under the current
software. It does not replace the already published immutable `validation.json`
or authorize uploads, pointer changes or a publication retry with different
report bytes. Keep the new local evidence distinct from the report used for
the original publication.

## Snapshot paths

Use `release_id.replace(":", "-")` for release path components. Preserve the
literal ID and all fractional digits in payloads, manifests and provenance.
Candidate inspection and receipt recovery require this directory spelling;
encoded aliases are unsupported. Do not rename historical evidence.

### Public testing destination

| Setting | Value |
| --- | --- |
| Collection URL | `https://bathymetrix.com/geocsv/testing/` |
| Object prefix | `geocsv/testing` |
| Worker name | `bathymetrix-geocsv` |
| Worker route | `bathymetrix.com/geocsv/*` |
| Bucket binding | `GEOCSV` |

These are public service identifiers. The account-specific S3 endpoint, private bucket/account
configuration and credentials stay outside the public checkout. Resolve
credentials through the SDK provider; never print or copy them.

### Publication configuration

`MERMAID_PUBLISHER_GEOCSV_CONFIG` optionally names a private directory outside
software checkouts and the publication archive. Creation defaults to its
`instruments.csv`; publication reads its `r2.json`. Explicit `--inventory` and
destination options override the respective configured values. When the
variable is unset or empty, supply `--inventory` for creation and CLI
destination options for publication. A configured `r2.json` that cannot be
read or has invalid settings blocks publication; settings are not printed in
configuration errors. The former `MERMAID_PUBLISHER_CONFIG` name is not read.

| JSON key | Publication setting |
| --- | --- |
| `profile` | Named SDK profile; omitted uses the SDK's normal profile selection |
| `endpoint_url` | `--endpoint-url` |
| `bucket` | `--bucket` |
| `base_url` | `--base-url` |
| `object_prefix` | `--object-prefix` |

Only these keys are supported, each with a nonempty string value when present.
Credentials remain with the SDK provider and must not be stored in `r2.json`.
Treat it as JSON, not shell code. `--plan` loads destination settings but
performs no storage authentication or writes. `--record-only` does not load the
file. Configuration does not authorize publication; all scientific and explicit
authorization gates still apply.

## Publication and recording

The publisher gates current evidence, builds the instrument bundle, uploads
immutable payloads and `MERMAID.geocsv.tar.gz`, then manifest
and validation.json; verifies exact public bytes and explicitly pinned fetch;
rechecks the gate; then conditionally updates and confirms latest. A lock in the
external workspace serializes operators. A crash leaves the lock for manual
inspection. Never remove a lock without inspecting remote state.

After confirmed publication, write a receipt containing snapshot ID, public URL,
object prefix, manifest/provenance/report/inventory hashes and completion time.
Commit exactly that snapshot, its staging inventory, selected report, bundle, receipt
and the archive's `.gitattributes`. The required `* -text -filter -ident` rule
preserves exact Git blob bytes, including CRLF, regardless of automatic newline
conversion settings.
Preserve unrelated staged/unstaged archive work. Identical retries reuse the
existing receipt when the same release was already selected; later activations
create new events. Never push automatically.

The bundle lives under `testing/bundles/{release component}/` and contains only
the manifested GeoCSV files. It does not enter the frozen candidate, instrument
manifest or scientific report. Receipts with `bundle_filename` bind its fixed
name; recording checks member bytes against existing manifest hashes. Recovery
for receipts without a bundle is unchanged. `--plan` does not create a bundle.

The Worker support for bundles, auxiliary reports and release directories was
deployed on 2026-11-03. Live directory GET/HEAD and pinned downloads of existing
payloads passed. Publication still verifies every newly uploaded object over
HTTPS before activation. Existing hosted snapshots are not backfilled
automatically; further Worker deployments and uploads require authorization.

Remote publication and local Git recording are separate transactions. A local
recording failure exits 2 with `published; local recording incomplete`. Its
receipt supports network-free recovery:

```bash
.venv/bin/python scripts/geocsv/publish_snapshot.py \
  --record-only "$MERMAID/publisher/geocsv/testing/publications/RECEIPT.json"
```

Recovery checks archived artifact hashes and commits the existing event; it does
not revalidate against a subsequently changed live source or republish remotely.
Ordinary prepublication failures exit 1. An ambiguous activation/HTTP failure
exits 2 with an unconfirmed-outcome message and requires inspecting remote state
before retrying. Identical immutable retries
reuse objects; conflicts never overwrite them.

## Verification and current status

Run the README's unit-test command for scientific comparisons, input/evidence
tampering, clean source revisions, dedicated archives, transfer ordering,
testing isolation, configuration precedence and recording recovery.
Tests use disposable fixtures and mocked publication transport.

The website [runbook](../../../bathymetrix-site/docs/geocsv-hosting.md) records
current deployment status. [Artifact-bound evidence](evidence.md) identifies
full-corpus validation and the selected hosted snapshot; those scopes have
separate manifests and reports. Acceptance never transfers to changed bytes.

See [publication reports](publication-reports.md) for the current mandatory
coverage, clash-report contract, report names, diff policy and explicit overrides.
