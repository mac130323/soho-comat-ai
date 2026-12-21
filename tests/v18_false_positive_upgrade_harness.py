#!/usr/bin/env python3
"""v18 harness: FOV border masking + compact point-core validation + time-normalized star flow.

Registers the 4 real false positives that the live v17 backlog scan reported on 2026-12-21 19:25
KST (user screenshot: COR2-A 73.8 + CCOR-1 73.4 / 72.2 / 71.4) and checks everything the v18
upgrade must guarantee:

  1. The 4 false-positive triples (512x512 grayscale frames captured from the same Chrome canvas
     `drawImage` + 0.299/0.587/0.114 luma path as the live page; stored as tests/fixtures/
     v18_*.f32) each return 0 confident (>= 70) candidates in Python AND engine.js:
       - COR2-A 15+30 min (20261218_223830 / 225330 / 232330, 73.8 Kreutz at 982,676 -> 970,676):
         the bright star is now caught by the time-normalized background star flow
         (star_flow vx_px_hr < 0, ~leftward -X) -> bg_stars (is_star) and 0 confident.
       - CCOR-1 09:00/09:15/09:30 (73.4 Kreutz at 496,1037 -> 496,1030): a FOV bottom-border
         peak (512-space y=441,438 >= int(512*0.85)=435) -> removed by _fov_border_peak /
         fovBorderPeak (fov_border_filtered > 0) and 0 confident.
       - CCOR-1 09:30/09:45/10:00 (72.2 Meyer at 628,745 -> 628,738) and
         08:15/08:30/08:45 (71.4 Meyer at 602,477 -> 602,484): broad coronal-streamer
         fluctuations fail the 3-frame compact point-core validation (compact_core.ok false)
         and are capped at 69.0 (< 70), so they stay weak and 0 confident.
  2. Compact-core validation (3x3 max vs ring 5..9 median/std + r<=3/r<=9 concentration, all 3
     frames) keeps every real comet passing: CCOR1 12-15 78.1, COR2A 74.8, C2 synthetic 71.6
     all keep compact_core.ok true and their exact scores.
  3. Time-normalized star flow unit checks: uneven gaps (15+30 min) recognize a steady star
     (raw steps 2 px + 4 px = same 16 px/h velocity vector) and reject a non-constant track;
     Python `_estimate_star_flow` == JS `estimateStarFlow`.
  4. FOV border / info-bar masking unit checks: CCOR1/CCOR2 bottom guard (y >= 435) and the
     generic val<=4 dead-black r=10 disk fraction (>= 15%) reject border peaks, keep the real
     comet peaks, Python == JS.
  5. The existing 10 manifest fixtures + the v16 CCOR1 drift case (05:15/05:30/05:45) stay
     100% intact (stored Python JSON == new Python == new JS; baseline confident/weak/bg lists).
  6. Version sync: APP_VERSION/badge/sw.js CACHE_NAME match (PWA + mini-app) and README notes
     the current version (v18+; dynamic so later version bumps keep this harness green).

Usage: python3 tests/v18_false_positive_upgrade_harness.py
"""
import base64
import io
import json
import os
import re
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
    var c2 = ch2 === 61 ? -1 : table[ch2], c3 = ch3 === 61 ? -1 : table[ch3];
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


def load_f32(params):
    out = []
    for p in params:
        out.append(np.fromfile(str(p), dtype="<f4").reshape(512, 512))
    return out


def js_analyze(ctx, f32_paths, cam, orig_size, gap_min=None, gaps=None):
    gap_js = ("%r" % float(gap_min)) if gap_min is not None else "undefined"
    gaps_js = ("[%r,%r]" % (float(gaps[0]), float(gaps[1]))) if gaps is not None else "undefined"
    code = ("var fr=[b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s'))];"
            "JSON.stringify(SohoCometEngine.analyzeFrames(fr,'%s',%d,MODEL,%s,%s))") % (
        f32_paths[0], f32_paths[1], f32_paths[2], cam, orig_size, gap_js, gaps_js)
    return json.loads(ctx.eval(code))


