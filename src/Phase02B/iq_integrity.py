"""Phase 0.2B evaluation contract. Approval digest comes from the reviewer."""
import hashlib
import json
import math
import re
from collections import Counter
from pathlib import Path

POLICY = "phase02b-v1"
CANDIDATES = ("bypass", "weak", "strong")
FIELDS = {
    "flat": "bias residual_sd rmse sd_reduction_pct",
    "texture": "gain gain_error band_residual q band_rmse ref_rms gain_loss_pp gain_error_change q_change",
    "edge": "contrast lower upper overshoot undershoot t10 t50 t90 width contrast_retained_pct "
            "contrast_loss_pp width_change_pct width_diff_ref_px t50_shift_px t50_diff_ref_px",
}


def code_hashes():
    return {name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("real_iq.py", "iq_metrics.py", "iq_integrity.py", "iq_summary.py", "iq_input.py")}


def unique_object(items):
    out = {}
    for key, value in items:
        if key in out:
            raise ValueError("duplicate_json_key")
        out[key] = value
    return out


def parse(data):
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique_object)


def valid_hash(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value) is not None


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def number_issue(value):
    if value is None:
        return "null_value"
    if type(value) not in (int, float):
        return "wrong_type"
    if not math.isfinite(value):
        return "nonfinite"
    return None


def check_config(config):
    if not all(valid_id(config[k]) for k in ("pair_id", "scene_id")):
        raise ValueError("invalid_id")
    if config["split"] not in ("dev", "eval"):
        raise ValueError("invalid_split")
    kinds = Counter()
    ids = set()
    for roi in config["rois"]:
        label = roi["id"]
        if not valid_id(label) or label in ids:
            raise ValueError("invalid_or_duplicate_roi")
        ids.add(label)
        kind = roi["kind"]
        if kind not in FIELDS or any(type(roi[k]) is not int or roi[k] < 0 for k in ("x", "y")):
            raise ValueError("invalid_roi")
        if kind == "edge" and number_issue(roi["angle_deg"]):
            raise ValueError("invalid_angle")
        kinds[kind] += 1
    if any(kinds[k] < 2 for k in FIELDS):
        raise ValueError("insufficient_locked_roi")


def approved_pairs(path, approved):
    if not path or not valid_hash(approved):
        raise ValueError("missing_approval")
    data = Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest() != approved:
        raise ValueError("unapproved_manifest")
    lock = parse(data)
    if lock["policy"] != POLICY or lock["code_sha256"] != code_hashes():
        raise ValueError("manifest_version")
    if lock["candidates"] != list(CANDIDATES) or not valid_id(lock["revision"]):
        raise ValueError("invalid_manifest")
    pairs, scenes, images = {}, {}, set()
    for item in lock["pairs"]:
        config = item["config"]
        check_config(config)
        pair, scene, split = (config[k] for k in ("pair_id", "scene_id", "split"))
        if pair in pairs:
            raise ValueError("duplicate_manifest_pair")
        if scenes.setdefault(scene, split) != split:
            raise ValueError("split_leakage")
        for role in ("original", "reference"):
            value = item[role]
            if not valid_hash(value) or value in images:
                raise ValueError("invalid_or_duplicate_image")
            images.add(value)
        if not valid_hash(item["config_sha256"]):
            raise ValueError("invalid_config_hash")
        pairs[pair] = item
    if not pairs:
        raise ValueError("empty_manifest")
    return pairs


def identity_issues(report, item, approved):
    cfg, expected = report["config"], item["config"]
    for key in ("scene_id", "split"):
        if cfg[key] != expected[key]:
            yield key + "_mismatch"
    if (json.dumps(cfg, sort_keys=True) != json.dumps(expected, sort_keys=True)
            or report["config_sha256"] != item["config_sha256"]):
        yield "config_mismatch"
    actual = report["original"]["sha256"], report["reference"]["sha256"]
    if actual == (item["reference"], item["original"]):
        yield "roles_swapped"
    elif actual != (item["original"], item["reference"]):
        yield "image_hash_mismatch"
    if report.get("manifest_sha256") != approved:
        yield "unapproved_report"
    if report.get("policy") != POLICY:
        yield "policy_mismatch"
    if report["code_sha256"] != code_hashes():
        yield "code_mismatch"
    if item.get("qc_status") != "PASS":
        yield "manifest_qc_hold"
    if report["status"] == "HOLD" and report["reasons"] == ["invalid_candidate_metric"]:
        yield "candidate_measurement_hold"
    elif report["status"] != "MEASURED" or report["reasons"] != []:
        yield "pair_qc_hold"


