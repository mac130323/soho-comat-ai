#!/usr/bin/env python3
"""v16 deterministic harness: dynamic background-star (Common-motion Star Drift) filter.

Covers the real CCOR-1 false positive found on 2026-12-21 and guards the existing fixtures:

  1. Real CCOR-1 drift case — 20261221_0515 / 0530 / 0545_ccor1_1024by960.jpg.
     The analysis grays (tests/fixtures/CCOR1_drift_f0..2.f32) were captured from Chrome's
     `willReadFrequently` 512x512 canvas for those three SWPC JPEGs (0.299/0.587/0.114 luma,
     rounded to 8-bit) — the exact frames the live page analyzed at v15, where the background
     star at 1024 coords (216,494) -> (218,494) -> (220,494) (1204 coords 254,581 -> 256,581 ->
     259,581, 8 px/h, horizontal +X) was a 78-point confident candidate.
     With v16 the engine must:
       - estimate the dominant common-motion star vector `star_flow` (found, ~0 deg, ~8 px/h,
         support >= 3 tracks)
       - classify that candidate as a background star (`is_star: true`, `is_star_drift: true`)
         and move it out of `candidates` into `bg_stars` / `filtered_stars`
       - return 0 confident candidates (70+)
       - match bit-for-bit between Python app.py and JS engine.js
  2. Horizontal apparent star-flow rule (CCOR1-type |dy| <= 1.5 px/step, dx > 0, 3..14 px/h)
     in both engines, with and without a detected dominant vector (same inputs -> same bool).
  3. Dominant star-vector estimation unit checks (3+ agreeing tracks -> found; 2 -> not found),
     Python `_estimate_star_flow` == JS `estimateStarFlow`.
  4. Existing 10 fixture scenarios keep their exact pre-v16 confident candidates, weak list,
     bg stars and peak thresholds (C2/C3 star_angle_deg rule untouched; CCOR1 78.1 Kreutz comet
     and COR2A 74.8 comet still detected 100%), Python == JS == stored fixture JSON.

Usage: python3 tests/ccor1_star_drift_harness.py
"""
import base64
import io
import json
import os
import sys
from pathlib import Path

import numpy as np
from PIL import Image
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
FIX = ROOT / "tests" / "fixtures"
ENGINE_JS = ROOT / "engine.js"
MINI_DIR = ROOT.parents[1] / "mini-apps" / "soho-comet-ai"
sys.path.insert(0, str(MINI_DIR))
import app as soho_app  # noqa: E402

PRELUDE_F32 = r"""
function b64ToF32(b64) {
  var table = new Int16Array(128).fill(-1);
  var chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  for (var i = 0; i < chars.length; i++) table[chars.charCodeAt(i)] = i;
  var len = b64.length, pad = 0;
  if (b64.charAt(len - 1) === '=') pad++;
  if (b64.charAt(len - 2) === '=') pad++;
  var out = new Uint8Array((len / 4) * 3 - pad), p = 0;
  for (i = 0; i < len; i += 4) {
    var c0 = table[b64.charCodeAt(i)], c1 = table[b64.charCodeAt(i + 1)];
    var ch2 = b64.charCodeAt(i + 2), ch3 = b64.charCodeAt(i + 3);
    var c2 = ch2 === 61 ? -1 : table[ch2];
    var c3 = ch3 === 61 ? -1 : table[ch3];
    out[p++] = (c0 << 2) | (c1 >> 4);
    if (c2 >= 0) out[p++] = ((c1 & 15) << 4) | (c2 >> 2);
    if (c3 >= 0) out[p++] = ((c2 & 3) << 6) | c3;
  }
  return new Float32Array(out.buffer);
}
"""


def make_ctx():
    ctx = Context()
    ctx.add_callable("read_b64", lambda p: base64.b64encode(open(p, "rb").read()).decode("ascii"))
    ctx.add_callable("read_text", lambda p: open(p, "r", encoding="utf-8").read())
    ctx.eval(PRELUDE_F32)
    ctx.eval(ENGINE_JS.read_text(encoding="utf-8"))
    ctx.eval("var MODEL = JSON.parse(read_text('%s'));" % str(ROOT / "comet_model.json").replace("'", "\\'"))
    return ctx


