"""Full public-API round trips and candidate-bound acceptance, using synthetic originals."""

from copy import deepcopy
from geocsv.schema_helpers import HEADER
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/geocsv"))
from gate_snapshot import AcceptanceError, LIMITS, measured_maxima, require_acceptance
from create_snapshot import create_snapshot as _create_snapshot
from inspect_snapshot import json_bytes
from validate_snapshot import validate_snapshot
from publish_snapshot import require_scientific_acceptance

try:
    import numpy as np
    from obspy import Trace, UTCDateTime, read
    from obspy.io.sac import SACTrace
    from mermaid import geocsv
except ImportError:
    geocsv = None


def create_snapshot(source_root, *args, **kwargs):
    """Emit clean producer evidence for these synthetic test generations."""
    import hashlib
    for geo in Path(source_root).glob('*/geo_DET_REQ.csv'):
        geo.with_name('geocsv-clash.json').write_bytes(json_bytes({
            'schema_version': 1, 'geocsv_sha256': hashlib.sha256(geo.read_bytes()).hexdigest(),
            'clashes': []}))
    return _create_snapshot(source_root, *args, **kwargs)


@unittest.skipIf(geocsv is None, "requires mermaid-geocsv with the ObsPy extra")
class ArchiveValidation(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "processed"
        self.serial = self.source / "serial"
        self.cycle = self.serial / "0001_cycle"
        self.cycle.mkdir(parents=True)
        self.mseed = self.cycle / "20200101T000000.serial.MER.DET.WLT5.mseed"
        self.sac = self.mseed.with_suffix(".sac")
        self.trace = Trace(np.array([1, -2, 3, 5], dtype=np.int32), header={
            "network": "MH", "station": "P0006", "location": "00", "channel": "BDH",
            "starttime": UTCDateTime("2020-01-01T00:00:00Z"), "sampling_rate": 20.0,
        })
        self.trace.write(str(self.mseed), format="MSEED")
        reference = SACTrace.from_obspy_trace(self.trace, keep_sac_header=False)
        reference.stla = 12.345678
        reference.stlo = -150.123456
        reference.stdp = 100
        reference.stel = 0
        reference.write(str(self.sac))
        self.geo = self.serial / "geo_DET_REQ.csv"
        self.geo.write_text(HEADER +
            "waveform,,2020-01-01T00:00:00.000000Z,MH,P0006,00,BDH,Q,,,,,12.345678,-150.123456,10000,,20,4,,0,synthetic.MER\n" +
            "gps,2019-12-31T00:00:00.000000Z,,MH,P0006,,,,12,-150,,,,,,,,,,,synthetic.LOG\n" +
            "gps,2020-01-02T00:00:00.000000Z,,MH,P0006,,,,12,-150,,,,,,,,,,,synthetic.LOG\n")
        self.inventory = self.root / "instruments.csv"
        self.inventory.write_text("instrument_serial,instrument_id\nserial,P0006\n")
        self.work = self.root / "publication"
        self.candidate = create_snapshot(self.source, self.work, self.inventory)
        self.report_path = self.work / "testing/validation/validation.json"

    def validate(self):
        return validate_snapshot(self.candidate, self.source, self.report_path, batch_size=2)

    def test_complete_public_api_validation_and_acceptance(self):
        before = {p: p.read_bytes() for p in (self.geo, self.mseed, self.sac)}
        report = self.validate()
        self.assertEqual(report["status"], "passed", report["failures"])
        self.assertEqual(report["summary"]["passed"], 1)
        self.assertIn("_verify_sac.py", report["software"]["publisher_code_sha256"])
        accepted = require_scientific_acceptance(self.candidate, self.report_path, self.source)
        self.assertEqual(accepted, report)
        self.assertEqual(report["pairs"][0]["association"]["type"], "single_segment")
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)
        self.assertFalse(list(self.report_path.parent.glob("sac-exports-*")))
        self.assertNotIn(str(self.root), self.report_path.read_text())

    def test_rc3_snapshot_validates_source_times_and_undefined_export_elevation(self):
        report = self.validate()
        self.assertEqual(report["status"], "passed", report["failures"])
        self.assertEqual(report["instruments"][0]["coverage"][0]["source_index"], 0)
        self.assertTrue(report["pairs"][0]["checks"]["elevation"])
        self.assertNotIn("elevation_error_m", report["pairs"][0]["measurements"])
        self.assertEqual(require_acceptance(self.candidate, self.report_path, self.source), report)

        report["pairs"][0]["measurements"]["elevation_error_m"] = 0
        report["maxima"] = measured_maxima(report["pairs"])
        self.report_path.write_bytes(json_bytes(report))
        with self.assertRaisesRegex(AcceptanceError, "incomplete scientific measurements"):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_arbitrary_success_flag_and_unsupported_version_rejected(self):
        self.report_path.parent.mkdir(parents=True)
        for report in ({"passed": True}, {"schema": "bathymetrix-geocsv-archive-validation", "schema_version": 999}):
            self.report_path.write_bytes(json_bytes(report))
            with self.assertRaises(AcceptanceError):
                require_acceptance(self.candidate, self.report_path, self.source)

    def test_gps_time_bounds_block_validation_and_acceptance(self):
        self.geo.write_text(self.geo.read_text().replace(
            '2019-12-31T00:00:00.000000Z', '2020-01-01T00:00:00.000001Z'))
        self.candidate = create_snapshot(self.source, self.root / 'gps-bounds', self.inventory)
        report = self.validate()
        self.assertEqual(report['status'], 'failed')
        self.assertEqual(report['pairs'][0]['status'], 'passed')
        self.assertIn('outside GPS time bounds', str(report['failures']))
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_mutated_evidence_rejected_without_trusting_passed_flag(self):
        valid = self.validate()
        variants = []
        def change(path, value):
            variant = deepcopy(valid)
            target = variant
            for key in path[:-1]:
                target = target[key]
            target[path[-1]] = value
            variants.append(variant)
        change(["candidate", "manifest_sha256"], "0" * 64)
        change(["release_id"], "different")
        change(["pairs"], [])
        change(["pairs", 0, "checks", "latitude"], False)
        change(["pairs", 0, "checks", "latitude"], 1)
        change(["pairs", 0, "measurements", "start_reference_ns"], 1001)
        change(["pairs", 0, "measurements", "interval_reference_ulps"], 2)
        change(["pairs", 0, "measurements"], {})
        change(["summary", "passed"], 100)
        change(["maxima"], {})
        change(["limits", "sac_start_comparison_ns"], 1000000)
        change(["software", "obspy"], "other")
        change(["software", "publisher_code_sha256", "_verify_sac.py"], "0" * 64)
        change(["source_files"], [])
        change(["instruments"], [])
        change(["failures"], [{"detail": "failed"}])
        for variant in variants:
            self.report_path.write_bytes(json_bytes(variant))
            with self.subTest(variant=len(variant)), self.assertRaises(AcceptanceError):
                require_acceptance(self.candidate, self.report_path, self.source)

    def test_changed_candidate_or_source_after_validation_blocks_publication(self):
        self.validate()
        content = self.mseed.read_bytes()
        self.mseed.write_bytes(content + b"changed")
        with self.assertRaisesRegex(AcceptanceError, "fingerprints"):
            require_acceptance(self.candidate, self.report_path, self.source)
        self.mseed.write_bytes(content)
        candidate_file = self.candidate / "P0006.geocsv"
        candidate_file.write_bytes(candidate_file.read_bytes() + b"#comment edit\n")
        with self.assertRaises(ValueError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_missing_pair_reports_and_blocks(self):
        self.sac.unlink()
        report = self.validate()
        self.assertEqual(report["summary"]["missing"], 1)
        self.assertEqual(report["status"], "failed")
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_reference_interval_one_ulp_passes_two_ulps_fail(self):
        original = SACTrace.read(str(self.sac))
        for steps in (1, 2):
            reference = original.copy()
            value = np.float32(original.delta)
            for _ in range(steps):
                value = np.nextafter(value, np.float32(np.inf))
            reference.delta = value
            reference.write(str(self.sac))
            report = self.validate()
            self.assertEqual(report["pairs"][0]["measurements"]["interval_reference_ulps"], steps)
            self.assertEqual(report["pairs"][0]["measurements"]["interval_native_error_seconds"], 0)
            self.assertTrue(report["pairs"][0]["checks"]["samples_reference"])
            if steps == 1:
                self.assertEqual(report["status"], "passed", report["failures"])
                require_acceptance(self.candidate, self.report_path, self.source)
            else:
                self.assertEqual(report["status"], "failed")
                with self.assertRaises(AcceptanceError):
                    require_acceptance(self.candidate, self.report_path, self.source)
            self.report_path.unlink()

    def test_association_sample_and_coordinate_failures_are_not_widened(self):
        original = self.sac.read_bytes()
        for field in ("data", "stla"):
            reference = SACTrace.read(str(self.sac))
            if field == "data":
                reference.data = reference.data + 1
            else:
                reference.stla = reference.stla + 1
            reference.write(str(self.sac))
            report = self.validate()
            self.assertEqual(report["status"], "failed")
            expected = "samples_reference" if field == "data" else "latitude"
            self.assertFalse(report["pairs"][0]["checks"][expected])
            self.assertEqual(report["limits"], LIMITS)
            self.report_path.unlink()
            self.sac.write_bytes(original)
        trace = read(str(self.mseed))[0]
        trace.stats.starttime += 1
        trace.write(str(self.mseed), format="MSEED")
        report = self.validate()
        self.assertFalse(report["pairs"][0]["checks"]["strict_association"])
        self.assertEqual(report["status"], "failed")

    def test_unsupported_waveforms_are_reported_spectra_not_counted(self):
        (self.cycle / "outside_scope.mhpsd").write_bytes(b"not a waveform input")
        (self.cycle / "unknown.seed").write_bytes(b"unsupported waveform")
        report = self.validate()
        self.assertEqual(report["summary"]["unsupported_files"], 1)
        self.assertEqual(report["status"], "failed")
        self.assertFalse(any("mhpsd" in item["filename"] for item in report["source_files"]))

    def test_recordless_instrument_is_accounted_locally_and_not_staged(self):
        empty = self.source / "empty"
        empty.mkdir()
        (empty / "geo_DET_REQ.csv").write_text(HEADER)
        self.inventory.write_text(self.inventory.read_text() + "empty,R0060\n")
        self.candidate = create_snapshot(self.source, self.root / "empty-work", self.inventory)
        self.assertFalse((self.candidate / "R0060.geocsv").exists())
        local = self.candidate.parent.parent / "staging" / self.candidate.name / "inventory.json"
        sidecar = json.loads(local.read_text())
        self.assertEqual(next(item for item in sidecar["instruments"] if item["instrument_id"] == "R0060")["reason"], "no data records")
        report = self.validate()
        self.assertEqual(report["staging"]["excluded_recordless"], 1)
        self.assertEqual(report["status"], "passed", report["failures"])
        require_acceptance(self.candidate, self.report_path, self.source)
        (empty / "hidden.mseed").write_bytes(self.mseed.read_bytes())
        with self.assertRaisesRegex(AcceptanceError, "unexamined waveforms"):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_geo_read_failure_keeps_waveforms_explicitly_unexamined(self):
        with patch.object(geocsv, "read", side_effect=ValueError("invalid GeoCSV")):
            report = self.validate()
        self.assertEqual(report["summary"]["unexamined"], 1)
        self.assertEqual(report["status"], "failed")
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_req_missing_pressure_remains_undefined(self):
        self.geo.write_text(self.geo.read_text().replace(",Q,,,,,12.345678,-150.123456,10000,", ",D,,,,,12.345678,-150.123456,,"))
        reference = SACTrace.read(str(self.sac))
        reference.stdp = None
        reference.write(str(self.sac))
        # Rebuild in a separate workspace because the timestamp identity is unchanged.
        self.candidate = create_snapshot(self.source, self.root / "req-work", self.inventory)
        report = self.validate()
        self.assertEqual(report["status"], "passed", report["failures"])
        self.assertIsNone(report["pairs"][0]["measurements"]["depth_error_m"])
        require_acceptance(self.candidate, self.report_path, self.source)

    def test_full_and_selected_batches_have_independent_complete_acceptance(self):
        second = self.source / "second"
        second.mkdir()
        second_geo = second / "geo_DET_REQ.csv"
        second_geo.write_text(self.geo.read_text().replace("P0006", "P0045"))
        trace = self.trace.copy()
        trace.stats.station = "P0045"
        trace.write(str(second / self.mseed.name), format="MSEED")
        reference = SACTrace.read(str(self.sac))
        reference.kstnm = "P0045"
        second_sac = second / self.sac.name
        reference.write(str(second_sac))
        self.inventory.write_text(self.inventory.read_text() + "second,P0045\n")
        full = create_snapshot(self.source, self.root / "full-check", self.inventory)
        full_report = self.root / "full-check/testing/validation/full.json"
        report = validate_snapshot(full, self.source, full_report)
        self.assertEqual(report["summary"]["passed"], 2, report["failures"])
        require_acceptance(full, full_report, self.source)

        selected = create_snapshot(self.source, self.root / "selected-check", self.inventory,
                                   instruments=["P0006"])
        selected_report = self.root / "selected-check/testing/validation/selected.json"
        report = validate_snapshot(selected, self.source, selected_report)
        self.assertEqual(report["summary"]["passed"], 1, report["failures"])
        self.assertEqual([item["instrument_id"] for item in report["instruments"]], ["P0006"])
        self.assertTrue(all(item["instrument_id"] == "P0006" for item in report["source_files"]))
        require_acceptance(selected, selected_report, self.source)
        with self.assertRaisesRegex(AcceptanceError, "different manifest"):
            require_acceptance(selected, full_report, self.source)
        # Ordinary source directories can change outside the selected batch.
        second_sac.write_bytes(second_sac.read_bytes() + b"changed outside selection")
        require_acceptance(selected, selected_report, self.source)
        with self.assertRaisesRegex(AcceptanceError, "fingerprints"):
            require_acceptance(full, full_report, self.source)
        staging = selected.parent.parent / "staging" / selected.name / "inventory.json"
        inventory = json.loads(staging.read_bytes())
        inventory["instrument_ids"].append("P0045")
        staging.write_bytes(json_bytes(inventory))
        with self.assertRaisesRegex(AcceptanceError, "frozen instrument selection"):
            require_acceptance(selected, selected_report, self.source)

    def test_create_and_validate_cli_need_no_git_archive_or_publication(self):
        workspace = self.root / "temporary-check"
        scripts = Path(__file__).resolve().parents[2] / "scripts/geocsv"
        created = subprocess.run([
            sys.executable, "-B", str(scripts / "create_snapshot.py"),
            "--source-root", str(self.source), "--workspace", str(workspace),
            "--inventory", str(self.inventory), "--instruments", "P0006",
        ], capture_output=True, text=True)
        self.assertEqual(created.returncode, 0, created.stderr)
        candidate = Path(created.stdout.strip())
        report_path = workspace / "testing/validation/check.json"
        checked = subprocess.run([
            sys.executable, "-B", str(scripts / "validate_snapshot.py"),
            "--candidate", str(candidate), "--source-root", str(self.source),
            "--report", str(report_path),
        ], capture_output=True, text=True)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        require_acceptance(candidate, report_path, self.source)
        self.assertFalse((workspace / ".git").exists())
        self.assertFalse((workspace / "testing/publications").exists())
        self.assertFalse(any(path.suffix in {".mseed", ".sac"} for path in workspace.rglob("*")))


    def test_unmatched_recording_without_either_waveform_blocks(self):
        self.mseed.unlink()
        self.sac.unlink()
        report = self.validate()
        self.assertEqual(report['status'], 'failed')
        self.assertIn('unmatched Recording', str(report['failures']))
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_one_mseed_with_two_eligible_rows_blocks(self):
        row = next(line for line in self.geo.read_text().splitlines()
                   if line.startswith('waveform,'))
        self.geo.write_text(self.geo.read_text() + row.replace('00:00:00.000000Z', '00:00:00.000001Z') + '\n')
        self.candidate = create_snapshot(self.source, self.root / 'ambiguous', self.inventory)
        report = self.validate()
        self.assertEqual(report['status'], 'failed')
        self.assertIn('ambiguous', str(report['failures']))
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_clash_filenames_verified_without_mer_header_interpretation(self):
        producer = self.serial / 'geocsv-clash.json'
        content = json.loads(producer.read_text())
        content['clashes'] = [{'source_index': 0, 'source_line': len(HEADER.splitlines()) + 1,
            'mseed_filenames': [self.mseed.name],
            'header_differences': [{'field': 'opaque producer field'}]}]
        producer.write_bytes(json_bytes(content))
        self.candidate = _create_snapshot(self.source, self.root / 'clashes', self.inventory)
        report = self.validate()
        self.assertEqual(report['status'], 'passed', report['failures'])
        self.assertEqual(report['instruments'][0]['clash_report']['content'], content)
        require_acceptance(self.candidate, self.report_path, self.source)
        content['clashes'][0]['mseed_filenames'] = ['wrong.mseed']
        producer.write_bytes(json_bytes(content))
        with self.assertRaises(AcceptanceError):
            require_acceptance(self.candidate, self.report_path, self.source)

    def test_missing_clash_report_blocks(self):
        (self.candidate / 'P0006.clash.json').unlink()
        report = self.validate()
        self.assertEqual(report['status'], 'failed')

    def test_many_originals_may_cover_one_row(self):
        repeated = self.cycle / self.mseed.name.replace('.MER.', '.MER1.')
        repeated.write_bytes(self.mseed.read_bytes())
        repeated.with_suffix('.sac').write_bytes(self.sac.read_bytes())
        report = self.validate()
        self.assertEqual(report['status'], 'passed', report['failures'])
        self.assertEqual(len(report['instruments'][0]['coverage'][0]['mseed_filenames']), 2)
        require_acceptance(self.candidate, self.report_path, self.source)


    def test_excluded_files_are_not_opened_fingerprinted_or_counted(self):
        for name in ('0002IcCycle', '0003iccycle', '0004Init', '0005iNiT'):
            excluded = self.serial / name / 'nested'
            excluded.mkdir(parents=True)
            (excluded / 'bad.mseed').write_bytes(b'not a waveform')
            (excluded / 'bad.sac').write_bytes(b'not a waveform')
            (excluded / 'bad.seed').write_bytes(b'unsupported')
        named = self.cycle / 'excluded-IcCycle.mseed'
        named.write_bytes(b'not a waveform')
        (self.cycle / 'excluded-iNiT.mseed').write_bytes(b'not a waveform')
        report = self.validate()
        self.assertEqual(report['status'], 'passed', report['failures'])
        self.assertEqual(report['summary']['pairs'], 1)
        self.assertEqual(report['summary']['unsupported_files'], 0)
        self.assertFalse(any(marker in (x['directory'] + '/' + x['filename']).casefold()
                             for x in report['source_files'] for marker in ('iccycle', 'init')))
        named.write_bytes(b'changed excluded bytes')
        require_acceptance(self.candidate, self.report_path, self.source)

    def test_iccycle_only_waveform_does_not_waive_recording_coverage(self):
        excluded = self.serial / '0002IcCycle'
        excluded.mkdir()
        self.mseed.rename(excluded / self.mseed.name)
        self.sac.rename(excluded / self.sac.name)
        report = self.validate()
        self.assertEqual(report['summary']['pairs'], 0)
        self.assertEqual(report['status'], 'failed')
        self.assertIn('unmatched Recording', str(report['failures']))

    def test_init_only_waveform_does_not_waive_recording_coverage(self):
        excluded = self.serial / '0000iNiT'
        excluded.mkdir()
        self.mseed.rename(excluded / self.mseed.name)
        self.sac.rename(excluded / self.sac.name)
        report = self.validate()
        self.assertEqual(report['summary']['pairs'], 0)
        self.assertEqual(report['status'], 'failed')
        self.assertIn('unmatched Recording', str(report['failures']))

    def test_recordless_exclusion_ignores_iccycle_and_init_files(self):
        empty = self.source / 'empty'
        excluded = empty / '0001IcCycle'
        excluded.mkdir(parents=True)
        (empty / 'geo_DET_REQ.csv').write_text(HEADER)
        (excluded / 'unexamined.mseed').write_bytes(b'ignored')
        init = empty / '0000iNiT'
        init.mkdir()
        (init / 'unexamined.mseed').write_bytes(b'ignored')
        self.inventory.write_text(self.inventory.read_text() + 'empty,R0060\n')
        self.candidate = create_snapshot(self.source, self.root / 'recordless-iccycle', self.inventory)
        report = self.validate()
        self.assertEqual(report['status'], 'passed', report['failures'])
        self.assertEqual(report['staging']['excluded_recordless'], 1)
        require_acceptance(self.candidate, self.report_path, self.source)


if __name__ == "__main__":
    unittest.main()