def validate_rows(report, config, alerts):
    pair = config["pair_id"]
    rois = {r["id"]: r["kind"] for r in config["rois"]}
    expected = {(roi, c) for roi in rois for c in CANDIDATES}
    seen = set()
    if set(report["roi_qc"]) != set(rois):
        alerts.append(dict(pair=pair, reason="roi_qc_set_mismatch"))
    for roi in rois:
        if report["roi_qc"].get(roi) != "":
            alerts.append(dict(pair=pair, roi=roi, reason="roi_qc_hold"))
        reference = report.get("reference_metrics", {}).get(roi)
        if not isinstance(reference, dict):
            alerts.append(dict(pair=pair, roi=roi, reason="missing_reference"))
            continue
        fields = {"flat": "bias residual_sd rmse", "texture": "gain gain_error band_residual q band_rmse ref_rms",
                  "edge": "contrast lower upper overshoot undershoot t10 t50 t90 width"}
        for field in fields[rois[roi]].split():
            issue = number_issue(reference[field]) if field in reference else "missing_field"
            if issue:
                alerts.append(dict(pair=pair, roi=roi, candidate="reference", field=field, reason=issue))
    for row in report["metrics"]:
        roi, candidate = row["roi_id"], row["candidate"]
        if not valid_id(roi) or not valid_id(candidate):
            raise ValueError("invalid_row_id")
        key = roi, candidate
        detail = dict(pair=pair, roi=roi, candidate=candidate)
        if key not in expected:
            alerts.append(dict(**detail, reason="unexpected_row"))
            continue
        if key in seen:
            alerts.append(dict(**detail, reason="duplicate_row"))
        seen.add(key)
        if row["kind"] != rois[roi]:
            alerts.append(dict(**detail, reason="kind_mismatch"))
        if row["reason"] != "":
            alerts.append(dict(**detail, reason="unmeasurable", detail=str(row["reason"])))
            continue
        for field in FIELDS[rois[roi]].split():
            issue = number_issue(row[field]) if field in row else "missing_field"
            if issue:
                alerts.append(dict(**detail, field=field, reason=issue))
    for roi, candidate in sorted(expected - seen):
        reason = "missing_baseline" if candidate == "bypass" else "missing_candidate"
        alerts.append(dict(pair=pair, roi=roi, candidate=candidate, reason=reason))
    for roi in sorted(set(rois) - {k[0] for k in seen}):
        alerts.append(dict(pair=pair, roi=roi, reason="missing_roi"))


def inspect_reports(paths, pairs, approved, alerts):
    reports = {}
    versions = set()
    for path in paths:
        try:
            report = parse(Path(path).read_bytes())
            if report.get("mode", "evaluation") != "evaluation" or report.get("eligible_for_summary") is False:
                alerts.append(dict(file=str(path), reason="analysis_only"))
                continue
            pair = report["config"]["pair_id"]
            if not valid_id(pair) or pair not in pairs:
                alerts.append(dict(pair=str(pair), reason="unregistered_pair"))
                continue
            if pair in reports:
                alerts.append(dict(pair=pair, reason="duplicate_pair"))
                continue
            reports[pair] = report
            versions.add(json.dumps(report["versions"], sort_keys=True, allow_nan=False))
            if not isinstance(report["versions"], dict) or not all(
                    valid_id(report["versions"].get(k)) for k in ("python","numpy","opencv","scipy")):
                alerts.append(dict(pair=pair, reason="invalid_versions"))
            item = pairs[pair]
            for reason in identity_issues(report, item, approved):
                alerts.append(dict(pair=pair, reason=reason))
            validate_rows(report, item["config"], alerts)
        except (OSError, ValueError, KeyError, AttributeError, TypeError, OverflowError, RecursionError) as exc:
            alerts.append(dict(file=str(path), reason="invalid_report", detail=str(exc)))
    for pair in sorted(pairs.keys() - reports.keys()):
        alerts.append(dict(pair=pair, reason="missing_pair"))
    if len(versions) > 1:
        alerts.append(dict(reason="mixed_versions"))
    return [reports[k] for k in sorted(reports)]
