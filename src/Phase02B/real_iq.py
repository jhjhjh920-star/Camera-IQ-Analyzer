"""Windows CLI for registered-pair quality measurements (v2 design)."""
import argparse
import csv
import hashlib
from iq_input import DEFAULT_BUDGET, luma, read_pair
import json
import math
import platform
import tempfile
from pathlib import Path

import cv2
import numpy as np
import scipy
from scipy.ndimage import gaussian_filter
from iq_integrity import POLICY, approved_pairs, code_hashes, identity_issues, parse

from iq_metrics import alignment, band, edge_metrics, flat_metrics, flat_reference_valid, texture_metrics


def digest(data):
    return hashlib.sha256(data).hexdigest()


def prepare(path, decoded):
    rgb, info = decoded
    y = luma(rgb)
    extremal = np.any((rgb == 0) | (rgb == 255), axis=2)
    info.update(path=str(path.resolve()),
                low_rgb=np.mean(rgb == 0, axis=(0,1)).tolist(),
                high_rgb=np.mean(rgb == 255, axis=(0,1)).tolist(),
                clipped_fraction=float(extremal.mean()))
    return rgb, y, extremal, info


def check_rois(rois, width, height):
    ids, boxes = set(), []
    if not isinstance(rois, list) or not rois:
        raise ValueError("rois must be a nonempty list")
    for roi in rois:
        if not isinstance(roi,dict):
            raise ValueError("each ROI must be an object")
        label, kind, x, y = (roi[k] for k in ("id","kind","x","y"))
        if not isinstance(label,str) or not label.strip() or label in ids:
            raise ValueError("empty or duplicate ROI id")
        ids.add(label)
        if type(x) is not int or type(y) is not int or kind not in ("flat","texture","edge"):
            raise ValueError(f"{label}: invalid position or kind")
        if kind == "edge":
            if not math.isfinite(roi["angle_deg"]):
                raise ValueError(f"{label}: invalid normal angle")
            box = (x-21, y-21, x+22, y+22)
        else:
            box = (x,y,x+64,y+64)
            for a,b,c,d in boxes:
                if x<c and x+64>a and y<d and y+64>b:
                    raise ValueError(f"{label}: overlapping flat/texture ROI")
            boxes.append(box)
        a,b,c,d = box
        if a<13 or b<13 or c>width-13 or d>height-13:
            raise ValueError(f"{label}: exceeds valid frame support")


def measure(image, reference, roi):
    x,y = roi["x"],roi["y"]
    if roi["kind"] == "edge":
        return edge_metrics(image,x,y,roi["angle_deg"])
    if roi["kind"] == "texture":
        return texture_metrics(band(image,x,y),band(reference,x,y))
    return flat_metrics(image[y:y+64,x:x+64],reference[y:y+64,x:x+64])


def change(row, base, ref):
    if "residual_sd" in row:
        row["sd_reduction_pct"] = (100*(1-row["residual_sd"]/base["residual_sd"])
                                   if base["residual_sd"] >= 1/255 else None)
    elif "gain" in row:
        row["gain_loss_pp"] = 100*(base["gain"]-row["gain"])
        row["gain_error_change"] = row["gain_error"]-base["gain_error"]
        row["q_change"] = row["q"]-base["q"]
    elif "contrast" in row:
        row["contrast_retained_pct"] = 100*row["contrast"]/ref["contrast"]
        row["contrast_loss_pp"] = 100*(base["contrast"]-row["contrast"])/ref["contrast"]
        if "width" in row:
            row["width_change_pct"] = (100*(row["width"]/base["width"]-1)
                                       if base["width"] >= .25 else None)
            row["width_diff_ref_px"] = row["width"]-ref["width"]
            row["t50_shift_px"] = row["t50"]-base["t50"]
            row["t50_diff_ref_px"] = row["t50"]-ref["t50"]


