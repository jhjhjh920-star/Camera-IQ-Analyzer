"""Replay the two published Texture ROIs with the Windows v0.4.3 functions."""
from pathlib import Path
import csv
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src" / "Camera_IQ_Analyzer"))
import relative
import engine
import iq_metrics

DIGEST = "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7"


def replay():
    for mod in (relative, engine, iq_metrics):
        if not Path(mod.__file__).resolve().is_relative_to(ROOT / "src"):
            raise RuntimeError("Unexpected module origin")
    photo = ROOT / "examples" / "coffee.png"
    region = ROOT / "examples" / "Regions.json"
    if photo.resolve()!=photo or region.resolve()!=region:
        raise ValueError("Unexpected path")
    raw = region.read_bytes()
    if hashlib.sha256(raw).hexdigest() != "61a412d6fc590b82bf5e62d4be8b0804a9f5dfd3b67115709a3bad6c9955bfe9":
        raise ValueError("Unexpected ROI configuration")
    spec = json.loads(raw)
    if (photo.stat().st_size != 466706 or hashlib.sha256(photo.read_bytes()).hexdigest() != DIGEST
            or spec["images"] != [DIGEST]):
        raise ValueError("Example identity mismatch")
    frame = engine.frame(str(photo))
    if frame["sha"] != DIGEST or frame["size"] != [600, 400] or frame["depth"] != 8:
        raise ValueError("Unexpected input")
    _, measured = relative.exploratory(frame, spec["rois"], "B", lambda _: None)
    with (ROOT / "results" / "T3.csv").open(encoding="utf-8-sig", newline="") as stream:
        expected = list(csv.DictReader(stream))
    keys = {(r, c) for r in ("T1", "T2") for c in ("bypass", "weak", "strong")}

    def index(rows):
        lookup = {(r["roi_id"], r["candidate"]): r for r in rows}
        if set(lookup) != keys or len(rows) != len(keys):
            raise ValueError("Missing, unexpected or duplicate key")
        return lookup

    actual, baseline = index(measured), index(expected)
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(["roi", "condition", "expected", "actual", "difference", "sd", "band_rms", "check"])
    failed = False
    for key, row in actual.items():
        old = baseline[key]
        differences = [k for k, value in row.items() if str(value) != old.get(k)]
        ok = not differences and row["availability"] == "measured"
        failed |= not ok
        writer.writerow([*key, old["response"], row.get("response", "N/A"),
                         row["response"] - float(old["response"]) if "response" in row else "N/A",
                         row["sd"], row["band_rms"], "MATCH" if ok else "CHECK " + " ".join(differences)])
        for k in differences:
            print(key, k, "expected", old.get(k), "actual", row[k], file=sys.stderr)
    if failed:
        import platform, importlib.metadata as meta
        print(platform.platform(), sys.version, file=sys.stderr)
        for package in ("numpy","scipy","Pillow","opencv-python-headless"):
            print(package, meta.version(package), file=sys.stderr)
    return int(failed)


if __name__ == "__main__":
    sys.exit(replay())
