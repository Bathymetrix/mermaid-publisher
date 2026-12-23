#!/usr/bin/env python3
"""Freeze a GeoCSV snapshot in a local workspace; never edit sources."""

import argparse
import csv
import os
import shutil
import tempfile
from pathlib import Path
from urllib.parse import quote

from inspect_snapshot import (
    check_instrument, check_manifest, fingerprint, inspect_source_geocsv, json_bytes,
    read_json, release_component, require_external_workspace, verify_candidate,
    source_provenance,
)


def read_inventory(path):
    """Require an explicit reviewed serial-to-instrument mapping, without guessing."""
    mapping = {}
    instruments = set()
    with Path(path).open(encoding="utf-8", newline="") as stream:
        rows = csv.DictReader(stream)
        if rows.fieldnames != ["instrument_serial", "instrument_id"]:
            raise ValueError("inventory columns must be instrument_serial,instrument_id")
        for row in rows:
            serial = row["instrument_serial"]
            instrument = check_instrument(row["instrument_id"])
            check_instrument(serial)
            if serial in mapping or instrument in instruments:
                raise ValueError(f"duplicate serial or instrument: {serial}, {instrument}")
            mapping[serial] = instrument
            instruments.add(instrument)
    if not mapping:
        raise ValueError("empty instrument inventory")
    return mapping


def create_snapshot(source_root, workspace, inventory_path, previous_manifest=None, *, instruments=None, allow_metadata_changes=False):
    source_root = Path(source_root).resolve(strict=True)
    workspace = require_external_workspace(workspace, source_root)
    provenance = source_provenance(source_root)
    mapping = read_inventory(inventory_path)
    discovered = {path.parent.name for path in source_root.glob("*/geo_DET_REQ.csv")}
    missing = set(mapping) - discovered
    unlisted = discovered - set(mapping)
    if missing or unlisted:
        raise ValueError(f"incomplete inventory: missing sources={sorted(missing)}, unlisted serials={sorted(unlisted)}")
    selected = None
    if instruments is not None:
        selected = [check_instrument(value) for value in instruments]
        if not selected or len(set(selected)) != len(selected):
            raise ValueError("instrument selection must be nonempty and contain no duplicates")
        unknown = set(selected) - set(mapping.values())
        if unknown:
            raise ValueError(f"unknown selected instruments: {sorted(unknown)}")
        selected.sort()
        mapping = {serial: instrument for serial, instrument in mapping.items() if instrument in selected}
    if previous_manifest:
        previous = check_manifest(read_json(previous_manifest))
        missing_ids = {entry["instrument_id"] for entry in previous} - set(mapping.values())
        if missing_ids and not allow_metadata_changes:
            raise ValueError(f"previously published instruments missing: {sorted(missing_ids)}")
    workspace.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".candidate-", dir=workspace) as temporary:
        candidate = Path(temporary)
        entries = []
        inputs = []
        release = None
        for serial, instrument in sorted(mapping.items(), key=lambda pair: pair[1]):
            source = source_root / serial / "geo_DET_REQ.csv"
            resolved = source.resolve(strict=True)
            if source.is_symlink() or source_root not in resolved.parents:
                raise ValueError(f"source escapes processed root: {source}")
            before = source.stat()
            created, record_count = inspect_source_geocsv(source, instrument)
            if not record_count:
                size, checksum = fingerprint(source)
                inputs.append({"instrument_id": instrument, "source_path": f"{serial}/geo_DET_REQ.csv",
                               "status": "excluded_recordless", "reason": "no data records",
                               "created": created, "size_bytes": size, "sha256": checksum})
                continue  # Never copy a recordless payload into a candidate.
            clash = source.with_name('geocsv-clash.json')
            if clash.exists():
                if clash.is_symlink():
                    raise ValueError('producer clash report cannot be a symlink')
                shutil.copyfile(clash, candidate / f"{instrument}.clash.json")
            target = candidate / f"{instrument}.csv"
            with source.open("rb") as reader, target.open("xb") as writer:
                shutil.copyfileobj(reader, writer, length=1024 * 1024)
            after = source.stat()
            if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
                raise ValueError(f"source changed during staging: {source}")
            copied_created, copied_count = inspect_source_geocsv(target, instrument)
            if copied_created != created or copied_count != record_count:
                raise ValueError(f"source changed during staging: {source}")
            if release is not None and created != release:
                raise ValueError(f"mixed #created timestamps: {release!r} and {created!r}")
            release = created
            size, checksum = fingerprint(target)
            entries.append({
                "instrument_id": instrument, "filename": target.name,
                "size_bytes": size, "sha256": checksum,
                "provenance": {"source_path": f"{serial}/geo_DET_REQ.csv"},
            })
            inputs.append({"instrument_id": instrument, "source_path": f"{serial}/geo_DET_REQ.csv",
                           "status": "included", "size_bytes": size, "sha256": checksum})
        if not entries:
            raise ValueError(f"no publishable GeoCSV data records; exclusions: {inputs}")
        if previous_manifest:
            missing_ids = {entry["instrument_id"] for entry in previous} - {entry["instrument_id"] for entry in entries}
            if missing_ids and not allow_metadata_changes:
                raise ValueError(f"previously published instruments became recordless: {sorted(missing_ids)}")
        if source_provenance(source_root) != provenance:
            raise ValueError("source Git revision changed during staging")
        provenance_payload = json_bytes(provenance)
        (candidate / "source_provenance.json").write_bytes(provenance_payload)
        manifest = {"release_id": release, "testing_only": True, "files": entries}
        check_manifest(manifest)
        payload = json_bytes(manifest)
        (candidate / "manifest.json").write_bytes(payload)
        collection = workspace / "testing" if manifest["testing_only"] else workspace
        snapshots = collection / "snapshots"
        snapshots.mkdir(parents=True, exist_ok=True)
        destination = snapshots / release_component(release)
        historical = snapshots / quote(release, safe="")
        if historical != destination and historical.exists():
            raise ValueError("unsupported encoded snapshot directory; select a new release identity")
        if destination.exists():
            verify_candidate(destination)
            if (destination / "manifest.json").read_bytes() != payload:
                raise FileExistsError(f"conflicting immutable snapshot: {destination}")
            if (destination / "source_provenance.json").read_bytes() != provenance_payload:
                raise FileExistsError(f"conflicting immutable source provenance: {destination}")
            for path in candidate.glob('*.clash.json'):
                if not (destination / path.name).exists() or path.read_bytes() != (destination / path.name).read_bytes():
                    raise FileExistsError('conflicting immutable producer clash evidence')
            write_staging_inventory(collection, manifest, inputs, selected)
            return destination
        # Rename the whole candidate only when complete. No partial frozen release.
        # A concurrent creator cannot replace an existing nonempty directory.
        os.rename(candidate, destination)
    verify_candidate(destination)
    write_staging_inventory(collection, manifest, inputs, selected)
    return destination


