#!/usr/bin/env python3
"""Run the ported browser engine (engine.js) in QuickJS against the Python Flask backend
on the same 512x512 grayscale inputs, and report any mismatch."""
import base64
import json
import os
import sys

import quickjs

SITE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIX = os.path.join(SITE, "tests", "fixtures")

ctx = quickjs.Context()
ctx.add_callable("read_text", lambda p: open(p, "r", encoding="utf-8").read())
ctx.add_callable("read_b64", lambda p: base64.b64encode(open(p, "rb").read()).decode("ascii"))

ctx.eval("""
function b64ToF32(b64) {
  var table = new Int16Array(128).fill(-1);
  var chars = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  for (var i = 0; i < chars.length; i++) table[chars.charCodeAt(i)] = i;
  var found = false;
  for (var j = 0; j < 128; j++) if (table[j] >= 0) { found = true; break; }
  var len = b64.length;
  var pad = 0;
  if (b64.charAt(len - 1) === '=') pad++;
  if (b64.charAt(len - 2) === '=') pad++;
  var nbytes = (len / 4) * 3 - pad;
  var out = new Uint8Array(nbytes);
  var p = 0;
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
""")

engine_src = open(os.path.join(SITE, "engine.js"), "r", encoding="utf-8").read()
ctx.eval(engine_src)
ctx.eval("var MODEL = JSON.parse(read_text('%s'));" % os.path.join(SITE, "comet_model.json").replace("'", "\\'"))

manifest = json.load(open(os.path.join(FIX, "manifest.json"), encoding="utf-8"))


def compare(py, js, path="$", diffs=None, tol=1e-9):
    if diffs is None:
        diffs = []
    if isinstance(py, dict) and isinstance(js, dict):
        pk, jk = set(py.keys()), set(js.keys())
        for k in sorted(pk - jk):
            diffs.append((path + "." + k, py[k], "<missing>"))
        for k in sorted(jk - pk):
            diffs.append((path + "." + k, "<missing>", js[k]))
        for k in sorted(pk & jk):
            compare(py[k], js[k], path + "." + k, diffs, tol)
    elif isinstance(py, list) and isinstance(js, list):
        if len(py) != len(js):
            diffs.append((path, "len=%d" % len(py), "len=%d" % len(js)))
        for i in range(min(len(py), len(js))):
            compare(py[i], js[i], path + "[%d]" % i, diffs, tol)
    elif isinstance(py, bool) or isinstance(js, bool):
        if py != js:
            diffs.append((path, py, js))
    elif isinstance(py, (int, float)) and isinstance(js, (int, float)):
        if abs(py - js) > tol * max(1.0, abs(py), abs(js)):
            diffs.append((path, py, js))
    else:
        if py != js:
            diffs.append((path, py, js))
    return diffs


all_ok = True
weak_shape_ok = True
for item in manifest:
    name = item["name"]
    cam = item["camera"]
    orig = item["orig_size"]
    gf = [os.path.join(FIX, f) for f in item["gray_files"]]
    gap = item.get("gap_min")
    gap_js = ("%r" % float(gap)) if gap is not None else "undefined"
    js_code = (
        "var fr=[b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s'))];"
        "JSON.stringify(SohoCometEngine.analyzeFrames(fr,'%s',%d,MODEL,%s))"
    ) % (gf[0], gf[1], gf[2], cam, orig, gap_js)
    js_res = json.loads(ctx.eval(js_code))
    py_res = json.load(open(os.path.join(FIX, item["python_result"]), encoding="utf-8"))
    diffs = compare(py_res, js_res)
    if diffs:
        all_ok = False
        print("FAIL [%s] %d diffs" % (name, len(diffs)))
        for d in diffs[:25]:
            print("   ", d)
    else:
        print("PASS [%s] candidates=%d weak=%d bg_stars=%d thresholds=%s" % (
            name, len(js_res["candidates"]), js_res["weak_count"], len(js_res["bg_stars"]),
            js_res["peak_thresholds"]))
        for c in js_res["candidates"]:
            print("      confident: score=%s speed=%s group=%s pts_512=%s known_match=%s" % (
                c["score"], c["speed_px_hr"], c["predicted_group"], c["pts_512"],
                (c.get("known_match") or {}).get("title")))
        if len(js_res["weak_candidates"]) > 10:
            weak_shape_ok = False
        for c in js_res["weak_candidates"]:
            print("      weak: score=%s group=%s pts_1024=%s pts_512=%s" % (c["score"], c["predicted_group"], c["pts_1024"], c.get("pts_512")))
            if "pts_512" not in c or len(c["pts_512"]) != 3:
                weak_shape_ok = False
            else:
                for p5, p10 in zip(c["pts_512"], c["pts_1024"]):
                    if abs(p5[0] * 2 - p10[0]) > 1 or abs(p5[1] * 2 - p10[1]) > 1:
                        weak_shape_ok = False
print(("PASS" if weak_shape_ok else "FAIL") + " [weak_candidates shape] <=10 with blink pts_512 matching pts_1024")
all_ok = all_ok and weak_shape_ok

# --- unit checks: knownMatch against an embedded 80-comet record, speed bounds, parseReportsHtml ---
sys.path.insert(0, "/workspace/mini-apps/soho-comet-ai")
os.chdir("/workspace")
import app as soho_app  # noqa: E402