def js_analyze(ctx, f32_paths, cam, orig_size, gap_min=None):
    gap_js = ("%r" % float(gap_min)) if gap_min is not None else "undefined"
    code = ("var fr=[b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s'))];"
            "JSON.stringify(SohoCometEngine.analyzeFrames(fr,'%s',%d,MODEL,%s))") % (
        f32_paths[0], f32_paths[1], f32_paths[2], cam, orig_size, gap_js)
    return json.loads(ctx.eval(code))


def py_analyze(f32_paths, cam, orig_size, gap_min=None):
    imgs_b64 = []
    for p in f32_paths:
        arr = np.fromfile(p, dtype="<f4").reshape(512, 512)
        im = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), mode="L")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        imgs_b64.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    payload = {"images": imgs_b64, "camera": cam, "orig_size": orig_size}
    if gap_min is not None:
        payload["gap_min"] = gap_min
    client = soho_app.app.test_client()
    resp = client.post("/api/analyze", json=payload)
    assert resp.status_code == 200, resp.get_data(as_text=True)[:500]
    return resp.get_json()


def compare(a, b, path="$", diffs=None, tol=1e-9):
    if diffs is None:
        diffs = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) - set(b)):
            diffs.append((path + "." + k, a[k], "<missing>"))
        for k in sorted(set(b) - set(a)):
            diffs.append((path + "." + k, "<missing>", b[k]))
        for k in sorted(set(a) & set(b)):
            compare(a[k], b[k], path + "." + k, diffs, tol)
    elif isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            diffs.append((path, "len=%d" % len(a), "len=%d" % len(b)))
        for i in range(min(len(a), len(b))):
            compare(a[i], b[i], path + "[%d]" % i, diffs, tol)
    elif isinstance(a, bool) or isinstance(b, bool):
        if a != b:
            diffs.append((path, a, b))
    elif isinstance(a, (int, float)) and isinstance(b, (int, float)):
        if abs(a - b) > tol * max(1.0, abs(a), abs(b)):
            diffs.append((path, a, b))
    else:
        if a != b:
            diffs.append((path, a, b))
    return diffs


# Pre-v16 baseline for the 10 manifest fixtures (scores must not move).
# name: (confident [[score, pts_512], ...], weak list scores, weak_count, bg count)
BASELINE = {
    "C2": ([], [53.2], 5, 0),
    "C3": ([], [], 0, 0),
    "C2_span": ([], [], 0, 4),
    "C3_span": ([], [], 0, 4),
    "CCOR1": ([[78.1, [[215.0, 392.0], [215.0, 391.0], [215.0, 389.0]]]], [60.1, 51.4], 4, 0),
    "CCOR2": ([], [], 0, 0),
    "COR2A": ([[74.8, [[340.0, 51.0], [339.0, 53.0], [337.0, 57.0]]]], [], 1, 0),
    "HI1A": ([], [], 0, 0),
    "C2_synthetic": ([[71.6, [[345.0, 420.0], [342.0, 415.0], [339.0, 409.0]]]], [], 0, 1),
    "C3_synthetic": ([], [62.4], 1, 0),
}


