"""Windows functional tests. No external images or customer data."""
import csv
import ctypes
import io
import itertools
import json
import platform
import struct
import sys
import tempfile
import time
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np
from PIL import Image

import iq_input
import real_iq
from iq_summary import summarize
from test_phase02a import fixture, save_fixture, encode, digest

rows = []


def peak():
    # PROCESS_MEMORY_COUNTERS contains two DWORDs followed by eight SIZE_T fields.
    class Counters(ctypes.Structure):
        _fields_ = [("cb",ctypes.c_uint32),("faults",ctypes.c_uint32),
                    ("peak",ctypes.c_size_t),("other",ctypes.c_size_t*7)]
    data = Counters()
    size = ctypes.sizeof(data)
    data.cb = size
    if not ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),ctypes.byref(data),size):
        raise ctypes.WinError()
    return data.peak


def check(name,expected,operation):
    start = time.perf_counter()
    try:
        actual = operation()
    except Exception as exc:
        actual = repr(exc)
    elapsed = time.perf_counter()-start
    result = "PASS" if actual == expected else "FAIL"
    row = [name,expected,actual,result,elapsed,peak()]
    print(row,flush=True)
    rows.append(row)


def combination(folder,weak,strong,problem):
    lock,reports,u = fixture()
    for report in reports:
        for row in report["metrics"]:
            if row["kind"] == "flat" and row["candidate"] != "bypass":
                state = weak if row["candidate"]=="weak" else strong
                percent = {"PASS":20,"FAIL":5,"HOLD":10}[state]
                sd = .01*(1-percent/100)
                row.update(sd_reduction_pct=percent,residual_sd=sd,rmse=sd)
    if problem == "common":
        lock["pairs"][0]["qc_status"]="HOLD"
    if problem == "candidate":
        reports[0]["metrics"][1]["reason"]="invalid_relative_denominator"
    paths,manifest,pin,uncertainty = save_fixture(folder,lock,reports,u)
    out = summarize(paths,uncertainty,manifest,pin)
    if problem:
        return (out["alerts"][0]["scope"],out["input_validated"],out["measurement_complete"],
                out["decision_support"])
    return (out["by_candidate"]["weak"],out["by_candidate"]["strong"],out["decision_support"])


def png(array):
    stream = io.BytesIO()
    Image.fromarray(array).save(stream, format="PNG")
    return stream.getvalue()


def images():
    rng = np.random.default_rng(58)
    ref = rng.normal(128,22,(512,512))
    ref[64:128,64:128] = 120
    x = np.arange(-26,27)
    ref[294:347,294:347] = 80 + 92/(1+np.exp(-x/1.3))
    noisy = ref + rng.normal(0,1.8,ref.shape)
    def color(a):
        return np.repeat(a.round().clip(0,255).astype("uint8")[...,None],3,axis=2)
    return color(noisy),color(ref)


def input_case(root,condition):
    n,g = images()
    a,b = root/"n.png",root/"g.png"
    a.write_bytes(png(n))
    b.write_bytes(png(g))
    budget = iq_input.DEFAULT_BUDGET
    if condition=="truncated":
        a.write_bytes(a.read_bytes()[:47])
    if condition=="corrupt":
        data = bytearray(a.read_bytes())
        data[50] ^= 1
        a.write_bytes(data)
    if condition=="gray":
        a.write_bytes(png(n[:,:,0]))
    if condition=="rgba":
        a.write_bytes(png(np.dstack((n,n[:,:,0]))))
    if condition=="16bit":
        a.write_bytes(cv2.imencode(".png",n.astype(np.uint16))[1].tobytes())
    if condition in ("shape","small","minimum"):
        side = {"shape":480,"small":383,"minimum":384}[condition]
        a.write_bytes(png(n[:side,:side]))
        if condition=="minimum":
            b.write_bytes(png(g[:side,:side]))
    if condition=="oversize_pixels":
        a.write_bytes(a.read_bytes()[:16]+struct.pack(">II",6000,4001)+a.read_bytes()[24:33])
    if condition=="budget":
        budget = 1024
    if condition=="oversize_file":
        with patch.object(iq_input.os,"fstat",return_value=type("Stat",(),{"st_size":64000001})):
            return read_status(a,b,budget,True)
    return read_status(a,b,budget,condition in ("budget","oversize_pixels","shape","small","16bit","gray","rgba"))