model = soho_app.load_comet_model()
cm = next(c for c in model["comets"] if c.get("camera") == "C2" and len(c.get("pts", [])) >= 3)
pts1024 = cm["pts"]
mid = pts1024[len(pts1024) // 2]
cand = {
    "pts_512": [[pts1024[0][0] / 2.0, pts1024[0][1] / 2.0],
                [mid[0] / 2.0, mid[1] / 2.0],
                [pts1024[-1][0] / 2.0, pts1024[-1][1] / 2.0]],
    "speed_px_hr": cm["speed_px_hr"],
    "cos_sun": cm["cos_sun"],
}
py_km = soho_app._known_match(cand, model, "C2", 1024)
js_km = json.loads(ctx.eval(
    "JSON.stringify(SohoCometEngine.knownMatch(%s, MODEL, 'C2', 1024))" % json.dumps(cand)))
ok = py_km == js_km and py_km is not None and py_km["title"] == cm["id"]
print(("PASS" if ok else "FAIL") + " [knownMatch] python=%s js=%s" % (py_km, js_km))
all_ok = all_ok and ok

# speed plausibility boundary checks against Python over a sweep
speed_tests = []
speed_sweeps = {
    "C2": [0.5, 1, 3.4, 3.5, 3.6, 5, 7.1, 12.6, 16.2, 19.8, 24.7, 24.78, 26.73, 26.8, 35.4, 40.1, 57.8, 91.3, 109.3, 147.56, 147.6, 200],
    "C3": [0.5, 1, 3.4, 3.5, 3.6, 5, 7.1, 12.6, 16.2, 19.8, 24.7, 24.78, 26.73, 26.8, 35.4, 40.1, 57.8, 91.3, 109.3, 147.56, 147.6, 200],
    "CCOR1": [0.3, 0.95, 1.0, 1.36, 4.0, 10.3, 15.2, 18.7, 25.26, 26.0, 60.0],
    "CCOR2": [0.5, 1.25, 1.79, 5.2, 10.8, 15.8, 17.95, 24.23, 25.0, 40.0],
    "COR2A": [3.0, 8.42, 10.0, 22.9, 36.0, 43.1, 56.03, 60.0],
    "HI1A": [1.0, 3.38, 5.0, 9.25, 14.6, 17.5, 22.49, 25.0],
}
for cam in ("C2", "C3", "CCOR1", "CCOR2", "COR2A", "HI1A"):
    for sp in speed_sweeps[cam]:
        py_sp = soho_app._speed_plausibility(cam, sp, model)
        js_sp = json.loads(ctx.eval(
            "JSON.stringify(SohoCometEngine.speedPlausibility('%s', %r, MODEL))" % (cam, sp)))
        if abs(py_sp[0] - js_sp[0]) > 1e-9 or py_sp[1] != js_sp[1]:
            speed_tests.append((cam, sp, py_sp, js_sp))
ok = not speed_tests
print(("PASS" if ok else "FAIL") + " [speedPlausibility sweep] %d mismatches %s" % (len(speed_tests), speed_tests[:5]))
all_ok = all_ok and ok

# group similarity checks on candidates from fixtures
grp_tests = []
for item in manifest:
    py_res = json.load(open(os.path.join(FIX, item["python_result"]), encoding="utf-8"))
    for c in py_res["candidates"] + py_res["weak_candidates"]:
        pass  # group similarity sweep is covered by the fixture parity comparison above
# parseReportsHtml vs python regex on a synthetic table
sample_html = """
<table><tr><td><b>Potential Comet</b></td><td>Oh Yuan</td><td>2026-12-20</td><td>Potential Comet</td>
<td>Kreutz</td><td>C2</td><td>22:00  512  512</td><td>Endorsed</td></tr>
<tr><td>Another</td><td>Someone</td><td>2026-12-19</td><td>Comet</td><td>Meyer</td><td>C3</td><td>10:30 1024 1024</td><td></td></tr></table>
"""
js_reports = json.loads(ctx.eval(
    "JSON.stringify(SohoCometEngine.parseReportsHtml(%s))" % json.dumps(sample_html)))
ok = (len(js_reports) == 2 and js_reports[0]["contributor"] == "Oh Yuan" and js_reports[0]["x"] == 512
      and js_reports[0]["y"] == 512 and js_reports[0]["endorsed"] == "Endorsed"
      and js_reports[1]["camera"] == "C3" and js_reports[1]["x"] == 1024)
print(("PASS" if ok else "FAIL") + " [parseReportsHtml] %s" % json.dumps(js_reports, ensure_ascii=False))
all_ok = all_ok and ok

# parseReportsMarkdown against a sample of the r.jina.ai rendered table
sample_md = """Title: Comet Reports | Sungrazer

Markdown Content:
[report_nu_20261219210901](https://sungrazer.nrl.navy.mil/report/reportnu20261219210901)NEW USER 2026-12-19 Potential Comet C3 22:06 473 287  
22:30 471 287  
22:54 470 287
[report_nu_20261218193845](https://x)NEW USER 2026-12-18 Potential Comet Kreutz C2 23:12 245 405  
23:24 244 431  
23:36 247 431✔️, ✔️, ✔️
"""
js_md = json.loads(ctx.eval(
    "JSON.stringify(SohoCometEngine.parseReportsMarkdown(%s))" % json.dumps(sample_md)))
ok = (len(js_md) == 2 and js_md[0]["contributor"] == "NEW USER" and js_md[0]["camera"] == "C3"
      and js_md[0]["x"] == 473 and js_md[0]["y"] == 287 and js_md[0]["group"] == ""
      and js_md[1]["group"] == "Kreutz" and js_md[1]["x"] == 245 and js_md[1]["y"] == 405
      and js_md[1]["endorsed"].startswith("✔️"))
print(("PASS" if ok else "FAIL") + " [parseReportsMarkdown] %s" % json.dumps(js_md, ensure_ascii=False))
all_ok = all_ok and ok

print("\nRESULT:", "ALL PASS" if all_ok else "SOME FAILED")
sys.exit(0 if all_ok else 1)
