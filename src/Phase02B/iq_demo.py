"""Artificial functional checks only. No SIDD files or human ROI annotations."""
import hashlib
import json
import tempfile
from pathlib import Path

import cv2
import numpy as np
from scipy.ndimage import gaussian_filter

from iq_metrics import alignment, edge_metrics, flat_metrics, texture_metrics


def require(condition, label):
    if not condition:
        raise ValueError("demo check failed: "+label)


def run_demo(run_pair):
    cfg=json.loads(Path(__file__).with_name("roi_example.json").read_text(encoding="utf8"))
    cfg.update(split="demo",pair_id="ARTIFICIAL-demo",scene_id="ARTIFICIAL")
    rng=np.random.default_rng(317)
    ref=.5+.1*gaussian_filter(rng.normal(size=(768,768)),.7)
    yy,xx=np.indices(ref.shape)
    for r in cfg["rois"]:
        x,y=r["x"],r["y"]
        if r["kind"]=="flat":
            ref[y:y+64,x:x+64]=.48
        if r["kind"]=="edge":
            pos=xx-x if r["angle_deg"]==0 else yy-y
            around=(abs(xx-x)<=25)&(abs(yy-y)<=25)
            ref[around]=.32+.36/(1+np.exp(-pos[around]/1.3))
    src=ref+rng.normal(0,.008,ref.shape)
    shift=alignment(np.roll(ref,1,axis=1),ref,384,384)
    require(shift["valid"] and abs(shift["dx"]-1)<.05 and abs(shift["dy"])<.05,
            "known +1 px shift")
    require(not alignment(ref*0,ref*0,384,384)["valid"],"flat alignment invalid")
    f=flat_metrics(ref+.02,ref)
    require(abs(f["bias"]-.02)<1e-10 and f["residual_sd"]<1e-10,"brightness offset")
    b=ref-.5
    require(abs(texture_metrics(.8*b,b)["gain"]-.8)<1e-10,"known gain")
    require("reason" in texture_metrics(b,b*0),"zero reference energy")
    noise=rng.normal(size=b.shape)
    noise-=np.sum(noise*b)/np.sum(b*b)*b
    tm=texture_metrics(b+.01*noise,b)
    require(abs(tm["gain"]-1)<1e-10 and tm["q"]>.01,"orthogonal residual")
    e=edge_metrics(ref,160,448,0)
    moved=edge_metrics(np.roll(ref,1,axis=1),160,448,0)
    # Fixed plateau sampling on a sigmoid has a small interpolation bias.
    require(abs(moved["t50"]-e["t50"]-1)<.01 and abs(moved["width"]-e["width"])<.01,
            "translated edge width vs position")
    require(edge_metrics(gaussian_filter(ref,1.2),160,448,0)["width"]>e["width"],"blurred edge")
    with tempfile.TemporaryDirectory() as tmp:
        paths=[Path(tmp)/name for name in ("noisy.png","reference.png")]
        for path,image in zip(paths,(src,ref)):
            gray=np.rint(image.clip(0,1)*255).astype(np.uint8)
            ok,buf=cv2.imencode(".png",cv2.cvtColor(gray,cv2.COLOR_GRAY2BGR))
            require(ok,"PNG encode")
            path.write_bytes(buf.tobytes())
        cfg_bytes=json.dumps(cfg,indent=2).encode()
        fixtures={p.name:p.read_bytes() for p in paths}
        fixtures["demo_rois.json"]=cfg_bytes
        report=run_pair(*paths,cfg,hashlib.sha256(cfg_bytes).hexdigest())
    report["original"]["path"]="noisy.png"
    report["reference"]["path"]="reference.png"
    require(report["status"]=="MEASURED",str((report["reasons"],report["roi_qc"])))
    require(len(report["metrics"])==18,"three candidates x six ROIs")
    report["demo_checks"]="passed"
    return report,fixtures

