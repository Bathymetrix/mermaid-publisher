"""Offline publication checks. Synthetic data/reports never authorize publication."""

from geocsv.schema_helpers import HEADER
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import tarfile
import subprocess
import unittest
from unittest.mock import Mock, patch
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts/geocsv"))
from create_snapshot import create_snapshot
import create_snapshot as creator
from inspect_snapshot import fingerprint, json_bytes, release_component, verify_candidate
import publish_snapshot as publisher

RELEASE = "2026-10-21T22:48:33.277000Z"
COMPONENT = "2026-10-21T22-48-33.277000Z"


def geocsv(instrument="P0006", created=RELEASE, note=""):
    header = HEADER.replace("2026-10-29T00:00:00.000000Z", created)
    header = header.replace("record_type,measured_time", note + "record_type,measured_time")
    return (header +
            f"gps,2020-01-01T00:00:00.000000Z,,MH,{instrument},,,,12,-150,,,,,,,,,,,synthetic.LOG\n").encode()



class Snapshots(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "processed"
        (self.source / "452.020-P-06").mkdir(parents=True)
        self.file = self.source / "452.020-P-06/geo_DET_REQ.csv"
        self.file.write_bytes(geocsv())
        self.inventory = self.root / "inventory.csv"
        self.inventory.write_text("instrument_serial,instrument_id\n452.020-P-06,P0006\n")
        self.workspace = self.root / "publication"

    def create(self, previous=None, *, instruments=None):
        return create_snapshot(self.source, self.workspace, self.inventory, previous, instruments=instruments)

    def test_cli_uses_configured_inventory_and_explicit_override(self):
        config = self.root / "config"
        config.mkdir()
        (config / "instruments.csv").write_bytes(self.inventory.read_bytes())
        command = ["create_snapshot.py", "--source-root", str(self.source),
                   "--workspace", str(self.workspace)]
        with patch.dict(os.environ, {"MERMAID_PUBLISHER_GEOCSV_CONFIG": str(config)}):
            with patch.object(sys, "argv", command), patch("sys.stdout", new_callable=io.StringIO) as output:
                creator.main()
            self.assertEqual(Path(output.getvalue().strip()), self.workspace.resolve() / "testing/snapshots" / COMPONENT)
            (config / "instruments.csv").unlink()
            with patch.object(sys, "argv", command + ["--inventory", str(self.inventory)]), patch("sys.stdout", new_callable=io.StringIO):
                creator.main()

    def test_exact_copy_deterministic_idempotent_inventory(self):
        source = self.file.read_bytes()
        from mermaid import geocsv as consumer
        self.assertEqual(len(consumer.read(source)[0]), 1)
        result = self.create()
        self.assertEqual(result.relative_to(self.workspace.resolve()), Path("testing/snapshots/2026-10-21T22-48-33.277000Z"))
        self.assertEqual((result / "P0006.csv").read_bytes(), source)
        self.assertEqual(self.file.read_bytes(), source)
        manifest = (result / "manifest.json").read_bytes()
        self.assertEqual(self.create(), result)
        self.assertEqual((result / "manifest.json").read_bytes(), manifest)
        entry = verify_candidate(result)["files"][0]
        self.assertEqual(entry["filename"], "P0006.csv")
        self.assertEqual(entry["provenance"]["source_path"], "452.020-P-06/geo_DET_REQ.csv")
        self.assertEqual(entry["sha256"], hashlib.sha256(source).hexdigest())

    def test_invalid_missing_repeated_and_mixed_created(self):
        for value in ("2026-02-30T00:00:00Z", "2026-10-21T24:00:00Z", "2026-10-21T22:48:60Z", "test-001", "2026-10-21T22:48:33+00:00"):
            with self.subTest(value=value), self.assertRaises(ValueError):
                release_component(value)
        for content in (geocsv().replace(f"# created: {RELEASE}\n".encode(), b""),
                        geocsv(note=f"# created: {RELEASE}\n")):
            self.file.write_bytes(content)
            with self.assertRaisesRegex(ValueError, "exactly one"):
                self.create()
        self.file.write_bytes(geocsv())
        self.add_instrument(created=RELEASE.replace(".277000", ".277001"))
        with self.assertRaisesRegex(ValueError, "mixed"):
            self.create()

    def test_creation_requires_schema_declaration_including_recordless_sources(self):
        schema = b"# schema: MERMAID GeoCSV v1.0.0-rc4\n"
        for content in (geocsv(), HEADER.encode()):
            for invalid in (content.replace(schema, b""),
                            content.replace(schema, b"# schema: unrecognized format\n"),
                            content.replace(schema, b"# schema: MERMAID GeoCSV v1.0.0-rc3\n"),
                            content.replace(schema, schema + schema),
                            b"#description: misplaced schema\n" + content):
                with self.subTest(content=invalid), self.assertRaisesRegex(ValueError, "schema"):
                    self.file.write_bytes(invalid)
                    self.create()
        self.assertFalse((self.workspace / "testing/snapshots").exists())

    def test_creation_requires_record_type_including_recordless_sources(self):
        for content in (geocsv(), HEADER.encode()):
            with self.subTest(content=content), self.assertRaisesRegex(ValueError, "record_type"):
                self.file.write_bytes(content.replace(b"\nrecord_type,", b"\ntype,", 1))
                self.create()

    def test_payload_created_requires_exact_six_digit_declaration(self):
        for value in (RELEASE.replace(".277000", ""), RELEASE.replace(".277000", ".277"),
                      RELEASE.replace(".277000", ".277000001")):
            # Transport release identities retain their independent, wider grammar.
            self.assertEqual(release_component(value), value.replace(":", "-"))
            self.file.write_bytes(geocsv(created=value))
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "six-digit"):
                self.create()
        for declaration in (b"#created :  ", b"# created:", b"#\tcreated \t: "):
            self.file.write_bytes(geocsv().replace(b"# created: ", declaration))
            with self.subTest(declaration=declaration):
                from inspect_snapshot import inspect_source_geocsv
                self.assertEqual(inspect_source_geocsv(self.file, "P0006"), (RELEASE, 1))

    def test_candidate_schema_rechecked_even_with_matching_hash(self):
        candidate = self.create()
        payload = candidate / "P0006.csv"
        payload.write_bytes(payload.read_bytes().replace(b"schema: MERMAID GeoCSV v1.0.0-rc4", b"schema: unrecognized format"))
        manifest = json.loads((candidate / "manifest.json").read_bytes())
        size, checksum = fingerprint(payload)
        manifest["files"][0].update(size_bytes=size, sha256=checksum)
        (candidate / "manifest.json").write_bytes(json_bytes(manifest))
        with self.assertRaisesRegex(ValueError, "schema"):
            verify_candidate(candidate)

    def test_comment_records_rejected_but_quoted_continuations_preserved(self):
        self.file.write_bytes(geocsv() + b"#description: late comment\n")
        with self.assertRaisesRegex(ValueError, "after the column header"):
            self.create()
        content = geocsv().replace(b",MH,", b',"MH\n# quoted continuation",')
        self.file.write_bytes(content)
        candidate = self.create()
        self.assertEqual((candidate / "P0006.csv").read_bytes(), content)

    def add_instrument(self, created=RELEASE):
        (self.source / "second").mkdir()
        (self.source / "second/geo_DET_REQ.csv").write_bytes(geocsv("N0001", created))
        self.inventory.write_text(self.inventory.read_text() + "second,N0001\n")

    def test_unchanged_rows_new_comments_new_timestamp_allowed(self):
        first = self.create()
        self.file.write_bytes(geocsv(created=RELEASE.replace("21T", "22T"), note="#new: comment\n"))
        second = self.create(first / "manifest.json")
        self.assertNotEqual(first, second)
        self.assertEqual((first / "P0006.csv").read_bytes().splitlines()[-1],
                         (second / "P0006.csv").read_bytes().splitlines()[-1])

    def test_same_release_changed_comment_conflicts(self):
        first = self.create()
        frozen = (first / "manifest.json").read_bytes()
        self.file.write_bytes(geocsv(note="#new: comment\n"))
        with self.assertRaises(FileExistsError):
            self.create()
        self.assertEqual((first / "manifest.json").read_bytes(), frozen)

    def test_superseded_snapshot_filename_is_rejected(self):
        first = self.create()
        manifest_path = first / "manifest.json"
        legacy = verify_candidate(first)
        legacy["files"][0]["filename"] = "P0006.geocsv"
        (first / "P0006.csv").rename(first / "P0006.geocsv")
        frozen = json_bytes(legacy)
        manifest_path.write_bytes(frozen)
        with self.assertRaisesRegex(ValueError, "invalid snapshot filename"):
            verify_candidate(first)
        with self.assertRaisesRegex(ValueError, "invalid snapshot filename"):
            self.create()
        self.file.write_bytes(geocsv(created=RELEASE.replace("21T", "22T")))
        with self.assertRaisesRegex(ValueError, "invalid snapshot filename"):
            self.create(manifest_path)
        second = self.create()
        self.assertEqual(verify_candidate(second)["files"][0]["filename"], "P0006.csv")
        self.assertEqual(manifest_path.read_bytes(), frozen)
        self.assertEqual((first / "P0006.geocsv").read_bytes(), geocsv())

    def test_csv_payload_cannot_collide_with_another_instruments_mapping_report(self):
        second = self.source / "second"
        second.mkdir()
        (second / "geo_DET_REQ.csv").write_bytes(geocsv("P0006.mapping"))
        self.inventory.write_text(self.inventory.read_text() + "second,P0006.mapping\n")
        with self.assertRaisesRegex(ValueError, "conflicts with a waveform mapping report"):
            self.create()
        self.assertFalse((self.workspace / "testing/snapshots").exists())

    def test_historical_layout_remains_readable_and_cannot_hide_identity_conflicts(self):
        from urllib.parse import quote
        first = self.create()
        historical = first.with_name(quote(RELEASE, safe=""))
        first.rename(historical)
        with self.assertRaisesRegex(ValueError, "hyphenated release component"):
            verify_candidate(historical)
        with self.assertRaisesRegex(ValueError, "unsupported encoded snapshot"):
            self.create()

    def test_station_mismatch_and_multiple_ids_raise(self):
        for content in (geocsv("P0007"), geocsv() + geocsv("P0007").splitlines(keepends=True)[-1]):
            self.file.write_bytes(content)
            with self.assertRaisesRegex(ValueError, "station"):
                self.create()

    def test_duplicates_missing_and_unlisted_sources(self):
        self.inventory.write_text(self.inventory.read_text() + "452.020-P-06,P0007\n")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            self.create()
        self.inventory.write_text("instrument_serial,instrument_id\nmissing,P0006\n")
        with self.assertRaisesRegex(ValueError, "incomplete inventory"):
            self.create()

    def test_previously_published_instruments_cannot_disappear(self):
        self.add_instrument()
        first = self.create()
        (self.source / "second/geo_DET_REQ.csv").unlink()
        self.inventory.write_text("instrument_serial,instrument_id\n452.020-P-06,P0006\n")
        with self.assertRaisesRegex(ValueError, "previously published"):
            self.create(first / "manifest.json")

    def test_workspace_cannot_be_source_or_invalid_git_checkout(self):
        self.workspace = self.source / "publication"
        with self.assertRaises(ValueError):
            self.create()
        self.workspace = self.root / "checkout/publication"
        (self.root / "checkout/.git").mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "Git"):
            self.create()

    def test_frozen_candidate_detects_hash_and_inventory_changes(self):
        candidate = self.create()
        (candidate / "unexpected").touch()
        with self.assertRaisesRegex(ValueError, "inventory"):
            verify_candidate(candidate)
        (candidate / "unexpected").unlink()
        (candidate / "P0006.csv").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "bytes changed"):
            verify_candidate(candidate)

    def test_selected_snapshot_freezes_only_selected_payloads_and_scope(self):
        self.add_instrument()
        third = self.source / "third"
        third.mkdir()
        (third / "geo_DET_REQ.csv").write_bytes(geocsv("P0045"))
        self.inventory.write_text(self.inventory.read_text() + "third,P0045\n")
        # An unselected source is outside this validation batch, even if malformed.
        (self.source / "second/geo_DET_REQ.csv").write_bytes(b"not GeoCSV\n")
        candidate = self.create(instruments=["P0045", "P0006"])
        manifest = verify_candidate(candidate)
        self.assertEqual([entry["instrument_id"] for entry in manifest["files"]], ["P0006", "P0045"])
        self.assertEqual({path.name for path in candidate.iterdir()},
                         {"P0006.csv", "P0045.csv", "manifest.json", "source_provenance.json"})
        staging = self.workspace / "testing/staging" / candidate.name / "inventory.json"
        value = json.loads(staging.read_bytes())
        self.assertEqual(value["schema_version"], 2)
        self.assertEqual(value["instrument_ids"], ["P0006", "P0045"])
        frozen = staging.read_bytes()
        self.assertEqual(self.create(instruments=["P0006", "P0045"]), candidate)
        with self.assertRaisesRegex(FileExistsError, "immutable snapshot"):
            self.create(instruments=["P0006"])
        self.assertEqual(staging.read_bytes(), frozen)
        self.assertEqual(len(verify_candidate(candidate)["files"]), 2)

    def test_selection_requires_known_unique_ids_and_complete_source_mapping(self):
        for selection in ([], ["P0006", "P0006"], ["P9999"], ["../P0006"]):
            with self.subTest(selection=selection), self.assertRaises(ValueError):
                self.create(instruments=selection)
        self.add_instrument()
        self.inventory.write_text("instrument_serial,instrument_id\n452.020-P-06,P0006\n")
        with self.assertRaisesRegex(ValueError, "incomplete inventory"):
            self.create(instruments=["P0006"])
        self.assertFalse((self.workspace / "testing/snapshots").exists())

    def test_selection_cannot_drop_a_previously_published_instrument(self):
        self.add_instrument()
        previous = self.create()
        self.workspace = self.root / "selected"
        with self.assertRaisesRegex(ValueError, "previously published"):
            self.create(previous / "manifest.json", instruments=["P0006"])


