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

## December 23 CSV testing publication

The complete processed rebuild was compared with its December 22 predecessor
before publication. Both revisions contained 298,570 tracked files, including
43,432 MiniSEED files, 43,432 SAC files and 57,540 spectrum files with identical
Git blobs. All 448 GeoCSV files had identical column headers and data records;
112 audit filenames changed to `.csv`. The remaining differences were the
creation timestamp, producer version, corresponding clash-report checksums,
generated Plotly identifiers and KML style colors. The full validation report
also reproduced the preceding report's 86,726 waveform source fingerprints,
43,363 pair results, 43,346 Recording-row coverage entries and all measured maxima.

| Evidence | Value |
| --- | --- |
| Schema | MERMAID GeoCSV 1.0.0-rc3 |
| Snapshot ID | `2026-12-23T04:37:49.804000Z` |
| Processed revision | `9748f8098fe14bb1021ccfa167eaa5a0fb255651` |
| Automaid revision | `522e2f67569dd02eee671f571a7e9c6016369407` (v4.12.1) |
| Consumer revision | `42e8c824ca308bdc1fc8866c540c7e0804549fd4` (0.31.0) |
| Publisher revision | `d009dd37528d80b9f620e11e45bb62fe4a4d7ce8` (0.11.0) |
| Worker revision | `686f83dfb897d49a2cbfde8dd94e19a29ed4f4fd` |
| Manifest SHA-256 | `4f8da2359ffe64902cbeb1327a043153a7010fec2e5b43af3af7fac90f9f3e36` |
| Report SHA-256 | `d2d9d0a90cd016558327f10051b4de3f73b56d2596b27c13718fb2f92c906868` |
| Bundle SHA-256 | `254358bafd27c9c824c287a274dedcc4b2f79abb145ef8bb1af4bab6bd6d5a55` |
| Instruments | 103 included, 9 recordless exclusions |
| Waveform records / passed pairs | 43,346 / 43,363 |
| Failures, missing, unsupported or unexamined pairs | 0 |
| Publication archive commit | `098762d18c002d397b982e32ca3969b5d62fb9eb` |

The publication receipt records completion at `2026-12-23T06:32:33.030454Z`
following Worker deployment, scientific acceptance and public byte verification. It
establishes the initial `.csv` comparison baseline with a null predecessor.
The [pinned testing snapshot](https://bathymetrix.com/geocsv/testing/releases/2026-12-23T04-37-49.804000Z/)
contains 103 instrument CSVs and their verified bundle. Production remains inactive.
