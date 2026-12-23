"""Virtual records only. Run with the project's Windows Python, from this folder."""
import csv
import hashlib
import json
import platform
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.metadata import version
from pathlib import Path
from unittest.mock import patch

import iq_integrity as integrity
from iq_summary import summarize
import real_iq

ROOT = Path(__file__).resolve().parent
RESULTS = []


def encode(value):
    return json.dumps(value, sort_keys=True, indent=2).encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def fixture():
    lock = dict(revision="VIRTUAL-ONLY-01", policy=integrity.POLICY,
                candidates=["bypass", "weak", "strong"], code_sha256=integrity.code_hashes(), pairs=[])
    records = []
    for i in range(8):
        pair = f"virtual-{i}"
        config = json.loads((ROOT / "roi_example.json").read_bytes())
        config.update(pair_id=pair, scene_id=f"S{i//2}", split="dev" if i < 4 else "eval")
        item = dict(config=config, config_sha256=digest(encode(config)), qc_status="PASS",
                    original=digest((pair+"-noisy").encode()), reference=digest((pair+"-gt").encode()))
        lock["pairs"].append(item)
        rows = []
        for roi in config["rois"]:
            for name in lock["candidates"]:
                base = name == "bypass"
                if roi["kind"] == "flat":
                    values = dict(bias=0., residual_sd=.01 if base else .008,
                                  rmse=.01 if base else .008, sd_reduction_pct=0 if base else 20)
                elif roi["kind"] == "texture":
                    values = dict(gain=1, gain_error=0, band_residual=0, q=0, band_rmse=0,
                                  ref_rms=.02, gain_loss_pp=0, gain_error_change=0, q_change=0)
                else:
                    values = dict(contrast=.5, lower=.2, upper=.7, overshoot=0, undershoot=0,
                                  t10=-1, t50=0, t90=1, width=2, contrast_retained_pct=100,
                                  contrast_loss_pp=0, width_change_pct=0, width_diff_ref_px=0,
                                  t50_shift_px=0, t50_diff_ref_px=0)
                rows.append(dict(roi_id=roi["id"], kind=roi["kind"], candidate=name, reason="", **values))
        reference = {row["roi_id"]: row.copy() for row in rows if row["candidate"] == "bypass"}
        for rid in ("F1", "F2"):
            reference[rid] = dict(bias=0, residual_sd=0, rmse=0)
        records.append(dict(config=json.loads(encode(config)), config_sha256=item["config_sha256"],
                            reference_metrics=reference,
                            original=dict(sha256=item["original"]), reference=dict(sha256=item["reference"]),
                            versions=dict(python="virtual", numpy="virtual", scipy="virtual", opencv="virtual"),
                            code_sha256=integrity.code_hashes(), policy=integrity.POLICY,
                            roi_qc={r["id"]: "" for r in config["rois"]},
                            status="MEASURED", reasons=[], metrics=rows))
    u = dict(sd_reduction_pct=1, gain_loss_pp=1, width_change_pct=1, contrast_loss_pp=1,
             abs_bias_change=.001, rmse_change=.001, gain_error_change=.01, q_change=.01)
    return lock, records, u


def save_fixture(folder, lock, records, u):
    folder.mkdir(exist_ok=True)
    manifest = folder / "virtual_manifest.json"
    manifest.write_bytes(encode(lock))
    pin = digest(manifest.read_bytes())
    (folder / "approved.sha256").write_text(pin)
    uncertainty = folder / "u.json"
    uncertainty.write_bytes(encode(u))
    paths = []
    for i, report in enumerate(records):
        report["manifest_sha256"] = pin
        path = folder / f"v{i}.json"
        path.write_bytes(encode(report))
        paths.append(path)
    return paths, manifest, pin, uncertainty