def read_status(a,b,budget,early):
    with patch.object(iq_input,"decode",wraps=iq_input.decode) as decoder:
        try:
            iq_input.read_pair(a,b,budget=budget)
            return "ok"
        except Exception as exc:
            if early and decoder.called:
                return "unexpected_decode"
            if str(exc).startswith("memory_budget"):
                return "memory_budget"
            if not early:
                return "decode_error"
            return str(exc)


def analysis(root,kind):
    n,g = images()
    a,b = root/"a.png",root/"b.png"
    roi = dict(id="A",kind="flat",x=64,y=64)
    if kind=="texture":
        roi.update(kind="texture",x=160,y=160)
    if kind=="edge":
        roi.update(kind="edge",x=320,y=320,angle_deg=0)
    if kind=="clip":
        n[64:70,64:70]=0
    if kind=="local":
        n[:160,:160]=120
        g[:160,:160]=120
    a.write_bytes(png(n))
    b.write_bytes(png(g))
    cfg = dict(pair_id="virtual-0",scene_id="S0",split="dev",rois=[roi])
    if kind=="clip":
        cfg["rois"].append(dict(id="B",kind="texture",x=160,y=160))
    config = root/"roi.json"
    config.write_bytes(encode(cfg))
    out = root/kind
    args = ["real_iq.py","analyze","--original",str(a),"--reference",str(b),
            "--config",str(config),"--out",str(out)]
    with patch.object(sys,"argv",args),patch.object(real_iq,"gaussian_filter",side_effect=AssertionError):
        code = real_iq.main()
    rep = json.loads((out/"report.json").read_bytes())
    if code or rep["eligible_for_summary"] or rep["status"] != "ANALYSIS_ONLY":
        return "invalid_mode"
    if kind=="summary":
        lock,records,u = fixture()
        paths,manifest,pin,uncertainty = save_fixture(root/"summary_data",lock,records,u)
        paths[0] = out/"report.json"
        result = summarize(paths,uncertainty,manifest,pin)
        assert any(x["reason"]=="analysis_only" for x in result["alerts"])
        return result["decision_support"]
    return [(m["availability"],m["reason"]) for m in rep["metrics"]]


def approved_case(root,problem):
    a,b = root/"n.png",root/"g.png"
    n,g = images()
    a.write_bytes(png(n))
    b.write_bytes(png(g))
    lock,records,u = fixture()
    item = lock["pairs"][0]
    item.update(original=digest(a.read_bytes()),reference=digest(b.read_bytes()))
    cfg = root/"approved.json"
    cfg.write_bytes(encode(item["config"]))
    _,manifest,pin,_ = save_fixture(root/"virtual",lock,records,u)
    if problem=="swap":
        a,b=b,a
    elif problem=="tamper":
        a.write_bytes(png(n+1))
    else:
        old = iq_input.decode
        def replace(data,shape):
            a.write_bytes(png(g))
            return old(data,shape)
        with patch.object(iq_input,"decode",side_effect=replace):
            first,_ = iq_input.read_pair(a,b,item)
            return bool(np.array_equal(first[0],n))
    args = ["real_iq.py","pair","--original",str(a),"--reference",str(b),"--config",str(cfg),
            "--manifest",str(manifest),"--approved-sha256",pin,"--out",str(root/"forbidden")]
    errors = io.StringIO()
    with patch.object(sys,"argv",args), redirect_stderr(errors), patch.object(iq_input,"decode") as decode, \
            patch.object(real_iq,"gaussian_filter") as nr, patch.object(real_iq,"measure") as measure:
        try:
            real_iq.main()
        except SystemExit as exc:
            print(errors.getvalue())
            return (exc.code,errors.getvalue().split()[-1],decode.call_count,nr.call_count,measure.call_count)