def write_staging_inventory(workspace, manifest, inputs, selected=None):
    """Retain complete input/exclusion accounting locally, separate from published bytes."""
    path = workspace / "staging" / release_component(manifest["release_id"]) / "inventory.json"
    value = {"schema_version": 1, "release_id": manifest["release_id"], "instruments": inputs}
    if selected is not None:
        value.update(schema_version=2, instrument_ids=selected)
    payload = json_bytes(value)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != payload:
            raise FileExistsError(f"conflicting local staging inventory: {path}")
    else:
        with path.open("xb") as stream:
            stream.write(payload)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", required=True, type=Path)
    parser.add_argument("--workspace", required=True, type=Path,
                        help="base workspace; testing_only snapshots are created under its testing/ subdirectory")
    parser.add_argument("--inventory", type=Path,
                        help="reviewed CSV mapping; defaults to instruments.csv in MERMAID_PUBLISHER_GEOCSV_CONFIG")
    parser.add_argument("--instruments", nargs="+", metavar="ID",
                        help="freeze only these instrument IDs; omitted means every source instrument")
    parser.add_argument('--allow-metadata-changes', action='store_true',
                        help='allow missing previous instruments during local staging; publication still gates changes')
    parser.add_argument("--previous-manifest", type=Path,
                        help="required operationally after first publication to detect missing instruments")
    args = parser.parse_args()
    try:
        config_directory = os.environ.get("MERMAID_PUBLISHER_GEOCSV_CONFIG")
        inventory = args.inventory or (Path(config_directory).expanduser() / "instruments.csv"
                                       if config_directory else None)
        if inventory is None:
            raise ValueError("supply --inventory or set MERMAID_PUBLISHER_GEOCSV_CONFIG")
        candidate = create_snapshot(args.source_root, args.workspace, inventory, args.previous_manifest,
                                    instruments=args.instruments, allow_metadata_changes=args.allow_metadata_changes)
        print(candidate)
        sidecar = candidate.parent.parent / "staging" / candidate.name / "inventory.json"
        excluded = [item["instrument_id"] for item in read_json(sidecar)["instruments"] if item["status"] == "excluded_recordless"]
        if excluded:
            print(f"Not staged (no data records): {', '.join(excluded)}; local accounting: {sidecar}")
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"Snapshot not created: {exc}\n")


if __name__ == "__main__":
    main()