class MemoryStore:
    def __init__(self):
        self.data, self.writes = {}, []
        self.fail_on = None

    def get(self, key):
        if key not in self.data:
            return None
        content = self.data[key]
        return {"Body": io.BytesIO(content), "ETag": hashlib.md5(content).hexdigest()}

    def keys(self, prefix):
        return {key for key in self.data if key.startswith(prefix)}

    def put(self, key, path, *, etag=None, immutable=True):
        if key == self.fail_on:
            raise OSError("interrupted upload")
        existing = self.get(key)
        if immutable and existing is not None:
            raise FileExistsError(key)
        if not immutable and ((existing is None) != (etag is None)
                              or existing is not None and existing["ETag"] != etag):
            raise FileExistsError("latest changed concurrently")
        self.data[key] = Path(path).read_bytes()
        self.writes.append(key)


class Publication(unittest.TestCase):
    create = Snapshots.create

    def setUp(self):
        Snapshots.setUp(self)
        self.environment = patch.dict(os.environ, {"MERMAID_PUBLISHER_GEOCSV_CONFIG": ""})
        self.environment.start()
        self.addCleanup(self.environment.stop)
        self.candidate = self.create()
        self.report = self.root / "synthetic-validation.json"
        # This is transport test data, NOT a proposed validation report schema.
        self.report.write_text('{"synthetic_transport_test": true}\n')
        self.store = MemoryStore()
        manifest_bytes = (self.candidate / "manifest.json").read_bytes()
        result = SimpleNamespace(provenance=SimpleNamespace(instrument_id="P0006", manifest=manifest_bytes))

        def fetch(*, base_url, release_id, output_dir):
            self.assertEqual(release_id, RELEASE)
            return [result]

        self.client = SimpleNamespace(geocsv=SimpleNamespace(__version__="0.35.0", fetch=fetch))
        self.patches = [patch.object(publisher, "verify_https"),
                        patch.dict(sys.modules, {"mermaid": self.client})]
        self.https = self.patches[0].start()
        self.patches[1].start()
        for item in self.patches:
            self.addCleanup(item.stop)

    def transfer(self, **kwargs):
        publisher._transfer_and_verify(self.candidate, self.report, self.store, "https://example.test/geocsv/testing/", object_prefix="geocsv/testing", **kwargs)

    def test_initial_baseline_preserves_predecessor_and_selects_latest_last(self):
        previous = "2026-10-28T00:00:00.000000Z"
        previous_component = previous.replace(":", "-")
        latest = "geocsv/testing/latest.json"
        previous_prefix = f"geocsv/testing/releases/{previous_component}/"
        self.store.data[latest] = json_bytes({
            "release_id": previous, "testing_only": True,
            "manifest": f"releases/{previous_component}/manifest.json",
        })
        rc3 = geocsv(created=previous).replace(b"v1.0.0-rc4\n", b"v1.0.0-rc3\n")
        rc3 = rc3.replace(b"\nrecord_type,", b"\ntype,", 1)
        historical = {
            previous_prefix + "P0006.csv": rc3,
            previous_prefix + "manifest.json": json_bytes({
                "release_id": previous, "testing_only": True,
                "files": [{
                    "instrument_id": "P0006", "filename": "P0006.csv",
                    "size_bytes": len(rc3), "sha256": hashlib.sha256(rc3).hexdigest(),
                    "provenance": {},
                }],
            }),
        }
        self.store.data.update(historical)
        old_latest = self.store.data[latest]
        with self.assertRaisesRegex(ValueError, "comparison source requires.*rc4"):
            self.transfer()
        self.assertEqual(self.store.writes, [])
        self.store.fail_on = f"geocsv/testing/releases/{COMPONENT}/P0006.csv"
        with self.assertRaisesRegex(OSError, "interrupted upload"):
            self.transfer(initial_baseline=True)
        self.assertEqual(self.store.data[latest], old_latest)
        self.store.fail_on = None
        self.transfer(initial_baseline=True)
        self.assertEqual(self.store.writes[-1], latest)
        self.assertEqual(json.loads(self.store.data[latest])["release_id"], RELEASE)
        comparison = self.store.data[f"geocsv/testing/releases/{COMPONENT}/comparison.json"]
        self.assertIsNone(json.loads(comparison)["previous_release_id"])
        for key, content in historical.items():
            self.assertEqual(self.store.data[key], content)
        self.transfer()  # The selected snapshot reuses its original comparison.


    def test_gate_never_accepts_synthetic_pass_or_missing_report(self):
        for report in (None, self.report):
            with self.assertRaises(publisher.AcceptanceUnavailable):
                publisher.require_scientific_acceptance(self.candidate, report)
        self.assertEqual(self.store.writes, [])

    def test_old_fetch_consumer_stops_before_remote_writes(self):
        self.client.geocsv.__version__ = "0.34.0"
        with self.assertRaisesRegex(ValueError, ">= 0.35.0"):
            self.transfer()
        self.assertEqual(self.store.writes, [])

    def test_historical_latest_can_be_replaced_without_rewriting_its_objects(self):
        from urllib.parse import quote
        old_prefix = f"geocsv/testing/releases/{RELEASE}/"
        old_manifest = (self.candidate / "manifest.json").read_bytes()
        self.store.data[old_prefix + "manifest.json"] = old_manifest
        self.store.data["geocsv/testing/latest.json"] = json_bytes({
            "release_id": RELEASE, "testing_only": True,
            "manifest": f"releases/{quote(RELEASE, safe='')}/manifest.json"})
        with self.assertRaisesRegex(ValueError, "pointer is inconsistent"):
            self.transfer()
        self.assertEqual(self.store.data[old_prefix + "manifest.json"], old_manifest)
        self.assertEqual(self.store.writes, [])

    def test_cli_plan_is_read_only_and_publication_requires_full_evidence(self):
        script = Path(publisher.__file__)
        command = [sys.executable, "-B", str(script), "--candidate", str(self.candidate), "--base-url", "https://example.test/geocsv/testing/", "--object-prefix", "geocsv/testing"]
        plan = subprocess.run([*command, "--plan"], capture_output=True, text=True)
        self.assertNotEqual(plan.returncode, 0)
        self.assertIn("supply both", plan.stderr)
        blocked = subprocess.run([*command, "--report", str(self.report)], capture_output=True, text=True)
        self.assertNotEqual(blocked.returncode, 0)
        self.assertIn("dedicated Git archive", blocked.stderr)

    def test_https_identity_and_checksum_enforced(self):
        # Use a real context-managed bytes stream with response metadata.
        class Response(io.BytesIO):
            headers = {"Content-Encoding": "identity"}
            def geturl(self):
                return "https://example.test/file"
        body = b"unchanged payload"
        with patch.object(publisher, "urlopen", return_value=Response(body)) as opened:
            # verify_https is patched for transfer tests; exercise its original here.
            self.patches[0].stop()
            publisher.verify_https("https://example.test/file", (len(body), hashlib.sha256(body).hexdigest()))
            self.assertEqual(opened.call_args.args[0].get_header("Accept-encoding"), "identity")
        response = Response(body)
        response.headers = {"Content-Encoding": "gzip"}
        with patch.object(publisher, "urlopen", return_value=response):
            with self.assertRaisesRegex(ValueError, "transformed"):
                publisher.verify_https("https://example.test/file", (len(body), hashlib.sha256(body).hexdigest()))
        with patch.object(publisher, "urlopen", return_value=Response(b"corrupted payload")):
            with self.assertRaisesRegex(ValueError, "checksum mismatch"):
                publisher.verify_https("https://example.test/file", (len(body), hashlib.sha256(body).hexdigest()))

    def test_upload_order_exact_retry_and_latest_last(self):
        self.transfer()
        self.assertTrue(self.store.writes[0].endswith("P0006.csv"))
        self.assertTrue(self.store.writes[1].endswith(publisher.BUNDLE_FILENAME))
        self.assertTrue(self.store.writes[2].endswith("manifest.json"))
        self.assertEqual(self.store.writes[-1], "geocsv/testing/latest.json")
        self.assertIn(COMPONENT, self.store.writes[0])
        self.assertIn(COMPONENT, self.https.call_args_list[0].args[0])
        self.assertNotIn("%", self.https.call_args_list[0].args[0])
        latest = json.loads(self.store.data["geocsv/testing/latest.json"])
        self.assertEqual(latest["release_id"], RELEASE)
        self.assertEqual(latest["manifest"], f"releases/{COMPONENT}/manifest.json")
        self.store.writes.clear()
        self.transfer()
        self.assertEqual(self.store.writes, ["geocsv/testing/latest.json"])

    def test_bundle_conflict_blocks_all_remote_writes(self):
        self.store.data[f"geocsv/testing/releases/{COMPONENT}/{publisher.BUNDLE_FILENAME}"] = b"conflicting bundle"
        with self.assertRaisesRegex(FileExistsError, "immutable remote object conflicts"):
            self.transfer()
        self.assertEqual(self.store.writes, [])

    def test_bundle_change_blocks_latest(self):
        def mutate(*args):
            path = self.workspace / "testing/bundles" / COMPONENT / publisher.BUNDLE_FILENAME
            path.write_bytes(b"changed")
        self.https.side_effect = mutate
        with self.assertRaisesRegex(ValueError, "bundle changed"):
            self.transfer()
        self.assertNotIn("geocsv/testing/latest.json", self.store.data)

    def test_upload_failure_leaves_latest_absent_and_retry_resumes(self):
        self.store.fail_on = f"geocsv/testing/releases/{COMPONENT}/manifest.json"
        with self.assertRaises(OSError):
            self.transfer()
        self.assertNotIn("geocsv/testing/latest.json", self.store.data)
        self.store.fail_on = None
        self.transfer()
        self.assertIn("geocsv/testing/latest.json", self.store.data)

    def test_conflict_preflight_writes_nothing(self):
        self.store.data[f"geocsv/testing/releases/{COMPONENT}/manifest.json"] = b"different manifest"
        with self.assertRaises(FileExistsError):
            self.transfer()
        self.assertEqual(self.store.writes, [])

    def test_unexpected_remote_inventory_rejected(self):
        self.store.data[f"geocsv/testing/releases/{COMPONENT}/other.csv"] = b"different inventory"
        with self.assertRaises(FileExistsError):
            self.transfer()
        self.assertEqual(self.store.writes, [])

    def test_public_verification_failure_keeps_existing_latest(self):
        self.transfer()
        old_latest = self.store.data["geocsv/testing/latest.json"]
        self.https.side_effect = ValueError("bad public checksum")
        with self.assertRaises(ValueError):
            self.transfer()
        self.assertEqual(self.store.data["geocsv/testing/latest.json"], old_latest)

    def test_changed_candidate_or_report_blocks_latest(self):
        self.https.side_effect = lambda *args: self.report.write_text("changed report")
        with self.assertRaisesRegex(ValueError, "report changed"):
            self.transfer()
        self.assertNotIn("geocsv/testing/latest.json", self.store.data)

    def test_concurrent_latest_update_not_overwritten(self):
        original = self.store.put
        def race(key, path, **kwargs):
            if key == "geocsv/testing/latest.json":
                self.store.data[key] = b'"competing latest"'
            return original(key, path, **kwargs)
        self.store.put = race
        with self.assertRaises(FileExistsError):
            self.transfer()
        self.assertEqual(self.store.data["geocsv/testing/latest.json"], b'"competing latest"')

    def test_lock_serializes_publishers(self):
        with publisher.publication_lock(self.workspace):
            with self.assertRaises(FileExistsError):
                with publisher.publication_lock(self.workspace):
                    self.fail("second publisher entered")