def py_analyze(f32_paths, cam, orig_size, gap_min=None, gaps=None, model=None):
    imgs = load_f32(f32_paths)
    g12 = gaps[0] if gaps is not None else None
    g23 = gaps[1] if gaps is not None else None
    return soho_app.analyze_frames_arrays(imgs, cam, orig_size, gap_min, g12, g23,
                                          model if model is not None else soho_app.load_comet_model())


def py_route_analyze(f32_paths, cam, orig_size, gap_min=None, gaps=None):
    """POST /api/analyze route path with the same frames quantized to 8-bit PNG (uint8 grays)."""
    imgs_b64 = []
    for p in f32_paths:
        arr = load_f32([p])[0]
        im = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), mode="L")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        imgs_b64.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))
    payload = {"images": imgs_b64, "camera": cam, "orig_size": orig_size}
    if gap_min is not None:
        payload["gap_min"] = gap_min
    if gaps is not None:
        payload["gap12_min"] = gaps[0]
        payload["gap23_min"] = gaps[1]
    resp = soho_app.app.test_client().post("/api/analyze", json=payload)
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


# The 4 live v17 false positives (2026-12-21 19:25 KST backlog scan) with the Chrome canvas
# grayscale captures used by the live page.
FP_CASES = {
    "COR2A_73.8_Kreutz": {
        "files": ["v18_COR2A_223830.f32", "v18_COR2A_225330.f32", "v18_COR2A_232330.f32"],
        "cam": "COR2A", "orig": 1024, "gap_min": 22.5, "gaps": [15.0, 30.0],
        "v17_score": 73.8, "v17_pts_orig": [[982, 676], [978, 676], [970, 676]],
        "v17_pts_512": [[491.0, 338.0], [489.0, 338.0], [485.0, 338.0]],
    },
    "CCOR1_73.4_Kreutz": {
        "files": ["v18_CCOR1_0900.f32", "v18_CCOR1_0915.f32", "v18_CCOR1_0930.f32"],
        "cam": "CCOR1", "orig": 1204, "gap_min": 15.0, "gaps": [15.0, 15.0],
        "v17_score": 73.4, "v17_pts_orig": [[496, 1037], [496, 1032], [496, 1030]],
        "v17_pts_512": [[211.0, 441.0], [211.0, 439.0], [211.0, 438.0]],
    },
    "CCOR1_72.2_Meyer": {
        "files": ["v18_CCOR1_0930.f32", "v18_CCOR1_0945.f32", "v18_CCOR1_1000.f32"],
        "cam": "CCOR1", "orig": 1204, "gap_min": 15.0, "gaps": [15.0, 15.0],
        "v17_score": 72.2, "v17_pts_orig": [[628, 745], [628, 741], [628, 738]],
        "v17_pts_512": [[267.0, 317.0], [267.0, 315.0], [267.0, 314.0]],
    },
    "CCOR1_71.4_Meyer": {
        "files": ["v18_CCOR1_0815.f32", "v18_CCOR1_0830.f32", "v18_CCOR1_0845.f32"],
        "cam": "CCOR1", "orig": 1204, "gap_min": 15.0, "gaps": [15.0, 15.0],
        "v17_score": 71.4, "v17_pts_orig": [[602, 477], [602, 480], [602, 484]],
        "v17_pts_512": [[256.0, 203.0], [256.0, 204.0], [256.0, 206.0]],
    },
}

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
    model = soho_app.load_comet_model()

    # ------------------------------------------------------------------ 0. fixture frames exist
    missing = [f for c in FP_CASES.values() for f in c["files"] if not (FIX / f).exists()]
    check("v18 false-positive fixtures exist (4 live cases, 11 Chrome-captured frames)",
          not missing, str(missing))

    # ------------------------------------------------------------------ 1. 4 false positives
    fp_results = {}
    for name, case in FP_CASES.items():
        f32 = [str(FIX / f) for f in case["files"]]
        py = py_analyze(f32, case["cam"], case["orig"], case["gap_min"], case["gaps"], model)
        js = js_analyze(ctx, f32, case["cam"], case["orig"], case["gap_min"], case["gaps"])
        fp_results[name] = (py, js)
        route = py_route_analyze(f32, case["cam"], case["orig"], case["gap_min"], case["gaps"])

        conf_py = [c for c in py["candidates"] if c["score"] >= 70.0]
        conf_js = [c for c in js["candidates"] if c["score"] >= 70.0]
        check(f"[{name}] v17 {case['v17_score']}pt false positive -> 0 confident (70+) candidates in Python",
              len(py["candidates"]) == 0 and len(conf_py) == 0,
              str([(c["score"], c["pts_512"]) for c in py["candidates"]]))
        check(f"[{name}] -> 0 confident candidates in engine.js",
              len(js["candidates"]) == 0 and len(conf_js) == 0,
              str([(c["score"], c["pts_512"]) for c in js["candidates"]]))
        check(f"[{name}] HTTP /api/analyze route (uint8 grays) also returns 0 confident",
              len(route["candidates"]) == 0, str([(c["score"], c["pts_512"]) for c in route["candidates"]]))
        diffs = compare(py, js)
        check(f"[{name}] Python == engine.js (0 diffs)", not diffs, str(diffs[:6]))
        # no candidate entry with a broken compact-core profile ever reaches confident
        bad = [c["score"] for c in py["candidates"] if not (c.get("compact_core") or {}).get("ok")]
        check(f"[{name}] every confident candidate passes compact_core.ok", not bad, str(bad))

    # 1a. COR2-A 15+30 -> time-normalized star flow catches the -X moving background star
    py, js = fp_results["COR2A_73.8_Kreutz"]
    bg = py["bg_stars"]
    star_ok = (len(bg) >= 1 and bg[0]["pts_1024"] == [[982, 676], [978, 676], [970, 676]]
               and bg[0]["pts_512"] == [[491.0, 338.0], [489.0, 338.0], [485.0, 338.0]]
               and bg[0]["is_star"] is True and bg[0]["is_star_drift"] is True
               and float(bg[0]["score"]) < 30.0)
    check("COR2-A 15+30: star (982,676)->(978,676)->(970,676) moved to bg_stars as is_star (score < 30)",
          star_ok, json.dumps([(b["score"], b["pts_1024"], b["is_star"]) for b in bg], ensure_ascii=False))
    flow = py.get("star_flow") or {}
    flow_ok = (flow.get("found") is True and flow.get("support", 0) >= 3
               and flow.get("vx_px_hr") is not None and float(flow["vx_px_hr"]) < 0.0
               and flow.get("vy_px_hr") is not None
               and abs(float(flow.get("angle_deg", 0)) ) >= 175.0
               and float(flow.get("speed_px_hr", 0)) > 0.0)
    check("COR2-A 15+30: star_flow is a leftward (-X) time-normalized velocity vector (vx_px_hr < 0)",
          flow_ok, json.dumps(flow, ensure_ascii=False))
    check("COR2-A 15+30: JS star_flow == Python star_flow (velocity vector fields included)",
          js["star_flow"] == py["star_flow"], f"py={py['star_flow']} js={js['star_flow']}")

    # 1b. CCOR-1 73.4 -> FOV bottom border peak removed (y >= int(512*0.85) = 435)
    py, js = fp_results["CCOR1_73.4_Kreutz"]
    check("CCOR-1 09:00/09:15/09:30 (73.4): FOV bottom-border filtering removed peaks (fov_border_filtered > 0)",
          py["fov_border_filtered"] > 0 and js["fov_border_filtered"] == py["fov_border_filtered"],
          f"py={py['fov_border_filtered']} js={js['fov_border_filtered']}")
    check("CCOR-1 73.4: no weak candidate survives at the bottom-border point (211,441..438)",
          all(w["pts_512"][0][1] < 435.0 for w in py["weak_candidates"]),
          str([(w["score"], w["pts_512"]) for w in py["weak_candidates"]]))
    # the three frames' peaks at y=438..441 are above the bottom guard
    guard_y = int(512 * soho_app.CCOR1_BOTTOM_BAR_FRAC)
    check("CCOR-1 bottom guard row is int(512*0.85)=435 and covers the 73.4 peaks (y=438..441)",
          guard_y == 435 and all(p[1] >= guard_y for p in [[0, 438], [0, 439], [0, 441]]))

    # 1c/1d. CCOR-1 72.2 / 71.4 -> compact-core validation caps the broad streamer fluctuation
    for name in ("CCOR1_72.2_Meyer", "CCOR1_71.4_Meyer"):
        py, js = fp_results[name]
        case = FP_CASES[name]
        hit = [w for w in py["weak_candidates"] if w["pts_512"] == case["v17_pts_512"]]
        weak_hit = hit[0] if hit else None
        capped_ok = (weak_hit is not None and weak_hit["score"] == 69.0
                     and weak_hit["score"] < 70.0
                     and (weak_hit.get("compact_core") or {}).get("ok") is False
                     and (weak_hit.get("compact_core") or {}).get("snr_min", 99) < 3.0
                     and (weak_hit.get("compact_core") or {}).get("conc", 99) < 0.15)
        check(f"[{name}] broad coronal-streamer track survives only as weak 69.0 with compact_core.ok False",
              capped_ok, json.dumps(hit, ensure_ascii=False)[:400])
        js_hit = [w for w in js["weak_candidates"] if w["pts_512"] == case["v17_pts_512"]]
        check(f"[{name}] engine.js caps the same track at 69.0 (weak, compact_core.ok False)",
              len(js_hit) == 1 and js_hit[0]["score"] == 69.0
              and (js_hit[0].get("compact_core") or {}).get("ok") is False,
              json.dumps(js_hit, ensure_ascii=False)[:300])

    # ------------------------------------------------------------------ 2. compact core unit checks
    compact_cases = [
        ("real CCOR1 12-15 78.1 comet", ["CCOR1_f0.f32", "CCOR1_f1.f32", "CCOR1_f2.f32"],
         [[215, 392], [215, 391], [215, 389]], True),
        ("real COR2A 74.8 comet", ["COR2A_f0.f32", "COR2A_f1.f32", "COR2A_f2.f32"],
         [[340, 51], [339, 53], [337, 57]], True),
        ("real C2 synthetic 71.6 comet", ["C2_synthetic_f0.f32", "C2_synthetic_f1.f32", "C2_synthetic_f2.f32"],
         [[345, 420], [342, 415], [339, 409]], True),
        ("FP CCOR1 73.4 bottom-border track", ["v18_CCOR1_0900.f32", "v18_CCOR1_0915.f32", "v18_CCOR1_0930.f32"],
         [[211, 441], [211, 439], [211, 438]], False),
        ("FP CCOR1 72.2 streamer fluctuation", ["v18_CCOR1_0930.f32", "v18_CCOR1_0945.f32", "v18_CCOR1_1000.f32"],
         [[267, 317], [267, 315], [267, 314]], False),
        ("FP CCOR1 71.4 streamer fluctuation", ["v18_CCOR1_0815.f32", "v18_CCOR1_0830.f32", "v18_CCOR1_0845.f32"],
         [[256, 203], [256, 204], [256, 206]], False),
    ]
    compact_ok = True
    compact_bad = []
    for label, files, pts, expected_ok in compact_cases:
        imgs = load_f32([str(FIX / f) for f in files])
        cam = "CCOR1" if "CCOR1" in files[0] or files[0].startswith("CCOR1") else (
            "COR2A" if "COR2A" in files[0] else "C2")
        gap = None if cam == "C2" else (22.5 if cam == "COR2A" and files[0].startswith("v18") else 15.0)
        sharp_maps = _sharp_maps_for(imgs, cam, gap, model)
        py_m = soho_app._compact_core_metrics(sharp_maps, [(p[0], p[1]) for p in pts])
        tmp_json = FIX / "_v18_sharp_tmp.json"
        tmp_json.write_text(json.dumps([arr.ravel().tolist() for arr in sharp_maps]), encoding="utf-8")
        try:
            js_m = json.loads(ctx.eval(
                "var __sm = JSON.parse(read_text('%s')); JSON.stringify(SohoCometEngine.compactCoreMetrics(__sm, %s))"
                % (str(tmp_json).replace("'", "\\'"), json.dumps(pts, default=int))))
        finally:
            try:
                tmp_json.unlink()
            except OSError:
                pass
        same = (abs(py_m[0] - js_m[0]) < 1e-6 and abs(py_m[1] - js_m[1]) < 1e-6
                and abs(py_m[2] - js_m[2]) < 1e-6 and bool(py_m[3]) == bool(js_m[3]))
        if bool(py_m[3]) != expected_ok or not same:
            compact_ok = False
            compact_bad.append((label, py_m, js_m, expected_ok))
    check("compactCoreMetrics (3x3 max vs ring 5..9 median/std + r<=3/r<=9 concentration): "
          "3 real comets ok / 3 streamer FPs not ok, Python == JS",
          compact_ok, str(compact_bad)[:400])

    # the three real comets keep compact_core.ok True in the full analysis result
    real_checks = [("CCOR1", 78.1, [[215.0, 392.0], [215.0, 391.0], [215.0, 389.0]]),
                   ("COR2A", 74.8, [[340.0, 51.0], [339.0, 53.0], [337.0, 57.0]]),
                   ("C2_synthetic", 71.6, [[345.0, 420.0], [342.0, 415.0], [339.0, 409.0]])]
    real_ok = True
    for entry, score, pts in real_checks:
        r = json.loads((FIX / f"{entry}_python_result.json").read_text(encoding="utf-8"))
        c = r["candidates"][0] if r["candidates"] else None
        if not (c and c["score"] == score and c["pts_512"] == pts
                and (c.get("compact_core") or {}).get("ok") is True):
            real_ok = False
    check("real comets keep 70+ confident with compact_core.ok True: CCOR1 78.1, COR2A 74.8, C2syn 71.6",
          real_ok)

    # ------------------------------------------------------------------ 3. time-normalized star flow unit
    def wt(x0, y0, x1, y1, x2, y2):
        import math
        s1 = math.hypot(x1 - x0, y1 - y0)
        l2 = math.hypot(x2 - x1, y2 - y1)
        return [float(x0), float(y0), float(x1), float(y1), float(x2), float(y2), s1, l2, 0.0, 1.0]

    # 3 steady leftward stars: 2 px per 15 min then 4 px per 30 min = constant 16 px/h
    uneven = [wt(200, 100, 198, 100, 194, 100),
              wt(120, 300, 118, 300, 114, 300),
              wt(400, 420, 398, 420, 394, 420)]
    py_flow = soho_app._estimate_star_flow(uneven, 22.5, 15.0, 30.0)
    js_flow = json.loads(ctx.eval(
        "JSON.stringify(SohoCometEngine.estimateStarFlow(%s, 22.5, 15.0, 30.0))" % json.dumps(uneven)))
    check("uneven gaps 15+30 min: 2px+4px steps normalize to one 16 px/h leftward star vector "
          "(angle ~ +-180, vx -16, support 3, Python == JS)",
          py_flow[1]["found"] is True and py_flow[1]["support"] == 3
          and abs(abs(float(py_flow[1]["angle_deg"])) - 180.0) <= 0.1
          and abs(float(py_flow[1]["speed_px_hr"]) - 16.0) <= 0.1
          and abs(float(py_flow[1]["vx_px_hr"]) + 16.0) <= 0.1
          and abs(float(py_flow[1]["vy_px_hr"])) <= 0.1
          and js_flow[1] == py_flow[1] and js_flow[0] == py_flow[0],
          f"py={py_flow} js={js_flow}")
    # non-constant velocity (2px then 2px over 15+30 = 16 px/h then 8 px/h) must be rejected
    uneven_bad = [wt(200, 100, 198, 100, 196, 100),
                  wt(120, 300, 118, 300, 116, 300),
                  wt(400, 420, 398, 420, 396, 420)]
    py_bad = soho_app._estimate_star_flow(uneven_bad, 22.5, 15.0, 30.0)
    js_bad = json.loads(ctx.eval(
        "JSON.stringify(SohoCometEngine.estimateStarFlow(%s, 22.5, 15.0, 30.0))" % json.dumps(uneven_bad)))
    check("uneven gaps 15+30 min: non-constant 16/8 px/h tracks are not accepted as a star flow "
          "(found false, Python == JS)",
          py_bad[1]["found"] is False and js_bad[1] == py_bad[1], f"py={py_bad} js={js_bad}")
    # uniform gap 15/15 with the same geometry (2px + 2px = 16 px/h both) is found as before
    uniform = [wt(200, 100, 198, 100, 196, 100),
               wt(120, 300, 118, 300, 116, 300),
               wt(400, 420, 398, 420, 396, 420)]
    py_uni = soho_app._estimate_star_flow(uniform, 15.0)
    js_uni = json.loads(ctx.eval(
        "JSON.stringify(SohoCometEngine.estimateStarFlow(%s, 15.0))" % json.dumps(uniform)))
    check("uniform gap 15/15 keeps the v16 result (16 px/h horizontal, support 3, Python == JS)",
          py_uni[1]["found"] is True and py_uni[1]["support"] == 3
          and abs(abs(float(py_uni[1]["angle_deg"])) - 180.0) <= 0.1
          and py_uni[1]["speed_px_hr"] == 16.0 and py_uni[1]["step_px"] == 2.0
          and js_uni[1] == py_uni[1], f"py={py_uni} js={js_uni}")

    # ------------------------------------------------------------------ 4. FOV border unit checks
    def synth_black_frame(block):
        arr = np.full((512, 512), 50.0, dtype=np.float32)
        if block is not None:
            y0, y1, x0, x1 = block
            arr[y0:y1, x0:x1] = 0.0
        return arr

    frame_corner = synth_black_frame((400, 512, 300, 512))
    cases_fov = [
        ("COR2A", frame_corner, 298, 398, True),   # 2 px from the black border -> >= 15% of r=10 disk
        ("COR2A", frame_corner, 296, 396, False),  # only ~8% of the r=10 disk is black -> kept
        ("COR2A", frame_corner, 250, 250, False),  # clean field
        ("COR2A", synth_black_frame(None), 500, 500, False),
        ("CCOR1", load_f32([str(FIX / "v18_CCOR1_0900.f32")])[0], 211, 441, True),   # bottom guard 435
        ("CCOR1", load_f32([str(FIX / "v18_CCOR1_0900.f32")])[0], 211, 434, False),
        ("CCOR2", synth_black_frame(None), 300, 435, True),   # CCOR1/CCOR2 shared bottom guard
        ("CCOR1", load_f32([str(FIX / "CCOR1_f0.f32")])[0], 215, 392, False),  # 12-15 real comet
        ("COR2A", load_f32([str(FIX / "COR2A_f0.f32")])[0], 340, 51, False),   # 74.8 real comet
        ("C2", load_f32([str(FIX / "C2_synthetic_f0.f32")])[0], 345, 420, False),  # 71.6 synthetic comet
    ]
    fov_ok = True
    fov_bad = []
    tmp_fov = FIX / "_v18_fov_tmp.json"
    for cam, img, x, y, exp in cases_fov:
        pyv = bool(soho_app._fov_border_peak(img, x, y, cam))
        tmp_fov.write_text(json.dumps([round(float(v), 1) for v in img.ravel().tolist()]), encoding="utf-8")
        jsv = json.loads(ctx.eval(
            "var __a = new Float32Array(JSON.parse(read_text('%s'))); "
            "JSON.stringify(SohoCometEngine.fovBorderPeak(__a, %d, %d, '%s'))"
            % (str(tmp_fov).replace("'", "\\'"), x, y, cam)))
        if pyv != exp or jsv != exp:
            fov_ok = False
            fov_bad.append((cam, x, y, pyv, jsv, exp))
    try:
        tmp_fov.unlink()
    except OSError:
        pass
    check("fovBorderPeak: dead-black r=10 disk >= 15% and CCOR1/CCOR2 bottom guard y>=435, "
          + "real comet peaks kept (" + str(len(cases_fov)) + " cases, Python == JS)",
          fov_ok, str(fov_bad)[:400])

    # ------------------------------------------------------------------ 5. existing 10 + v16 drift intact
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    check("manifest still has the 10 fixture scenarios", len(manifest) == 10, str(len(manifest)))
    scen_ok = True
    parity_ok = True
    baseline_ok = True
    bad = []
    for item in manifest:
        name = item["name"]
        f32 = [str(FIX / g) for g in item["gray_files"]]
        py_res = py_analyze(f32, item["camera"], item["orig_size"], item.get("gap_min"), None, model)
        js_res = js_analyze(ctx, f32, item["camera"], item["orig_size"], item.get("gap_min"), None)
        stored = json.loads((FIX / item["python_result"]).read_text(encoding="utf-8"))
        if compare(py_res, stored) or compare(js_res, stored) or compare(py_res, js_res):
            parity_ok = False
            bad.append(name + ":json")
        exp_c, exp_w, exp_wc, exp_bg = BASELINE[name]
        got_c = [[c["score"], c["pts_512"]] for c in py_res["candidates"]]
        got_w = [w["score"] for w in py_res["weak_candidates"]]
        if (got_c != exp_c or got_w != exp_w or py_res["weak_count"] != exp_wc
                or len(py_res["bg_stars"]) != exp_bg):
            baseline_ok = False
            bad.append(name + ":baseline")
        for c in py_res["candidates"]:
            if c.get("is_star") is not False or c.get("is_star_drift") is not False \
                    or (c.get("compact_core") or {}).get("ok") is not True:
                scen_ok = False
                bad.append(name + ":cand")
    check("existing 10 scenarios: stored JSON == new Python == new JS (0 diffs)",
          parity_ok, str(bad[:8]))
    check("existing 10 scenarios keep their exact pre-v18 confident / weak / bg lists",
          baseline_ok, str(bad[:8]))
    check("existing 10 scenarios: confident candidates are non-star and pass compact_core.ok",
          scen_ok, str(bad[:8]))

    drift_f32 = [str(FIX / f"CCOR1_drift_f{k}.f32") for k in range(3)]
    py_drift = py_analyze(drift_f32, "CCOR1", 1204, 15.0, None, model)
    js_drift = js_analyze(ctx, drift_f32, "CCOR1", 1204, 15.0, None)
    stored_drift = json.loads((FIX / "CCOR1_drift_python_result.json").read_text(encoding="utf-8"))
    dflow = py_drift.get("star_flow") or {}
    dbg = py_drift.get("bg_stars") or []
    drift_ok = (len(py_drift["candidates"]) == 0 and len(dbg) >= 1
                and dbg[0].get("pts_1024") == [[216, 494], [218, 494], [220, 494]]
                and dbg[0].get("is_star") is True and float(dbg[0].get("score", 100)) < 30.0
                and dflow.get("found") is True and dflow.get("support", 0) >= 3
                and abs(float(dflow.get("angle_deg", 99))) <= 1.0
                and 7.0 <= float(dflow.get("speed_px_hr", 0)) <= 9.0
                and any(w["pts_512"] == [[211.0, 263.0], [212.0, 264.0], [213.0, 266.0]]
                        and w["score"] < 70.0 for w in py_drift["weak_candidates"])
                and not compare(py_drift, stored_drift) and not compare(py_drift, js_drift))
    check("v16 CCOR1 drift case (05:15/05:30/05:45): 0 confident, star flow 0deg/8px/h, "
          "bg star filtered, weak track kept, Python == JS == stored",
          drift_ok, json.dumps({"flow": dflow, "bg": [(b["score"], b["pts_1024"]) for b in dbg]},
                               ensure_ascii=False))

    # ------------------------------------------------------------------ 6. version v18 sync
    pwa_html = (ROOT / "index.html").read_text(encoding="utf-8")
    mini_html = (MINI_DIR / "index.html").read_text(encoding="utf-8")
    sw_js = (ROOT / "sw.js").read_text(encoding="utf-8")
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    ver_re = re.compile(r"const\s+APP_VERSION\s*=\s*'(v\d+)'\s*;")
    badge_re = re.compile(r'<span[^>]*id="appVersionBadge"[^>]*>([^<]*)</span>')
    cache_re = re.compile(r"const\s+CACHE_NAME\s*=\s*'soho-comet-ai-shell-(v\d+)'\s*;")
    pwa_ver = ver_re.search(pwa_html).group(1) if ver_re.search(pwa_html) else None
    mini_ver = ver_re.search(mini_html).group(1) if ver_re.search(mini_html) else None
    pwa_badge = badge_re.search(pwa_html).group(1).strip() if badge_re.search(pwa_html) else None
    mini_badge = badge_re.search(mini_html).group(1).strip() if badge_re.search(mini_html) else None
    cache_ver = cache_re.search(sw_js).group(1) if cache_re.search(sw_js) else None
    check("version sync: PWA/mini-app APP_VERSION + badge + sw.js CACHE_NAME match, README notes current version",
          pwa_ver is not None and pwa_ver == mini_ver == pwa_badge == mini_badge == cache_ver
          and pwa_ver in readme,
          f"pwa={pwa_ver}/{pwa_badge} mini={mini_ver}/{mini_badge} cache={cache_ver}")

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