CASES = {
    "complete": "PASS", "reverse_order": "PASS", "clear_failure": "FAIL",
    "uncertain_margin": "HOLD", "dev_qc_hold": "pair_qc_hold", "eval_qc_hold": "pair_qc_hold",
    "locked_dev_hold": "manifest_qc_hold", "omit_pair": "missing_pair",
    "extra_pair": "unregistered_pair", "repeat_pair": "duplicate_pair",
    "swap_roles": "roles_swapped", "bad_hash": "image_hash_mismatch",
    "change_scene": "scene_id_mismatch", "mix_split": "split_mismatch",
    "move_roi": "config_mismatch", "change_config_digest": "config_mismatch",
    "replace_manifest": "unapproved_manifest", "no_approval": "missing_approval",
    "unapproved_submission": "unapproved_report", "change_policy": "policy_mismatch",
    "change_code": "code_mismatch", "mixed_runtime": "mixed_versions",
    "omit_roi": "missing_roi", "repeat_row": "duplicate_row", "missing_weak": "missing_candidate",
    "missing_bypass": "missing_baseline", "wrong_kind": "kind_mismatch",
    "not_measurable": "unmeasurable", "missing_bias": "missing_field",
    "NaN": "nonfinite", "Infinity": "nonfinite", "null": "null_value",
    "boolean": "wrong_type", "string": "wrong_type", "empty_list": "missing_pair",
    "empty_file": "invalid_report", "broken_json": "invalid_report",
    "missing_u": "missing_uncertainty", "duplicate_locked_id": "duplicate_manifest_pair",
    "same_image": "invalid_or_duplicate_image", "invalid_roi_qc": "roi_qc_hold",
    "bad_manifest_json": "invalid_evaluation", "damaged_u": "invalid_evaluation",
    "missing_reference": "missing_reference", "missing_bypass_value": "missing_field",
    "nan_reference": "nonfinite", "extra_candidate": "unexpected_row",
    "unapproved_lock_absent": "missing_approval", "duplicate_manifest_roi": "invalid_or_duplicate_roi",
}


def case_args(folder, case):
    lock, records, u = fixture()
    first = records[0]
    rows = first["metrics"]
    values = {"NaN": float("nan"), "Infinity": float("inf"), "null": None,
              "boolean": False, "string": "0"}
    if case in values:
        rows[1]["bias"] = values[case]
    elif case == "missing_reference":
        first["reference_metrics"].pop("F1")
    elif case == "missing_bypass_value":
        rows[0].pop("bias")
    elif case == "nan_reference":
        first["reference_metrics"]["E1"]["width"] = float("nan")
    elif case == "extra_candidate":
        rows.append(dict(rows[0], candidate="unknown"))
    elif case == "duplicate_manifest_roi":
        lock["pairs"][0]["config"]["rois"][1]["id"] = "F1"
    elif case in ("clear_failure", "uncertain_margin"):
        reduction = 5 if case == "clear_failure" else 10
        for report in records:
            for row in report["metrics"]:
                if row["kind"] == "flat" and row["candidate"] != "bypass":
                    sd = .01 * (1-reduction/100)
                    row.update(sd_reduction_pct=reduction, residual_sd=sd, rmse=sd)
    elif case in ("dev_qc_hold", "eval_qc_hold"):
        records[0 if case == "dev_qc_hold" else 4].update(status="HOLD", reasons=["fixture_qc"])
    elif case == "locked_dev_hold":
        lock["pairs"][0]["qc_status"] = "HOLD"
    elif case == "duplicate_locked_id":
        lock["pairs"].append(lock["pairs"][0])
    elif case == "same_image":
        lock["pairs"][1]["original"] = lock["pairs"][0]["original"]
    elif case == "swap_roles":
        first["original"], first["reference"] = first["reference"], first["original"]
    elif case == "bad_hash":
        first["original"]["sha256"] = "0"*64
    elif case == "change_scene":
        first["config"]["scene_id"] = "S1"
    elif case == "mix_split":
        first["config"]["split"] = "eval"
    elif case == "move_roi":
        first["config"]["rois"][0]["x"] += 1
    elif case == "change_config_digest":
        first["config_sha256"] = "0"*64
    elif case == "change_policy":
        first["policy"] = "old"
    elif case == "change_code":
        first["code_sha256"]["real_iq.py"] = "0"*64
    elif case == "mixed_runtime":
        first["versions"]["numpy"] = "other"
    elif case == "omit_roi":
        del rows[:3]
    elif case == "repeat_row":
        rows.append(rows[1])
    elif case == "missing_weak":
        rows.pop(1)
    elif case == "missing_bypass":
        rows.pop(0)
    elif case == "wrong_kind":
        rows[1]["kind"] = "edge"
    elif case == "not_measurable":
        rows[1]["reason"] = "invalid_relative_denominator"
    elif case == "missing_bias":
        del rows[1]["bias"]
    elif case == "invalid_roi_qc":
        first["roi_qc"]["F1"] = "clipping"
    elif case == "extra_pair":
        extra = json.loads(encode(first))
        extra["config"]["pair_id"] = "unknown"
        records.append(extra)
    paths, manifest, pin, uncertainty = save_fixture(folder, lock, records, u)
    if case == "omit_pair":
        paths.pop()
    elif case == "empty_list":
        paths.clear()
    elif case == "repeat_pair":
        paths.append(paths[0])
    elif case == "reverse_order":
        paths.reverse()
    elif case == "replace_manifest":
        manifest.write_bytes(encode(dict(lock, revision="replaced")))
    elif case == "unapproved_submission":
        first.pop("manifest_sha256")
        paths[0].write_bytes(encode(first))
    elif case == "bad_manifest_json":
        manifest.write_bytes(b"{")
        pin = digest(b"{")
    elif case == "damaged_u":
        uncertainty.write_bytes(b"{")
    elif case in ("broken_json", "empty_file"):
        paths[0].write_bytes(b"{" if case == "broken_json" else b"")
    args = ["real_iq.py", "summary", *map(str,paths), "--manifest", str(manifest)]
    if case == "unapproved_lock_absent":
        args = args[:-2]
    if case != "no_approval":
        args.extend(["--approved-sha256", pin])
    if case != "missing_u":
        args.extend(["--uncertainty", str(uncertainty)])
    return args + ["--out", str(folder/"summary.json")]