def approved_positive(root):
    lock,records,u = fixture()
    item = lock["pairs"][0]
    cfg = item["config"]
    rng = np.random.default_rng(91)
    ref = rng.normal(128,22,(768,768))
    for roi in cfg["rois"]:
        x,y = roi["x"],roi["y"]
        if roi["kind"] == "flat":
            ref[y:y+64,x:x+64] = 120
        if roi["kind"] == "edge":
            line = 80+92/(1+np.exp(-np.arange(-26,27)/1.3))
            ref[y-26:y+27,x-26:x+27] = line if roi["angle_deg"]==0 else line[:,None]
    for key,data in [("original",ref+rng.normal(0,2,ref.shape)),("reference",ref)]:
        payload = png(np.repeat(data.round().clip(0,255).astype("uint8")[...,None],3,axis=2))
        (root/key).write_bytes(payload)
        item[key] = digest(payload)
    _,manifest,pin,_ = save_fixture(root/"positive",lock,records,u)
    config = root/"positive.json"
    config.write_bytes(encode(cfg))
    out = root/"accepted"
    args = ["real_iq.py","pair","--original",str(root/"original"),"--reference",str(root/"reference"),
            "--config",str(config),"--manifest",str(manifest),"--approved-sha256",pin,"--out",str(out)]
    with patch.object(sys,"argv",args):
        code = real_iq.main()
    rep = json.loads((out/"report.json").read_bytes())
    return code,rep["input_validated"],rep["measurement_complete"],len(rep["metrics"])


def run(root):
    check("approved_artificial_pair",(0,True,True,18),lambda: approved_positive(root))
    states = ["PASS","FAIL","HOLD"]
    decisions = ["REVIEW_WEAK","REVIEW_WEAK","HOLD","REVIEW_STRONG","RETAIN","HOLD","HOLD","HOLD","HOLD"]
    for (weak,strong),decision in zip(itertools.product(states,repeat=2),decisions):
        check(weak+"_"+strong,(weak,strong,decision),lambda: combination(root/"matrix",weak,strong,None))
    check("common_hold",("common",False,True,"HOLD"),lambda: combination(root/"matrix","PASS","PASS","common"))
    check("candidate_invalid",("candidate",True,False,"HOLD"),lambda: combination(root/"matrix","PASS","PASS","candidate"))
    for case,expected in dict(normal="ok",minimum="ok",gray="rgb8_required",rgba="rgb8_required",
                              corrupt="decode_error",truncated="decode_error",small="resolution",
                              shape="shape_mismatch",oversize_file="file_size",oversize_pixels="resolution",
                              budget="memory_budget").items():
        check(case,expected,lambda: input_case(root,case))
    check("16bit","rgb8_required",lambda: input_case(root,"16bit"))
    check("swap",(1,"roles_swapped",0,0,0),lambda: approved_case(root,"swap"))
    check("tamper",(1,"image_hash_mismatch",0,0,0),lambda: approved_case(root,"tamper"))
    check("immutable_snapshot",True,lambda: approved_case(root,"replace"))
    for kind in ("flat","texture","edge"):
        check(kind,[("MEASURED","")],lambda: analysis(root,kind))
    check("clip",[("N/A","clipping"),("MEASURED","")],lambda: analysis(root,"clip"))
    check("local",[("N/A","local_alignment")],lambda: analysis(root,"local"))
    check("analysis_summary","HOLD",lambda: analysis(root,"summary"))


if __name__=="__main__":
    folder = Path(sys.argv[1])
    folder.mkdir()
    with (folder/"windows.log").open("x",encoding="utf8") as log,redirect_stdout(log):
        print(platform.platform(),sys.version,sys.argv)
        with tempfile.TemporaryDirectory() as tmp:
            run(Path(tmp))
    with (folder/"results.csv").open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(["case","expected","actual","test","seconds","peak_working_set_bytes"])
        writer.writerows(rows)
    print(len(rows),"cases", [r for r in rows if r[3]=="FAIL"])
    sys.exit(int(any(r[3]=="FAIL" for r in rows)))