def main() -> int:
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    ctx = make_ctx()

    # ------------------------------------------------------------------ 1. real CCOR-1 drift case
    drift_f32 = [str(FIX / f"CCOR1_drift_f{k}.f32") for k in range(3)]
    check("drift fixture frames exist (CCOR1_drift_f0..2.f32)",
          all(os.path.exists(p) for p in drift_f32))
    py_drift = py_analyze(drift_f32, "CCOR1", 1204, 15.0)
    js_drift = js_analyze(ctx, drift_f32, "CCOR1", 1204, 15.0)
    stored_drift = json.loads((FIX / "CCOR1_drift_python_result.json").read_text(encoding="utf-8"))

    cands_sub = [c for c in py_drift["candidates"] if c["score"] >= 70.0]
    check("real CCOR-1 05:15/05:30/05:45 -> 0 confident (70+) candidates",
          len(cands_sub) == 0 and len(py_drift["candidates"]) == 0,
          str([(c["score"], c["pts_512"]) for c in py_drift["candidates"]]))

    flow = py_drift.get("star_flow") or {}
    check("dominant star vector found: horizontal ~0 deg, ~8 px/h, support >= 3",
          flow.get("found") is True and flow.get("support", 0) >= 3
          and abs(float(flow.get("angle_deg", 99))) <= 1.0
          and 7.0 <= float(flow.get("speed_px_hr", 0)) <= 9.0,
          json.dumps(flow, ensure_ascii=False))

    bg = py_drift.get("bg_stars") or []
    filtered = py_drift.get("filtered_stars") or []
    star_ok = False
    if bg:
        b = bg[0]
        star_ok = (b.get("pts_1024") == [[216, 494], [218, 494], [220, 494]]
                   and b.get("pts_512") == [[108.0, 247.0], [109.0, 247.0], [110.0, 247.0]]
                   and b.get("is_star") is True and b.get("is_star_drift") is True
                   and float(b.get("score", 100)) < 30.0)
    check("78-point CCOR1 background star (216,494)->(218,494)->(220,494) moved to bg_stars as is_star",
          star_ok, json.dumps([(c.get("score"), c.get("pts_1024"), c.get("is_star")) for c in bg],
                              ensure_ascii=False))
    check("filtered_stars carries the same background star entry",
          len(filtered) >= 1 and filtered[0].get("pts_1024") == [[216, 494], [218, 494], [220, 494]]
          and filtered[0].get("is_star") is True,
          f"len={len(filtered)}")

    check("Python drift result matches stored fixture JSON (0 diffs)",
          not compare(py_drift, stored_drift), str(compare(py_drift, stored_drift)[:5]))
    check("JS drift result matches Python drift JSON exactly (0 diffs)",
          not compare(py_drift, js_drift), str(compare(py_drift, js_drift)[:8]))
    check("JS drift result: 0 confident candidates, star_flow found ~0 deg / 8 px/h",
          len(js_drift["candidates"]) == 0 and js_drift["star_flow"]["found"] is True
          and abs(float(js_drift["star_flow"]["angle_deg"])) <= 1.0
          and 7.0 <= float(js_drift["star_flow"]["speed_px_hr"]) <= 9.0,
          json.dumps(js_drift["star_flow"], ensure_ascii=False))

    # the remaining weak track stays weak (not falsely promoted / not star)
    weak_pts = [w["pts_512"] for w in py_drift["weak_candidates"]]
    check("unrelated track (211,263)->(213,266) stays a weak (<70) non-star candidate",
          all(c["score"] < 70.0 for c in py_drift["weak_candidates"])
          and [[211.0, 263.0], [212.0, 264.0], [213.0, 266.0]] in weak_pts,
          str([(w["score"], w["pts_512"]) for w in py_drift["weak_candidates"]]))

    # ------------------------------------------------- 2. horizontal rule parity (unit, both engines)
    # (x0,y0,x1,y1,x2,y2, s1,l2, angle_deg, speed_hr, star_flow)
    unit_cases = [
        # (name, args, expected)
        ("CCOR1 drift candidate, no dominant vector -> horizontal star", [108, 247, 109, 247, 110, 247, 1, 1, 0, 8.0, None], True),
        ("CCOR1 horizontal flow matching cluster 0deg/8 -> star", [108, 247, 109, 247, 110, 247, 1, 1, 0, 8.0, {"angle": 0.0, "speed": 8.0, "step": 1.0}], True),
        ("horizontal but too fast (14.6 px/h) -> not star", [217, 359, 218, 360, 220, 361, 1.414, 2.236, 33.7, 14.6, None], False),
        ("vertical CCOR1 Kreutz comet -> not star", [215, 392, 215, 391, 215, 389, 1, 2, -90.0, 12.0, None], False),
        ("vertical comet vs 0deg cluster -> not star", [215, 392, 215, 391, 215, 389, 1, 2, -90.0, 12.0, {"angle": 0.0, "speed": 8.0, "step": 1.0}], False),
        ("horizontal dy=2px per step -> not horizontal star", [100, 100, 103, 102, 106, 104, 3.606, 3.606, 33.7, 8.0, None], False),
        ("horizontal speed 2 px/h below 3..14 window -> not star", [100, 100, 100.25, 100, 100.5, 100, 0.25, 0.25, 0.0, 2.0, None], False),
        ("common-motion match away from horizontal -> star", [300, 300, 297, 298, 294, 296, 3.606, 3.606, -146.3, 34.0, {"angle": -146.0, "speed": 34.0, "step": 3.6}], True),
        ("horizontal slow but disagrees with dominant cluster -> not star", [100, 100, 101, 100, 102, 100, 1, 1, 0.0, 8.0, {"angle": 90.0, "speed": 8.0, "step": 1.0}], False),
    ]
    unit_ok = True
    for name, a, exp in unit_cases:
        py = soho_app._is_dynamic_star(a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9],
                                       a[10])
        js = json.loads(ctx.eval(
            "JSON.stringify(SohoCometEngine.isDynamicStar(%d,%d,%d,%d,%d,%d,%r,%r,%r,%r,%s))" % (
                a[0], a[1], a[2], a[3], a[4], a[5], a[6], a[7], a[8], a[9],
                json.dumps(a[10] if a[10] is not None else None))))
        if bool(py) != exp or bool(js) != exp:
            unit_ok = False
            results.append(f"FAIL isDynamicStar unit [{name}] :: py={py} js={js} expected={exp}")
    check(f"isDynamicStar horizontal/common-motion rules: {len(unit_cases)} cases, Python == JS == expected",
          unit_ok)

    # ------------------------------------------------- 3. dominant vector estimation unit parity
    def wt(x0, y0, x1, y1, x2, y2):
        import math
        s1 = math.hypot(x1 - x0, y1 - y0)
        l2 = math.hypot(x2 - x1, y2 - y1)
        return [float(x0), float(y0), float(x1), float(y1), float(x2), float(y2), s1, l2, 0.0, 1.0]

    flow_tracks = [
        wt(100, 100, 101, 100, 102, 100), wt(200, 50, 201, 50, 202, 50), wt(300, 400, 301, 400, 302, 400),
        wt(50, 250, 50, 250 + 1, 50, 250 + 2),  # vertical outlier
    ]
    py_flow = soho_app._estimate_star_flow(flow_tracks, 15.0)
    js_flow = json.loads(ctx.eval("JSON.stringify(SohoCometEngine.estimateStarFlow(%s, 15.0))"
                                  % json.dumps(flow_tracks)))
    check("dominant vector: 3 horizontal 1px tracks at 15min -> found, support 3, 0 deg, 8 px/h (Python == JS)",
          py_flow[1]["found"] is True and py_flow[1]["support"] == 3
          and abs(py_flow[1]["angle_deg"]) <= 1e-6 and py_flow[1]["speed_px_hr"] == 8.0
          and js_flow[1] == py_flow[1] and js_flow[0] == py_flow[0],
          f"py={py_flow[1]} js={js_flow[1]}")
    py_flow2 = soho_app._estimate_star_flow(flow_tracks[:2], 15.0)
    js_flow2 = json.loads(ctx.eval("JSON.stringify(SohoCometEngine.estimateStarFlow(%s, 15.0))"
                                   % json.dumps(flow_tracks[:2])))
    check("dominant vector needs >= 3 supporting tracks (2 agreeing -> found false, Python == JS)",
          py_flow2[1]["found"] is False and js_flow2[1] == py_flow2[1],
          f"py={py_flow2[1]} js={js_flow2[1]}")

    # ------------------------------------------------- 4. existing 10 fixture scenarios unchanged
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    check("manifest still has the 10 fixture scenarios", len(manifest) == 10, str(len(manifest)))
    scen_ok = True
    parity_ok = True
    baseline_ok = True
    bad = []
    for item in manifest:
        name = item["name"]
        f32 = [str(FIX / g) for g in item["gray_files"]]
        py_res = py_analyze(f32, item["camera"], item["orig_size"], item.get("gap_min"))
        js_res = js_analyze(ctx, f32, item["camera"], item["orig_size"], item.get("gap_min"))
        stored = json.loads((FIX / item["python_result"]).read_text(encoding="utf-8"))
        if compare(py_res, stored) or compare(js_res, stored):
            scen_ok = False
            bad.append(name + ":stored")
        if compare(py_res, js_res):
            parity_ok = False
            bad.append(name + ":js!=py")
        exp_c, exp_w, exp_wc, exp_bg = BASELINE[name]
        got_c = [[c["score"], c["pts_512"]] for c in py_res["candidates"]]
        got_w = [w["score"] for w in py_res["weak_candidates"]]
        if (got_c != exp_c or got_w != exp_w or py_res["weak_count"] != exp_wc
                or len(py_res["bg_stars"]) != exp_bg):
            baseline_ok = False
            bad.append(name + ":baseline")
        # is_star mirrors is_star_drift on every entry, and only star entries live in bg_stars
        for c in py_res["candidates"]:
            if c.get("is_star") is not False or c.get("is_star_drift") is not False:
                scen_ok = False
                bad.append(name + ":cand_star")
        for b in py_res["bg_stars"]:
            if b.get("is_star") is not True or b.get("is_star_drift") is not True:
                scen_ok = False
                bad.append(name + ":bg_star_flag")
        if item["camera"] in ("C2", "C3") and py_res["star_flow"]["found"] is not False:
            scen_ok = False
            bad.append(name + ":c2c3_star_flow")
        exp_t = stored["peak_thresholds"]
        if py_res["peak_thresholds"] != exp_t:
            scen_ok = False
            bad.append(name + ":thr")

    check("all 10 existing fixtures unchanged (stored Python JSON == new Python == new JS)", scen_ok,
          str(bad[:8]))
    check("existing 10 scenarios: Python engine.js 100% identical (scores, star flags, star_flow)", parity_ok,
          str(bad[:8]))
    check("existing 10 scenarios keep pre-v16 confident candidates, weak list, weak_count, bg count",
          baseline_ok, str(bad[:8]))

    # explicit regression checks for the two real-comet fixtures
    ccor1_fix = json.loads((FIX / "CCOR1_python_result.json").read_text(encoding="utf-8"))
    check("CCOR1 12-15 Kreutz comet [[215,392],[215,391],[215,389]] still confident at 78.1 (not star/filtered)",
          len(ccor1_fix["candidates"]) == 1 and ccor1_fix["candidates"][0]["score"] == 78.1
          and ccor1_fix["candidates"][0]["pts_512"] == [[215.0, 392.0], [215.0, 391.0], [215.0, 389.0]]
          and ccor1_fix["candidates"][0]["is_star"] is False
          and ccor1_fix["star_flow"]["found"] is False,
          str([(c["score"], c["pts_512"]) for c in ccor1_fix["candidates"]]))
    cor2a_fix = json.loads((FIX / "COR2A_python_result.json").read_text(encoding="utf-8"))
    check("COR2A 74.8 comet [[340,51],[339,53],[337,57]] still confident (not star/filtered)",
          len(cor2a_fix["candidates"]) == 1 and cor2a_fix["candidates"][0]["score"] == 74.8
          and cor2a_fix["candidates"][0]["pts_512"] == [[340.0, 51.0], [339.0, 53.0], [337.0, 57.0]]
          and cor2a_fix["candidates"][0]["is_star"] is False,
          str([(c["score"], c["pts_512"]) for c in cor2a_fix["candidates"]]))

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
