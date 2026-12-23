# GeoCSV validation evidence

The publisher binds each candidate and report to exact source bytes, waveform
inventory, tool versions and file hashes. See the [workflow](workflow.md)
and [validation protocol](validation.md).

## Initial rc3 validation

The full-corpus local scientific validation completed on 2026-12-22 using the
new rc3 consumer and publisher. The frozen candidate and report were generated
in a temporary workspace for validation. The independent acceptance gate also passed against the currently installed
consumer and publisher. Publication and archive recording require authorization.

| Evidence | Value |
| --- | --- |
| Schema | MERMAID GeoCSV 1.0.0-rc3 |
| Snapshot ID | `2026-12-22T16:35:42.347000Z` |
| Processed revision | `d5069f4206c0b7e51695bb8131008773146f4701` |
| Automaid revision | `becab2f2efa4bafd868e267d095ed4d9bbadee31` |
| Consumer / publisher | 0.31.0 / 0.10.0 |
| Manifest SHA-256 | `3e7e8a6f2837b6b2d3dc9fa5b413c5f770540226872fd255dc56533697300d0f` |
| Report SHA-256 | `c945c5be2dab87d44950bdb61a409e90e036ee602efa57bc22191c57b63f169e` |
| Instruments | 103 included, 9 recordless exclusions |
| Waveform records | 43,346 |
| MiniSEED/SAC pairs | 43,363 passed |
| Failures, missing, unsupported or unexamined pairs | 0 |

The largest strict association start offset was 1 µs; the largest sample-rate
difference was 0.000003433213 Hz. All exported samples agreed with the original
MiniSEED samples cast to float32 and the independent SAC references. The largest
SAC reference start difference was 1 µs and interval difference was one float32
ULP. Depth differences were zero wherever depth was present.

The [December 1 PPHC audit](pphc-scientific-fitness-audit-2026-12-01.md) records
the earlier rc2 testing evidence.