def run_pair(original, reference, config, config_hash, *, item=None, analysis=False, budget=DEFAULT_BUDGET):
    if not isinstance(config,dict):
        raise ValueError("config must be a JSON object")
    first, second = read_pair(original, reference, item, budget)
    rgb, src, clipped, si = prepare(original, first)
    gt, ref, refclip, gi = prepare(reference, second)
    del first, second
    h,w = src.shape
    for key in ("pair_id","scene_id","split"):
        if not isinstance(config[key],str) or not config[key].strip():
            raise ValueError(f"missing {key}")
    if config["split"] not in ("dev","eval","demo"):
        raise ValueError("split must be dev, eval or demo")
    rois = config["rois"]
    check_rois(rois,w,h)
    patches = []
    for j in range(3):
        for i in range(3):
            patches.append(dict(scope="frame", id=f"{i},{j}",
                                **alignment(src,ref,(2*i+1)*w//6,(2*j+1)*h//6)))
    shifts = [p["shift"] for p in patches if p["valid"]]
    holds = []
    if si["sha256"]==gi["sha256"] or np.array_equal(rgb,gt):
        holds.append("duplicate_pair_input")
    median = float(np.median(shifts)) if shifts else None
    maximum = max(shifts, default=None)
    if len(shifts)<4 or median>.25 or maximum>.5 or any(
            p["reason"]=="peak_outside_or_on_search_boundary" for p in patches):
        holds.append("frame_alignment")
    rgb_bias = [float(np.median(rgb[...,i].astype(np.int16)-gt[...,i]))/255 for i in range(3)]
    bias = float(np.median(src-ref))
    del rgb, gt
    if abs(bias)>.03 or np.ptp(rgb_bias)>.03:
        holds.append("photometric_mismatch")
    rows, references, baselines, reasons = [], {}, {}, {}
    for roi in rois:
        k, kind, x,y = (roi[a] for a in ("id","kind","x","y"))
        cx,cy = (x,y) if kind=="edge" else (x+32,y+32)
        p = alignment(src,ref,cx,cy)
        patches.append(dict(scope="roi",id=k,**p))
        reason = ""
        rad = 21 if kind=="edge" else 32
        end = rad+1 if kind=="edge" else rad
        area = np.s_[cy-rad:cy+end,cx-rad:cx+end]
        if not p["valid"] or p["shift"]>.5:
            reason = "local_alignment"
        elif max(clipped[area].mean(),refclip[area].mean())>.005:
            reason = "clipping"
        elif kind=="flat" and not flat_reference_valid(ref[area]):
            reason = "reference_not_flat"
        if not reason:
            references[k] = measure(ref,ref,roi)
            baselines[k] = measure(src,ref,roi)
            reason = references[k].get("reason","") or baselines[k].get("reason","")
            if kind=="edge" and not reason and abs(baselines[k]["t50"]-references[k]["t50"])>.25:
                reason = "edge_position_mismatch"
        reasons[k] = reason
    frame_ok = not holds
    if analysis:
        for roi in rois:
            key = roi["id"]
            reason = reasons[key] or ",".join(holds)
            values = {} if reason else baselines[key]
            rows.append(dict(roi_id=key, kind=roi["kind"], candidate="bypass",
                             availability="N/A" if reason else "MEASURED", reason=reason, **values))
        return dict(mode="analysis", input_validated=frame_ok,
                    measurement_complete=all(r["availability"] == "MEASURED" for r in rows), status="ANALYSIS_ONLY", reasons=holds,
                    eligible_for_summary=False, config=config, original=si, reference=gi,
                    config_sha256=config_hash, code_sha256=code_hashes(), alignment=patches,
                    alignment_median_px=median, alignment_max_px=maximum, valid_patches=len(shifts),
                    roi_qc=reasons, metrics=rows, reference_metrics=references)

    for kind in ("flat","texture","edge"):
        if sum(r["kind"]==kind and not reasons[r["id"]] for r in rois)<2:
            holds.append("insufficient_"+kind)
    for name,sigma in (("bypass",0),("weak",.5),("strong",1.2)):
        if not frame_ok:
            break
        image = gaussian_filter(src,sigma,mode="reflect",truncate=4.) if sigma else src
        for roi in rois:
            k=roi["id"]
            row=dict(roi_id=k,kind=roi["kind"],candidate=name,reason=reasons[k])
            if not row["reason"]:
                row.update(measure(image,ref,roi) if sigma else baselines[k])
                change(row,baselines[k],references[k])
                if row.get("sd_reduction_pct",0) is None or row.get("width_change_pct",0) is None:
                    row["reason"]="invalid_relative_denominator"
                if row["reason"] and "invalid_candidate_metric" not in holds:
                    holds.append("invalid_candidate_metric")
            rows.append(row)
    return dict(mode="evaluation", input_validated=frame_ok and not any(reasons.values()),
                measurement_complete=not holds and not any(reasons.values()), status="HOLD" if holds else "MEASURED", reasons=holds, original=si,
                reference=gi, config=config, config_sha256=config_hash,
                code_sha256=code_hashes(), versions=dict(python=platform.python_version(), numpy=np.__version__,
                              opencv=cv2.__version__,scipy=scipy.__version__),
                alignment_median_px=median,alignment_max_px=maximum,valid_patches=len(shifts),
                rgb_median_bias=rgb_bias,y_median_bias=bias,alignment=patches,
                roi_qc=reasons,reference_metrics=references,metrics=rows)


def write_csv(path,rows,default):
    keys=list(dict.fromkeys(k for row in rows for k in row if k!="profile")) or default
    with path.open("w",encoding="utf-8-sig",newline="") as f:
        writer=csv.DictWriter(f,fieldnames=keys,extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def save(report,out,fixtures):
    if out.exists():
        raise ValueError(f"choose a new output directory: {out}")
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as tmp:
        stage=Path(tmp)/"result"
        stage.mkdir()
        for name,data in fixtures.items():
            (stage/name).write_bytes(data)
        (stage/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2,
                                                    allow_nan=False),encoding="utf-8")
        write_csv(stage/"alignment.csv",report["alignment"],["scope","id","valid"])
        write_csv(stage/"roi_metrics.csv",report["metrics"],["roi_id","kind","candidate","reason"])
        stage.rename(out)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    subs=parser.add_subparsers(dest="command",required=True)
    demo=subs.add_parser("demo",help="run a deterministic artificial pair for functional checks")
    pair=subs.add_parser("pair",help="measure a local sRGB PNG pair with fixed ROI coordinates")
    analyze = subs.add_parser("analyze", help="ROI measurements only, excluded from evaluation")
    analyze.set_defaults(manifest=None, approved_sha256=None)
    summary=subs.add_parser("summary",help="summarize saved dev/eval measurements")
    summary.add_argument("reports",type=Path,nargs="*")
    for command in (pair, summary):
        command.add_argument("--manifest", type=Path)
        command.add_argument("--approved-sha256", help="independently approved manifest SHA-256")
    summary.add_argument("--uncertainty",type=Path)
    summary.add_argument("--out",type=Path,required=True)
    for p in (demo,pair,analyze):
        p.add_argument("--out",type=Path,required=True)
    for command in (pair, analyze):
        command.add_argument("--budget-mib", type=int, default=DEFAULT_BUDGET // 2**20)
        for flag in ("original","reference","config"):
            command.add_argument("--"+flag,type=Path,required=True)
    args=parser.parse_args()
    try:
        if args.out.exists():
            raise ValueError(f"output already exists: {args.out}")
        if args.command=="summary":
            from iq_summary import summarize
            result=summarize(args.reports,args.uncertainty,args.manifest,args.approved_sha256)
            payload=json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False)
            args.out.parent.mkdir(parents=True,exist_ok=True)
            with args.out.open("x",encoding="utf8") as output:
                output.write(payload)
            print(result["decision_support"],args.out.resolve())
            return 2 if result["decision_support"]=="HOLD" else 0
        fixtures={}
        if args.command=="demo":
            from iq_demo import run_demo
            report,fixtures=run_demo(run_pair)
        else:
            data=args.config.read_bytes()
            config = parse(data)
            item = None
            approved = args.approved_sha256
            if args.manifest or approved:
                try:
                    item = approved_pairs(args.manifest, approved)[config["pair_id"]]
                    if (item.get("qc_status") != "PASS" or item["config_sha256"] != digest(data)
                            or json.dumps(item["config"],sort_keys=True) != json.dumps(config,sort_keys=True)):
                        raise ValueError("unapproved input or configuration")
                except (AttributeError, OverflowError, RecursionError) as exc:
                    raise ValueError("invalid evaluation inputs") from exc
            report=run_pair(args.original,args.reference,config,digest(data), item=item,
                            analysis=args.command=="analyze", budget=args.budget_mib*2**20)
            if approved:
                report.update(manifest_sha256=approved, policy=POLICY, code_sha256=code_hashes())
                for issue in identity_issues(report, item, approved):
                    if issue != "pair_qc_hold":
                        report["status"] = "HOLD"
                        report["reasons"].append(issue)
        save(report,args.out,fixtures)
    except (ValueError,TypeError,KeyError,OSError,MemoryError,cv2.error) as exc:
        parser.exit(1,f"Input/output error: {exc}\n")
    print(f"{report['config']['pair_id']}  {report['status']}  {', '.join(report['reasons'])}")
    print(f"OpenCV: valid frame patches={report['valid_patches']}/9, "
          f"median={report['alignment_median_px']} px, max={report['alignment_max_px']} px")
    for row in report["metrics"]:
        fields = ("bias","residual_sd","rmse","gain","q","width","contrast")
        nums=" ".join(f"{k}={row[k]:.5f}" for k in fields if k in row)
        print(row["candidate"],row["roi_id"], ("N/A "+row["reason"]) if row["reason"] else nums)
    print(args.out.resolve())
    return 2 if report["status"]=="HOLD" else 0


if __name__=="__main__":
    import sys
    if sys.argv[1:2] != ["demo"]: raise SystemExit("Only demo is available")
    raise SystemExit(main())

