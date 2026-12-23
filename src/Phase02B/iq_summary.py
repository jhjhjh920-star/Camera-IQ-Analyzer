"""Aggregate saved pair measurements at ROI, image and scene level."""
import json
import math
from collections import defaultdict
from pathlib import Path
from statistics import median
from iq_integrity import approved_pairs, inspect_reports, parse

# limit, larger-is-better. U values must use the indicated metric's units.
LIMITS={"sd_reduction_pct":(10,True), "gain_loss_pp":(5,False),
        "width_change_pct":(10,False), "contrast_loss_pp":(5,False)}
KINDS={"flat":["sd_reduction_pct"],"texture":["gain_loss_pp"],"edge":["width_change_pct","contrast_loss_pp"]}


def summarize(paths, uncertainty, manifest=None, approved=None):
    alerts = []
    blocked = dict(decision_support="HOLD", ready=False, input_validated=False, measurement_complete=False,
                   by_candidate={"weak": "HOLD", "strong": "HOLD"},
                   alerts=alerts, images=[], scenes=[], uncertainty=None)
    try:
        pairs = approved_pairs(manifest, approved)
        reports = inspect_reports(paths, pairs, approved, alerts)
        blocked["submitted"] = len(reports)
        blocked["required"] = len(pairs)
        blocked["manifest_sha256"] = approved
        incomplete = {"missing_roi", "missing_baseline", "missing_candidate", "missing_field",
                      "unmeasurable", "null_value", "nonfinite", "wrong_type", "invalid_report",
                      "roi_qc_hold", "pair_qc_hold", "duplicate_row", "kind_mismatch",
                      "missing_reference", "roi_qc_set_mismatch"}
        blocked["measurement_complete"] = (len(reports) == len(pairs)
            and all(r.get("status") == "MEASURED" for r in reports)
            and not any(a["reason"] in incomplete for a in alerts))
        for alert in alerts:
            local = (alert["reason"] == "unmeasurable"
                     and alert.get("candidate") in ("weak","strong"))
            alert["scope"] = "candidate" if local or alert["reason"] == "candidate_measurement_hold" else "common"
        blocked["input_validated"] = not any(a["scope"] == "common" for a in alerts)
        if alerts:
            return blocked
        result = _aggregate(reports, uncertainty)
        result.update(input_validated=True, measurement_complete=True, submitted=len(reports),
                      required=len(pairs), manifest_sha256=approved)
        json.dumps(result, allow_nan=False)
        return result
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        alerts.append(dict(reason="invalid_evaluation", detail=str(exc)))
        return blocked


def _aggregate(reports, uncertainty):
    u=None
    if uncertainty:
        u=parse(Path(uncertainty).read_bytes())
        expected=set(LIMITS)|{"abs_bias_change","rmse_change","gain_error_change","q_change"}
        if set(u)!=expected or any(type(v) not in (int,float) or not math.isfinite(v) or v<0 for v in u.values()):
            raise ValueError("invalid uncertainty file: "+", ".join(sorted(expected)))
    scene_split={}
    image_rows=[]
    alerts=[]
    scene_counts=defaultdict(int)
    for report in reports:
        cfg=report["config"]
        scene,split,pair=cfg["scene_id"],cfg["split"],cfg["pair_id"]
        scene_split[scene] = split
        scene_counts[scene]+=1
        baseline={r["roi_id"]:r for r in report["metrics"] if r["candidate"]=="bypass"}
        for candidate in ("weak","strong"):
            for kind,fields in KINDS.items():
                rows=[r for r in report["metrics"] if r["candidate"]==candidate and r["kind"]==kind]
                usable=[r for r in rows if not r["reason"] and all(r.get(k) is not None for k in fields)]
                data=dict(pair=pair,scene=scene,split=split,candidate=candidate,kind=kind,
                          requested=sum(r["kind"]==kind for r in cfg["rois"]),valid=len(usable))
                for k in fields:
                    if usable:
                        data[k]=median(r[k] for r in usable)
                        worst=(min if LIMITS[k][1] else max)(usable,key=lambda r:r[k])
                        data["worst_"+k]=dict(id=worst["roi_id"],value=worst[k])
                if len(usable)<2:
                    alerts.append(dict(pair=pair,candidate=candidate,reason="insufficient_"+kind))
                for r in usable:
                    b=baseline[r["roi_id"]]
                    checks=[]
                    if kind=="flat":
                        checks=[("abs_bias_change",abs(r["bias"])-abs(b["bias"]),0),
                                ("rmse_change",r["rmse"]-b["rmse"],0)]
                    if kind=="texture":
                        checks=[("gain_loss_pp",r["gain_loss_pp"],15),
                                ("gain_error_change",r["gain_error_change"],.05),("q_change",r["q_change"],.05)]
                    if kind=="edge":
                        checks=[("width_change_pct",r["width_change_pct"],25)]
                    for key,value,limit in checks:
                        if value>limit+(u[key] if u else 0):
                            alerts.append(dict(pair=pair,candidate=candidate,roi=r["roi_id"],
                                               reason=key,value=value,limit=limit))
                image_rows.append(data)
    ready=(sum(v=="dev" for v in scene_split.values())>=2 and
           sum(v=="eval" for v in scene_split.values())>=2 and
           min(scene_counts.values())>=2 and u is not None)
    if not ready:
        alerts.append(dict(pair=None, reason="missing_uncertainty" if u is None else "insufficient_scenes"))
    scene_rows=[]
    outcomes={}
    for candidate in ("weak","strong"):
        states=[]
        for scene,split in scene_split.items():
            pair_ids={r["pair"] for r in image_rows if r["scene"]==scene}
            bad=any(a["pair"] in pair_ids and a.get("candidate",candidate)==candidate for a in alerts)
            row=dict(scene=scene,split=split,candidate=candidate)
            checks=[]
            for k,(limit,larger) in LIMITS.items():
                vals=[r[k] for r in image_rows if r["scene"]==scene and r["candidate"]==candidate and k in r]
                row[k]=median(vals) if vals else None
                if len(vals)!=len(pair_ids) or u is None:
                    checks.append("HOLD")
                else:
                    margin=(row[k]-limit) if larger else (limit-row[k])
                    checks.append("PASS" if margin>=u[k] else "FAIL" if margin < -u[k] else "HOLD")
            row["screen"]="HOLD" if bad or "HOLD" in checks else "FAIL" if "FAIL" in checks else "PASS"
            if split=="eval":
                states.append(row["screen"])
            scene_rows.append(row)
        outcomes[candidate]=("HOLD" if not ready or "HOLD" in states else
                             "FAIL" if "FAIL" in states else "PASS")
    for alert in alerts:
        alert["scope"] = "candidate" if "candidate" in alert else "common"
    passing=[c for c in ("weak","strong") if outcomes[c]=="PASS"]
    result=("HOLD" if "HOLD" in outcomes.values() else "REVIEW_"+passing[0].upper() if passing else
            "RETAIN" if set(outcomes.values())=={"FAIL"} else "HOLD")
    return dict(decision_support=result,ready=ready,uncertainty=u,by_candidate=outcomes,images=image_rows,
                scenes=scene_rows,alerts=alerts)

