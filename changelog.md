# Changelog

## 0.13.0

- Require MERMAID GeoCSV 1.0.0-rc4 with `record_type` as the first column and consumer 0.35.0 or newer.
- Use the initial comparison baseline for the first rc4 testing snapshot.

## 0.10.0

- Require MERMAID GeoCSV 1.0.0-rc3 and consumer 0.31.0 or newer.
- Establish the initial rc3 comparison baseline explicitly.

## 0.9.0

- Stage and validate MERMAID GeoCSV 1.0.0-rc2 snapshots.
- Check waveform associations, GPS time bounds, SAC exports and producer clashes.
- Bind validation report schema 6 to the staged files and exact validator code.
- Compare exact source rows between snapshots.