class PublicationConfiguration(unittest.TestCase):
    def setUp(self):
        Snapshots.setUp(self)
        self.config_directory = self.root / "config"
        self.config_directory.mkdir()
        self.config = self.config_directory / "r2.json"
        self.settings = {"profile": "fixture-profile", "bucket": "fixture-bucket",
                         "endpoint_url": "https://storage.example.invalid",
                         "base_url": "https://example.test/geocsv/testing/",
                         "object_prefix": "geocsv/testing"}
        self.config.write_text(json.dumps(self.settings))
        environment = patch.dict(os.environ, {"MERMAID_PUBLISHER_GEOCSV_CONFIG": str(self.config_directory)})
        environment.start()
        self.addCleanup(environment.stop)

    def test_file_settings_and_unset_environment(self):
        self.assertEqual(publisher.read_publication_config(), self.settings)
        with patch.dict(os.environ, {"MERMAID_PUBLISHER_GEOCSV_CONFIG": "",
                                          "MERMAID_PUBLISHER_CONFIG": str(self.config)}):
            self.assertEqual(publisher.read_publication_config(), {})
        with patch.dict(os.environ, clear=True):
            self.assertEqual(publisher.read_publication_config(), {})

    def test_invalid_config_errors_do_not_expose_contents(self):
        private = "private-value-must-not-appear"
        for content in ('{"bucket": "' + private, '["' + private + '"]',
                        json.dumps({"bucket": private, "aws_secret_access_key": private}),
                        '{"bucket":"first","bucket":"' + private + '"}',
                        '{"bucket":42}', '{"profile":" "}'):
            self.config.write_text(content)
            with self.subTest(content=content), self.assertRaises(ValueError) as caught:
                publisher.read_publication_config()
            self.assertNotIn(private, str(caught.exception))
        self.config.unlink()
        with self.assertRaisesRegex(ValueError, "cannot read r2.json in MERMAID_PUBLISHER_GEOCSV_CONFIG"):
            publisher.read_publication_config()

    def test_plan_loads_file_and_cli_overrides_without_authentication(self):
        candidate = Snapshots.create(self)
        command = ["publish_snapshot.py", "--candidate", str(candidate), "--plan",
                   "--report", "synthetic-report.json", "--source-root", str(self.source)]
        for overrides, expected_url in (([], self.settings["base_url"]),
                                       (["--base-url", "https://override.test/testing/"], "https://override.test/testing/")):
            with patch.object(publisher, "require_scientific_acceptance"), patch.object(sys, "argv", command + overrides), patch("sys.stdout", new_callable=io.StringIO) as output, patch.object(publisher, "R2Store") as store:
                publisher.main()
                self.assertEqual(json.loads(output.getvalue())["base_url"], expected_url)
                store.assert_not_called()

    def test_record_only_does_not_load_config(self):
        self.config.unlink()
        with patch.object(sys, "argv", ["publish_snapshot.py", "--record-only", "fixture-receipt.json"]), patch.object(publisher, "commit_publication") as record, patch("sys.stdout", new_callable=io.StringIO):
            publisher.main()
            record.assert_called_once_with(Path("fixture-receipt.json"))

    def test_store_uses_named_sdk_profile(self):
        session = Mock()
        boto3 = SimpleNamespace(Session=Mock(return_value=session))
        with patch.dict(sys.modules, {"boto3": boto3}):
            store = publisher.R2Store(self.settings["endpoint_url"], self.settings["bucket"], profile=self.settings["profile"])
        boto3.Session.assert_called_once_with(profile_name="fixture-profile")
        session.client.assert_called_once_with("s3", endpoint_url=self.settings["endpoint_url"], region_name="auto")
        self.assertEqual(store.bucket, "fixture-bucket")


if __name__ == "__main__":
    unittest.main()