def _sharp_maps_for(imgs, cam, gap, model):
    """Rebuild the v18 sharp (high-pass) maps exactly like analyze_frames_arrays."""
    cfg = soho_app.cam_cfg(cam, model, gap)
    stack = np.stack(imgs, axis=0)
    bg = np.median(stack, axis=0)
    h, w = bg.shape
    yy, xx = np.ogrid[:h, :w]
    dist = np.sqrt((xx - cfg["mask_cx"]) ** 2 + (yy - cfg["mask_cy"]) ** 2)
    mask = (dist > cfg["inner"]) & (dist < cfg["outer"])
    for (bx0, by0, bx1, by1) in cfg.get("text_boxes", [[0, h - 24, w * 0.5, h]]):
        mask[(yy >= by0) & (yy < by1) & (xx >= bx0) & (xx < bx1)] = False
    sharp_maps = []
    for idx in range(3):
        diff = (imgs[idx] - bg) * mask
        pad_bg = np.pad(diff, 3, mode="edge")
        local_avg = sum(
            pad_bg[dy:dy + h, dx:dx + w]
            for dy in (0, 3, 6) for dx in (0, 3, 6)
        ) / 9.0
        sharp_maps.append(diff - local_avg * 0.6)
    return sharp_maps


if __name__ == "__main__":
    raise SystemExit(main())
