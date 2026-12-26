# PPHC audit of GeoCSV publication and scientific acceptance

**2026-12-01 · mermaid-publisher 0.9.0 · revision `0d6cc0a6968e9b712fc5a71bc029164625581d96`**

**The published testing result reproduced.** The validator re-read every included original MiniSEED/SAC pair, associated the MiniSEED through the public consumer API, wrote scratch SAC files and compared them with the independent SAC files. The fresh report and the downloaded public report agreed in every JSON field except the two run timestamps. This establishes reproducibility for these bytes, their recorded software and the specified comparisons. Absolute UTC accuracy, underwater position, physical amplitude calibration and merged-window geography require other evidence.

## Evidence chain

| Artifact or check | Verified value |
| --- | --- |
| Literal testing release | `2026-11-20T19:43:25.083000Z`, schema 1.0.0-rc2 |
| Protected processed revision | `63db32772065c606e3e61ee954e564bb1d71f9f6` |
| Published manifest SHA-256 | `f7dc4b46c4634e734189bd12d3c68f78f73fbec23dbaa52b0ba711453b9ff3b3` |
| Published schema-6 validation SHA-256 | `d55a7fd405bb7dd2eb77bed50caa23f9a6a724b7e88be59bc0c7da0c95245d46` |
| Fresh scratch validation SHA-256 | `926a42891f0d2f795cba19786c4bb9966eb028f8a159b437a96c02a397adc31e` |
| Comparison SHA-256 | `8e6247182415003c4b6d3555b2940e592bafa93d1354d004baee0831c5ea81df` |
| Scoped archive commit containing publication receipt | `5cf14d1d2bfcb1671fa5dbc2c9294fa93c4270b1` |
| Inventory | 103 included instruments, 9 recordless exclusions, 86,828 fingerprinted input files in the validation inventory |
| Original waveform coverage | 43,311 MiniSEED and 43,311 SAC files, 43,311 passing pairs, 43,294 distinct waveform rows, zero missing, failed, unsupported or unexamined pairs |