class ContractTests(unittest.TestCase):
    def test_number_types(self):
        for value, expected in [(True,"wrong_type"),(None,"null_value"),(float("inf"),"nonfinite"),(0,None)]:
            self.assertEqual(integrity.number_issue(value), expected)

    def test_duplicate_json(self):
        with self.assertRaisesRegex(ValueError, "duplicate_json_key"):
            integrity.parse(b'{"key":1,"key":2}')

    def test_order(self):
        with tempfile.TemporaryDirectory() as name:
            paths, lock, pin, u = save_fixture(Path(name), *fixture())
            self.assertEqual(summarize(paths,u,lock,pin), summarize(paths[::-1],u,lock,pin))

    def test_summary_cli(self):
        for case, expected in CASES.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as name:
                args = case_args(Path(name), case)
                with patch.object(sys, "argv", args):
                    code = real_iq.main()
                result = json.loads(Path(args[-1]).read_bytes())
                status = result["decision_support"]
                reasons = sorted({a["reason"] for a in result["alerts"]} |
                                 {a.get("detail","") for a in result["alerts"] if isinstance(a.get("detail"),str)})
                candidates = result["by_candidate"]
                wanted = {"PASS":"REVIEW_WEAK","FAIL":"RETAIN"}.get(expected,"HOLD")
                ready = expected in ("PASS","FAIL","HOLD")
                want_code = 2 if wanted == "HOLD" else 0
                want_candidate = expected if ready else "HOLD"
                ok = (status == wanted and result["ready"] == ready and code == want_code
                      and candidates == dict(weak=want_candidate,strong=want_candidate)
                      and (ready or expected in reasons))
                RESULTS.append([case, expected, wanted, ready, want_code, status, result["ready"],
                                result["measurement_complete"], candidates["weak"], candidates["strong"],
                                "|".join(reasons), code, "PASS" if ok else "FAIL"])
                print(case, RESULTS[-1], flush=True)
                self.assertTrue(ok, RESULTS[-1])


if __name__ == "__main__":
    output = Path(sys.argv[1])
    output.mkdir()
    save_fixture(output/"virtual", *fixture())
    with (output/"windows.log").open("x", encoding="utf8") as log, redirect_stdout(log):
        print(platform.platform(), sys.version, sys.executable, sys.argv)
        for dep in ("numpy","scipy","opencv-python-headless","Pillow"):
            print(dep, version(dep))
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(ContractTests)
        result = unittest.TextTestRunner(stream=log, verbosity=2).run(suite)
        code = int(not result.wasSuccessful() or len(RESULTS)!=len(CASES))
        print("cases", len(RESULTS), "exit", code)
    with (output/"results.csv").open("x", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow("input_case expected_reason_or_candidate expected_final expected_ready expected_exit actual_final ready measurement_complete weak strong reasons exit test".split())
        writer.writerows(RESULTS)
    print(len(RESULTS), "cases", "exit", code)
    sys.exit(code)