The read-only acceptance gate also passed on the **original archived report** against the current source and code. The audit compared all pair IDs, source indices and physical line numbers with the separately recorded November consumer run. It verified all 206 archived mapping/diff hashes against the public comparison and every mapping entry against validation coverage. The two programs use the same consumer API, so agreement between them establishes consistency of orchestration and inventory. [Validation](../../scripts/geocsv/validate_snapshot.py#L87) · [Gate](../../scripts/geocsv/gate_snapshot.py#L262) · [Published comparison](https://bathymetrix.com/geocsv/testing/releases/2026-11-20T19-43-25.083000Z/comparison.json)

## Contract findings

**Acceptance checks one numeric limit less thoroughly than its documentation claims.** Every pair must have passed strict association, which enforces the rate bound in the consumer. The gate also checks that the reported rate difference is finite and nonnegative and recalculates the report maxima. Its per-pair numerical check applies the time limit, but omits a corresponding upper bound for `association_rate_error_hz`. The acceptance description promises consistency with the versioned limits. The largest actual rate difference in both full runs was 0.000003433213 Hz, inside the 0.00001 Hz limit. This is a discrepancy in the independent evidence check, with no observed out-of-limit pair. Agree how to express the consumer's inclusive floating-point endpoint convention in the gate and test that boundary before claiming an independent rate-limit check. [Gate measurements](../../scripts/geocsv/gate_snapshot.py#L231) · [Documented acceptance](validation.md#acceptance) · [Consumer rate comparison](../../../mermaid-geocsv/src/mermaid/geocsv/_associate.py#L379)

**Two documentation statements need correction.** The evidence index still asks for full-corpus rc2 evidence to be recorded after a rebuild. The dated archive and public objects above supply that evidence. The validation reference also describes depth/elevation errors in metres. The report records `depth_error_m` and a Boolean elevation check. Rc2 requires undefined exported elevation and zero in the producer SAC reference. There is no numerical elevation residual between them. Both are documentation issues with specific existing evidence. [Evidence index](evidence.md) · [Report protocol](validation.md#acceptance) · [Executable comparison](../../scripts/geocsv/validate_snapshot.py#L79)

**Publication ordering and scope held for the evidence examined.** Source inspection and the 111-test fixture suite cover serial-to-station inventory, exact-byte staging, recordless exclusions, source stability, report binding, transfer, conditional latest activation, scoped local recording and recovery. The implementation uploads pinned objects, verifies their public bytes and pinned client fetches, rechecks evidence, then attempts the conditional latest update. The audit exercised live reads, the validator and the gate. Historical transfer and activation are evidenced by the archived receipt and current public state. [Creation](../../scripts/geocsv/create_snapshot.py#L40) · [Transfer](../../scripts/geocsv/publish_snapshot.py#L199) · [Hosting checks](../../../bathymetrix-site/docs/geocsv-pphc-scientific-fitness-audit-2026-12-01.md)

## Scientific fitness of a passing report

1. **The paired SAC is a separate file with shared scientific ancestry.** The largest original-pair time offset in association was 1 µs. The largest first-sample difference from the SAC reference was also 1 µs. Counts agreed exactly, and reference sample intervals differed by at most one float32 ULP. Both originals and the GeoCSV can inherit the same clock correction, chosen acquisition frequency, trajectory and pressure conversion. Those residuals measure agreement between representations. Assess timing with independent acquisition evidence, position against independent observations, and pressure-derived depth against an appropriate physical reference. [Comparison implementation](../../scripts/geocsv/validate_snapshot.py#L21) · [Producer audit with timing and location examples](../../../automaid/docs/pphc-scientific-fitness-audit-2026-12-01.md)
2. **Zero sample error has a specified representation.** Across all 43,311 original MiniSEED files, the audit separately compared each int32 sample with its float32 conversion promoted back to int64. **2,785,327 of 214,323,109 samples** changed in **8,322 files**. Maximum absolute change was 22 counts, first encountered in P0045 `20221111T104851.0045_636F1B60.MER.DET.WLT5`. The archived zero native/reference sample residual compares at SAC float32 precision. Exact-count analyses should use the MiniSEED samples. All original SAC headers in this inventory had SCALE −149400 and MiniSEED-derived ObsPy traces had native calib 1. The consumer export follows native calib. A numeric SCALE or agreement of raw samples does not establish response-corrected pascals. Verify the instrument response and the downstream reader's calibration convention before comparing physical amplitudes. [SAC checks](sac-verification.md) · [Producer calibration review](../../../automaid/docs/scientific-release-review.md#known-issues-and-limitations)
3. **Acceptance covers included originals.** The scope excludes Init/IcCycle waveform paths and spectra. It also starts downstream of producer eligibility and deduplication. The pair/row difference of 17 reflects extra associations to already represented rows. Five producer clash entries in three instruments reported equal raw data payloads with differing header evidence. For example, P0006 row 238 maps three filenames and has two reported values of both FORMAT.SAMPLING_RATE and INFO.TRUE_FS. The publisher checks row/line/filename linkage and source hashes. To judge the acquisition rate, inspect the original MER variants and acquisition environment. To estimate completeness or detection rates, include producer exclusions. [Clash and coverage verification](../../scripts/geocsv/_evidence.py#L27)
4. **Publication diffs and GPS bounds answer narrower questions than their names may suggest.** Against the November 16 predecessor, the 103 instrument diffs contained 65 removed waveform rows and 28 pressure rows replaced on both sides across eight changed instruments. The public comparison records the explicit metadata-change override. Row diffs exclude comments, including producer version and provenance. For scientific reproducibility compare both manifests and the relevant headers even when a row diff is empty. GPS bounds mean the populated row epoch falls inside the instrument-wide GPS time span. This test supplies neither a nearby same-cycle fix nor a constraint on interpolation error. [Row diff](../../scripts/geocsv/_reports.py#L29) · [GPS check](../../scripts/geocsv/_evidence.py#L12)
5. **The validator deliberately does not exercise the merged-window use case.** Every accepted pair has `single_segment` association. Coverage of every original row therefore says nothing directly about the suitability of one location on a merged trace or the persistence of its provenance after export. A real seven-segment P0019 merge gave a 364 m difference between estimated segment-start positions. Use the intended merged workload and its analysis error budget to assess those products. [Consumer experiments](../../../mermaid-geocsv/notes/pphc-scientific-fitness-audit-2026-12-01.md)

## Reproduction

From this repository, use its virtual environment. For the full run, choose a fresh report path outside source, candidate and software checkouts. The audit used Python 3.12.4, consumer 0.30.0 and ObsPy 1.5.1. The full report records the remaining dependency versions and code fingerprints.

```sh
.venv/bin/python -B -m unittest discover -s tests
component=2026-11-20T19-43-25.083000Z
candidate="$MERMAID/publisher/geocsv/testing/snapshots/$component"
scratch=$(mktemp -d)
.venv/bin/python -B scripts/geocsv/validate_snapshot.py \
    --candidate "$candidate" --source-root "$MERMAID/processed" \
    --report "$scratch/validation.json"
```

Compare the parsed scratch JSON against the published validation object. Exclude only `started_utc` and `finished_utc` for the field comparison; each file retains its own hash. The experiment supplies additional evidence for the existing testing snapshot. Production licensing, approval and promotion retain their separate gates.
