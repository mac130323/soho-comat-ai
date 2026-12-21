#!/usr/bin/env python3
"""v14 time-jump guard harness: normal consecutive-3 selection + non-uniform cadence defense.

Covers, for the GitHub Pages PWA (index.html + engine.js) and the Pickle mini-app
(app.py + index.html):

  1. pickConsecutive3 (engine.js JS) vs app.py _pick_consecutive_3 — same result for
     - the real 2026-12-21 C2 list 00:00, 00:12, 00:24, 00:36, 03:48, 04:00: the newest
       192-min jump is skipped and the previous normal triple (00:12, 00:24, 00:36) is
       chosen with the exact gap message "⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중,
       직전 연속 3장 유지)"
     - lists with no normal triple -> status 'waiting', no analysis, message
       "⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중"
     - camera windows: C2/C3 6..24 min, CCOR1/CCOR2/COR2A 7.5..30 min, HI1A 20..80 min
  2. PWA page inline pickConsecutive3 + autoCheck: C2 auto mode with the jump list never
     downloads/analyzes 03:48→04:00, analyzes 00:12/00:24/00:36 (gap 12), shows the gap
     message, keeps the previous triple on re-check ('변화 없음' + gap message), and shows
     the waiting status without calling the engine when no normal triple exists.
  3. Mini-app page inline pickConsecutive3 + autoCheck: same waiting/gap_jump/skip flow
     through api/latest (cadence_status / cadence_message / names / gap12_min / gap23_min).
  4. Engine cadence guard (engine.js evaluateCadence vs app.py _evaluate_cadence):
     gap_min > 2x nominal or gap12/gap23 ratio > 2.0 -> is_uniform_cadence=false,
     cadence_penalty 0.75 and cadence_warning. A real C2_synthetic run with gap12=6,
     gap23=24 (ratio 4) demotes the 71.6-point confident candidate below 70 and the JS/Python
     JSON stays identical. The 10 normal fixture scenarios remain is_uniform_cadence=true.
"""
import base64
import importlib.util
import io
import json
import os
import sys
from pathlib import Path

from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT
FIX = ROOT / "tests" / "fixtures"
MINI_DIR = ROOT.parents[1] / "mini-apps" / "soho-comet-ai"
PWA_PAGE = ROOT / "index.html"
MINI_PAGE = MINI_DIR / "index.html"
ENGINE_JS = ROOT / "engine.js"

sys.path.insert(0, str(MINI_DIR))
sys.path.insert(0, str("/workspace/mini-apps/soho-comet-ai"))
import app as soho_app  # noqa: E402

GAP_MSG = "⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중, 직전 연속 3장 유지)"
WAIT_MSG = "⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중"
CADENCE_WARNING = soho_app.CADENCE_WARNING

C2_POOL = [
    "20261221_0000_c2_1024.jpg", "20261221_0012_c2_1024.jpg", "20261221_0024_c2_1024.jpg",
    "20261221_0036_c2_1024.jpg", "20261221_0348_c2_1024.jpg", "20261221_0400_c2_1024.jpg",
]
C2_PICKED = ["20261221_0012_c2_1024.jpg", "20261221_0024_c2_1024.jpg", "20261221_0036_c2_1024.jpg"]


def load_module_prelude(fname: str) -> str:
    spec = importlib.util.spec_from_file_location(Path(fname).stem, ROOT / "tests" / fname)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PRELUDE


def run_js_async(prelude: str, src: str, epilogue: str):
    ctx = Context()
    try:
        ctx.eval(prelude)
        ctx.eval(src)
        ctx.eval(epilogue)
    except Exception as e:  # noqa: BLE001
        return None, f"eval error: {e}"
    err = None
    for _ in range(400000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:  # noqa: BLE001
            err = str(e)
            break
    try:
        results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    except Exception as e:  # noqa: BLE001
        results = None
        err = err or str(e)
    return results, err


def inline_script(html: str) -> str:
    import re
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found")
    return scripts[-1]


# ---------------------------------------------------------------------------
# 1. pickConsecutive3 parity: engine.js JS vs app.py Python
# ---------------------------------------------------------------------------

COMPARE_KEYS = ["ok", "status", "camera", "files", "indices", "nominal_gap_min", "allowed_gap_min",
                "gaps_min", "latest", "latest_time", "skipped_count", "message",
                "available_count", "available_files", "available_skipped", "available_gap_min", "available_allowed_gap_min"]


def main() -> int:
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    ctx = Context()
    ctx.eval(ENGINE_JS.read_text(encoding="utf-8"))

    def js_pick(names, cam):
        code = "JSON.stringify(SohoCometEngine.pickConsecutive3(%s, %s))" % (
            json.dumps(names), json.dumps(cam))
        return json.loads(ctx.eval(code))

    c2 = "20261221_%s_c2_1024.jpg"
    c3 = "20261221_%s_c3_1024.jpg"
    cases = [
        ("C2 real jump list 00:00..04:00", "C2", C2_POOL,
         dict(ok=True, status="gap_jump", files=C2_PICKED, gaps_min=[12, 12], indices=[1, 2, 3],
              latest_time="04:00", skipped_count=2, message=GAP_MSG, allowed_gap_min=[6.0, 24.0])),
        ("C2 no normal triple (00:24,00:36,03:48,04:00)", "C2",
         [c2 % "0024", c2 % "0036", c2 % "0348", c2 % "0400"],
         dict(ok=False, status="waiting", files=[], message=WAIT_MSG, latest_time="04:00")),
        ("C2 normal latest triple", "C2", [c2 % "0000", c2 % "0012", c2 % "0024", c2 % "0036"],
         dict(ok=True, status="ok", files=[c2 % "0012", c2 % "0024", c2 % "0036"], gaps_min=[12, 12], message="")),
        ("C2 boundary gaps 6 and 24 allowed", "C2", [c2 % "0000", c2 % "0006", c2 % "0030"],
         dict(ok=True, status="ok", gaps_min=[6, 24])),
        ("C2 gap 5 below 0.5x is rejected", "C2", [c2 % "0000", c2 % "0005", c2 % "0029"],
         dict(ok=False, status="waiting", message=WAIT_MSG)),
        ("C3 12-min normal triple", "C3", [c3 % "1006", c3 % "1018", c3 % "1030"],
         dict(ok=True, status="ok", gaps_min=[12, 12])),
        ("CCOR1 15-min window (30 and 15 allowed)", "CCOR1",
         ["20261221_0215_ccor1_1024by960.jpg", "20261221_0230_ccor1_1024by960.jpg",
          "20261221_0300_ccor1_1024by960.jpg", "20261221_0315_ccor1_1024by960.jpg"],
         dict(ok=True, status="ok", files=["20261221_0230_ccor1_1024by960.jpg", "20261221_0300_ccor1_1024by960.jpg",
                                           "20261221_0315_ccor1_1024by960.jpg"], gaps_min=[30, 15], allowed_gap_min=[7.5, 30.0])),
        ("CCOR1 45-min jump keeps previous triple", "CCOR1",
         ["20261221_0215_ccor1_1024by960.jpg", "20261221_0230_ccor1_1024by960.jpg",
          "20261221_0245_ccor1_1024by960.jpg", "20261221_0330_ccor1_1024by960.jpg",
          "20261221_0345_ccor1_1024by960.jpg"],
         dict(ok=True, status="gap_jump", files=["20261221_0215_ccor1_1024by960.jpg", "20261221_0230_ccor1_1024by960.jpg",
                                                 "20261221_0245_ccor1_1024by960.jpg"], latest_time="03:45", skipped_count=2)),
        ("CCOR2 15-min normal", "CCOR2",
         ["20261221_0215_ccor2_1024by960.jpg", "20261221_0230_ccor2_1024by960.jpg", "20261221_0245_ccor2_1024by960.jpg"],
         dict(ok=True, status="ok", gaps_min=[15, 15])),
        ("COR2A 15-min SECCHI", "COR2A",
         ["20261218_232330_dbc2A.png", "20261218_233830_dbc2A.png", "20261218_235330_dbc2A.png"],
         dict(ok=True, status="ok", gaps_min=[15, 15], allowed_gap_min=[7.5, 30.0])),
        ("HI1A 40-min SECCHI", "HI1A",
         ["20261218_220831_tbh1A.png", "20261218_224831_tbh1A.png", "20261218_232831_tbh1A.png"],
         dict(ok=True, status="ok", gaps_min=[40, 40], allowed_gap_min=[20.0, 80.0])),
        ("HI1A 40/60-min gaps inside 20..80 window", "HI1A",
         ["20261219_120000_tbh1A.png", "20261219_124000_tbh1A.png", "20261219_134000_tbh1A.png"],
         dict(ok=True, status="ok", gaps_min=[40, 60])),
        ("HI1A 1-min burst is not a normal triple", "HI1A",
         ["20261219_120000_tbh1A.png", "20261219_124000_tbh1A.png", "20261219_124100_tbh1A.png"],
         dict(ok=False, status="waiting", message=WAIT_MSG)),
    ]

    parity_ok = True
    for label, cam, names, exp in cases:
        js = js_pick(names, cam)
        py = soho_app._pick_consecutive_3(names, cam)
        bad = [k for k in ("ok", "status", "files", "gaps_min", "latest_time", "skipped_count", "message",
                           "nominal_gap_min", "allowed_gap_min", "indices", "latest")
               if js.get(k) != py.get(k)]
        exp_bad = [k for k, v in exp.items() if js.get(k) != v or py.get(k) != v]
        if bad or exp_bad:
            parity_ok = False
            check(f"pickConsecutive3 [{label}]", False, f"js={json.dumps(js, ensure_ascii=False)} exp_bad={exp_bad} parity={bad}")
        else:
            check(f"pickConsecutive3 [{label}]", True)
    check("pickConsecutive3: JS engine and Python app.py agree on all cases", parity_ok)

    # -----------------------------------------------------------------------
    # 2. PWA page inline pickConsecutive3 + autoCheck with the real jump list
    # -----------------------------------------------------------------------
    pwa_html = PWA_PAGE.read_text(encoding="utf-8")
    pwa_src = inline_script(pwa_html)
    pwa_prelude = load_module_prelude("auto_independent_harness.py")
    pwa_epilogue = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 40); i++) await Promise.resolve(); }
  const textRes = (text) => ({ ok: true, status: 200, text: async () => text, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) });
  const jsonRes = (obj) => ({ ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj), blob: async () => ({ size: 0, type: '' }) });
  const blobRes = () => ({ ok: true, status: 200, blob: async () => ({ size: 5000, type: 'image/jpeg', _w: 1024 }), text: async () => '', json: async () => ({}) });
  const notFound = () => ({ ok: false, status: 404, text: async () => '', json: async () => ({}), blob: async () => ({ size: 0, type: '' }) });

  // --- direct inline pickConsecutive3 check on the real 2026-12-21 C2 list ---
  const pool = ['20261221_0000_c2_1024.jpg','20261221_0012_c2_1024.jpg','20261221_0024_c2_1024.jpg',
                '20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'];
  const pk = pickConsecutive3(pool, 'C2');
  check('PWA inline pickConsecutive3 skips 03:48→04:00 jump and picks 00:12/00:24/00:36',
    pk.ok === true && pk.status === 'gap_jump' && pk.files.join('|') === '20261221_0012_c2_1024.jpg|20261221_0024_c2_1024.jpg|20261221_0036_c2_1024.jpg'
    && pk.latest_time === '04:00' && pk.gaps_min[0] === 12 && pk.gaps_min[1] === 12,
    JSON.stringify(pk));
  check('PWA inline pickConsecutive3 gap message matches the brief',
    pk.message === '⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중, 직전 연속 3장 유지)', pk.message);
  const pkWait = pickConsecutive3(['20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'], 'C2');
  check('PWA inline pickConsecutive3 reports waiting when no normal triple exists',
    pkWait.ok === false && pkWait.status === 'waiting' && pkWait.message === '⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중',
    JSON.stringify(pkWait));

  // capture the v14 6th argument (gaps_min) passed to the engine
  const origAnalyze = SohoCometEngine.analyzeFrames;
  SohoCometEngine.analyzeFrames = function (frames, cam, origSize, model, gapMin, gaps) {
    const out = origAnalyze.call(SohoCometEngine, frames, cam, origSize, model, gapMin);
    const last = __engineCalls[__engineCalls.length - 1];
    if (last) last.gaps = gaps || null;
    return out;
  };

  let c2List = pool;
  globalThis.fetch = function (url) {
    url = String(url);
    if (url.endsWith('comet_model.json')) return Promise.resolve(jsonRes({ learned_count: 4409 }));
    if (url.indexOf('soho.nascom.nasa.gov') >= 0) {
      if (url.endsWith('/')) {
        if (url.indexOf('/c2/') >= 0) return Promise.resolve(textRes(c2List.join(' ')));
        return Promise.resolve(notFound());
      }
      if (url.endsWith('.jpg')) return Promise.resolve(blobRes());
    }
    return Promise.resolve(notFound());
  };

  // --- C2 auto mode with the real jump list ---
  setToggle('autoC2', true);
  for (let i = 0; i < 600; i++) { if (E.autoLineC2.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  const line1 = E.autoLineC2.textContent;
  const files1 = E.autoFilesC2.innerHTML;
  check('PWA C2 auto finished with the previous normal triple', line1.indexOf('분석 완료') >= 0, line1);
  check('PWA C2 auto did NOT take the 03:48→04:00 jump pair',
    files1.indexOf('20261221_0036_c2_1024.jpg') >= 0 && files1.indexOf('0012') >= 0 && files1.indexOf('0024') >= 0
    && files1.indexOf('0348') < 0 && files1.indexOf('0400') < 0, files1);
  check('PWA C2 auto shows the gap warning in the status line', line1.indexOf('⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중, 직전 연속 3장 유지)') >= 0, line1);
  const call1 = __engineCalls[0] || {};
  check('PWA C2 engine call uses the kept triple cadence 12/12 (not the 192-min jump)',
    call1.cam === 'C2' && call1.gapMin === 12 && !!call1.gaps && call1.gaps[0] === 12 && call1.gaps[1] === 12, JSON.stringify(call1));

  // --- same kept triple + still jumping: skip re-analysis, keep gap notice ---
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 300; i++) { if (E.autoLineC2.textContent.indexOf('변화 없음') >= 0) break; await Promise.resolve(); }
  check('PWA C2 re-check skips while the jump persists and keeps the gap notice',
    E.autoLineC2.textContent.indexOf('변화 없음') >= 0 && E.autoLineC2.textContent.indexOf('⏳ 위성 수신 갭 감지') >= 0 && __engineCalls.length === 1,
    E.autoLineC2.textContent);

  // --- no normal triple in the whole list: waiting, no analysis ---
  c2List = ['20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'];
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 300; i++) { if (E.autoLineC2.textContent.indexOf('정상 연속 3장') >= 0) break; await Promise.resolve(); }
  check('PWA C2 waiting state when no normal triple exists (no engine call)',
    E.autoLineC2.textContent.indexOf('⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중') >= 0 && __engineCalls.length === 1 && E.autoLineC2.textContent.indexOf('확인 실패') < 0,
    E.autoLineC2.textContent);

  // --- non-uniform cadence warning surfaces in the auto summary ---
  const origAnalyze2 = SohoCometEngine.analyzeFrames;
  SohoCometEngine.analyzeFrames = function (frames, cam, origSize, model, gapMin, gaps) {
    const out = origAnalyze2.call(SohoCometEngine, frames, cam, origSize, model, gapMin, gaps);
    out.is_uniform_cadence = false;
    out.cadence_warning = '⚠️ 비정상 시간 점프(프레임 간격 불균일) — 확실 후보 승격 점수 감점';
    return out;
  };
  c2List = ['20261221_1000_c2_1024.jpg','20261221_1012_c2_1024.jpg','20261221_1024_c2_1024.jpg'];
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 600; i++) { if (E.autoLineC2.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('PWA auto summary shows the non-uniform cadence warning when is_uniform_cadence=false',
    E.autoSummaryC2.textContent.indexOf('⚠️ 비정상 시간 점프') >= 0, E.autoSummaryC2.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('PWA time-jump harness failed');
})();
"""
    res, err = run_js_async(pwa_prelude, pwa_src, pwa_epilogue)
    if res is None:
        check("PWA page script runs in mocked DOM", False, err or "no results")
    else:
        for r in res:
            results.append(r if r.startswith("PASS ") else "FAIL " + r[5:])
        if err:
            check("PWA page epilogue completed without runtime error", False, err)

    # -----------------------------------------------------------------------
    # 3. Mini-app page inline pickConsecutive3 + autoCheck flow
    # -----------------------------------------------------------------------
    mini_html = MINI_PAGE.read_text(encoding="utf-8")
    mini_src = inline_script(mini_html)
    mini_prelude = load_module_prelude("mini_app_auto_independent_harness.py")
    mini_epilogue = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 40); i++) await Promise.resolve(); }
  const jsonRes = (obj) => ({ ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj) });
  const pool = ['20261221_0000_c2_1024.jpg','20261221_0012_c2_1024.jpg','20261221_0024_c2_1024.jpg',
                '20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'];
  const picked = ['20261221_0012_c2_1024.jpg','20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg'];
  const mkFiles = (names) => names.map((n) => ({ name: n, image: 'api/latest_image?cam=c2&name=' + n, orig_w: 1024, orig_h: 1024 }));
  const GAP_MSG = '⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중, 직전 연속 3장 유지)';
  const WAIT_MSG = '⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중';

  // direct inline pickConsecutive3 check
  const pk = pickConsecutive3(pool, 'C2');
  check('Mini-app inline pickConsecutive3 skips the 192-min jump and keeps 00:12/00:24/00:36',
    pk.ok === true && pk.status === 'gap_jump' && pk.files.join('|') === picked.join('|') && pk.message === GAP_MSG,
    JSON.stringify(pk));
  const pkWait = pickConsecutive3(['20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'], 'C2');
  check('Mini-app inline pickConsecutive3 reports waiting when no normal triple exists',
    pkWait.ok === false && pkWait.status === 'waiting' && pkWait.message === WAIT_MSG, JSON.stringify(pkWait));

  let latest = { ok: true, camera: 'C2', waiting: true, cadence_status: 'waiting', cadence_message: WAIT_MSG,
                 files: [], latest_key: '', names: ['20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'] };
  let forceNonUniform = false;
  globalThis.__analyzeCalls = [];
  function makeResult(cam) {
    return {
      ok: true, camera: cam,
      candidates: [{ score: 91.1, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
        pts_512: [[10, 10], [20, 20], [30, 30]], pts_orig: [[20, 20], [40, 40], [60, 60]], pts_1024: [[40, 40], [80, 80], [120, 120]],
        known_match: null, predicted_group: 'Kreutz-C2', group_similarity: 0.9, morphology: { comet_likeness: 0.8 } }],
      bg_stars: [], weak_candidates: [], weak_count: 0, rejected_speed_count: 0, candidate_cutoff: 70,
      reports_checked: 80, known_reports_for_camera: 40, learned_count: 4409, model_info: { years_covered: '2000~2026' },
      is_uniform_cadence: !forceNonUniform,
      cadence_warning: forceNonUniform ? '⚠️ 비정상 시간 점프(프레임 간격 불균일) — 확실 후보 승격 점수 감점' : '',
    };
  }
  globalThis.fetch = function (url, opts) {
    url = String(url);
    if (url.indexOf('api/latest?cam=c2') === 0) return Promise.resolve(jsonRes(latest));
    if (url.indexOf('api/latest_image') === 0) return Promise.resolve({ ok: true, status: 200, json: async () => ({}), text: async () => '' });
    if (url.indexOf('api/analyze') === 0) {
      const body = JSON.parse(opts.body);
      __analyzeCalls.push({ cam: body.camera, orig_size: body.orig_size, gap_min: body.gap_min,
        gap12_min: body.gap12_min, gap23_min: body.gap23_min, images: body.images.length });
      return Promise.resolve(jsonRes(makeResult(body.camera)));
    }
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}), text: async () => '' });
  };

  // 1) waiting: no api/analyze call at all
  setToggle('autoC2', true);
  for (let i = 0; i < 300; i++) { if (E.autoLineC2.textContent.indexOf('정상 연속 3장') >= 0) break; await Promise.resolve(); }
  check('Mini-app C2 waiting status shown and no analysis run',
    E.autoLineC2.textContent.indexOf(WAIT_MSG) >= 0 && __analyzeCalls.length === 0 && E.autoLineC2.textContent.indexOf('확인 실패') < 0,
    E.autoLineC2.textContent);

  // 2) gap jump: previous normal triple analyzed with gap 12/12 and the gap message
  latest = { ok: true, camera: 'C2', waiting: false, cadence_status: 'gap_jump', cadence_message: GAP_MSG,
             latest_file: '20261221_0400_c2_1024.jpg', latest_time: '04:00', gaps_min: [12, 12],
             gap12_min: 12, gap23_min: 12, latest_key: picked.join('|'), files: mkFiles(picked), names: pool, skipped_count: 2 };
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 600; i++) { if (E.autoLineC2.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  const line2 = E.autoLineC2.textContent;
  const files2 = E.autoFilesC2.innerHTML;
  check('Mini-app C2 gap-jump auto finished with the kept triple (not 03:48/04:00)',
    line2.indexOf('분석 완료') >= 0 && files2.indexOf('0012') >= 0 && files2.indexOf('0024') >= 0 && files2.indexOf('0036') >= 0
    && files2.indexOf('0348') < 0 && files2.indexOf('0400') < 0, files2);
  check('Mini-app C2 gap warning shown in the status line', line2.indexOf(GAP_MSG) >= 0, line2);
  const ac1 = __analyzeCalls[0] || {};
  check('Mini-app analyze call sends gap_min 12 + gap12/gap23 12 (not the 192-min jump)',
    __analyzeCalls.length === 1 && ac1.cam === 'C2' && ac1.gap_min === 12 && ac1.gap12_min === 12 && ac1.gap23_min === 12, JSON.stringify(ac1));

  // 3) same kept triple while the jump persists: skip + notice
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 300; i++) { if (E.autoLineC2.textContent.indexOf('변화 없음') >= 0) break; await Promise.resolve(); }
  check('Mini-app C2 re-check skips while the jump persists and keeps the gap notice',
    E.autoLineC2.textContent.indexOf('변화 없음') >= 0 && E.autoLineC2.textContent.indexOf('⏳ 위성 수신 갭 감지') >= 0 && __analyzeCalls.length === 1,
    E.autoLineC2.textContent);

  // 4) waiting again after a normal triple: no analysis
  latest = { ok: true, camera: 'C2', waiting: true, cadence_status: 'waiting', cadence_message: WAIT_MSG,
             files: [], latest_key: '', names: ['20261221_0024_c2_1024.jpg','20261221_0036_c2_1024.jpg','20261221_0348_c2_1024.jpg','20261221_0400_c2_1024.jpg'] };
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 300; i++) { if (E.autoLineC2.textContent.indexOf('정상 연속 3장') >= 0) break; await Promise.resolve(); }
  check('Mini-app C2 waiting state after prior result does not analyze',
    E.autoLineC2.textContent.indexOf(WAIT_MSG) >= 0 && __analyzeCalls.length === 1, E.autoLineC2.textContent);

  // 5) non-uniform cadence warning surfaces in the panel summary
  forceNonUniform = true;
  const normal = ['20261221_1000_c2_1024.jpg','20261221_1012_c2_1024.jpg','20261221_1024_c2_1024.jpg'];
  latest = { ok: true, camera: 'C2', waiting: false, cadence_status: 'ok', cadence_message: '',
             latest_time: '10:24', gap12_min: 12, gap23_min: 12, latest_key: normal.join('|'),
             files: mkFiles(normal), names: normal };
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 600; i++) { if (E.autoLineC2.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('Mini-app auto summary shows the non-uniform cadence warning when is_uniform_cadence=false',
    E.autoSummaryC2.textContent.indexOf('⚠️ 비정상 시간 점프') >= 0, E.autoSummaryC2.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('mini-app time-jump harness failed');
})();
"""
    res, err = run_js_async(mini_prelude, mini_src, mini_epilogue)
    if res is None:
        check("Mini-app page script runs in mocked DOM", False, err or "no results")
    else:
        for r in res:
            results.append(r if r.startswith("PASS ") else "FAIL " + r[5:])
        if err:
            check("Mini-app page epilogue completed without runtime error", False, err)

    # -----------------------------------------------------------------------
    # 4. Engine cadence guard: JS vs Python + real fixture discount
    # -----------------------------------------------------------------------
    cad_cases = [
        ("C2", 30, None, None, False),
        ("C2", 24, None, None, True),
        ("C2", 24.01, None, None, False),
        ("C2", 12, 6, 24, False),   # ratio 4.0 > 2.0
        ("C2", 12, 6, 12, True),    # ratio 2.0 not above
        ("C2", 12, 12, 12, True),
        ("CCOR1", 30, None, None, True),
        ("CCOR1", None, 7.5, 30, False),
        ("HI1A", 80, None, None, True),
        ("HI1A", 81, None, None, False),
        ("HI1A", None, 20, 80, False),
    ]
    for cam, g, g12, g23, expect_uniform in cad_cases:
        py = soho_app._evaluate_cadence(g, cam, g12, g23)
        js = json.loads(ctx.eval("JSON.stringify(SohoCometEngine.evaluateCadence(%s, %s, %s, %s))" % (
            json.dumps(g), json.dumps(cam), json.dumps(g12), json.dumps(g23))))
        same = (py["is_uniform"] == js["is_uniform"] and py["penalty"] == js["penalty"]
                and py["warning"] == js["warning"] and py["ratio"] == js["ratio"]
                and py["gap12"] == js["gap12"] and py["gap23"] == js["gap23"]
                and py["nominal"] == js["nominal"] and py["is_uniform"] == expect_uniform)
        check(f"evaluateCadence [{cam} gap={g} gaps=({g12},{g23}) -> uniform={expect_uniform}]", same,
              f"py={py} js={js}")

    # Real C2_synthetic fixture: baseline score 71.6 confident; with gap12=6, gap23=24 (ratio 4.0,
    # gap_min stays 12 so only the cadence penalty applies) -> 71.6 * 0.75 = 53.7 (demoted to weak).
    fix_res = json.loads((FIX / "C2_synthetic_python_result.json").read_text(encoding="utf-8"))
    base_score = fix_res["candidates"][0]["score"] if fix_res["candidates"] else None
    check("C2_synthetic baseline fixture is a 70+ candidate under uniform cadence",
          fix_res["is_uniform_cadence"] is True and base_score is not None and base_score >= 70.0, str(base_score))

    import numpy as np
    from PIL import Image

    imgs_b64 = []
    for i in range(3):
        arr = np.fromfile(FIX / f"C2_synthetic_f{i}.f32", dtype="<f4").reshape(512, 512)
        im = Image.fromarray(np.clip(np.rint(arr), 0, 255).astype(np.uint8), mode="L")
        buf = io.BytesIO()
        im.save(buf, "PNG")
        imgs_b64.append("data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii"))

    client = soho_app.app.test_client()
    resp = client.post("/api/analyze", json={
        "images": imgs_b64, "camera": "C2", "orig_size": 1024,
        "gap_min": 12.0, "gap12_min": 6.0, "gap23_min": 24.0,
    })
    check("POST /api/analyze with gap12=6, gap23=24 returns 200", resp.status_code == 200, str(resp.status_code))
    py_res = resp.get_json()
    expected_score = round(base_score * 0.75, 1) if base_score is not None else None
    check("non-uniform cadence run flags is_uniform_cadence=false + warning + penalty 0.75 + ratio 4",
          py_res.get("is_uniform_cadence") is False
          and py_res.get("cadence_warning") == CADENCE_WARNING
          and py_res.get("cadence_penalty") == 0.75
          and py_res.get("cadence_gap_ratio") == 4.0
          and py_res.get("cadence_gap12_min") == 6.0 and py_res.get("cadence_gap23_min") == 24.0,
          json.dumps({k: py_res.get(k) for k in ("is_uniform_cadence", "cadence_warning", "cadence_penalty",
                                                 "cadence_gap_ratio", "cadence_gap12_min", "cadence_gap23_min")}, ensure_ascii=False))
    check("non-uniform time jump demotes the 71.6 confident candidate below 70 (score * 0.75)",
          len(py_res.get("candidates") or []) == 0
          and len(py_res.get("weak_candidates") or []) >= 1
          and py_res["weak_candidates"][0]["score"] == expected_score,
          f"candidates={[c['score'] for c in py_res.get('candidates', [])]} weak={[w['score'] for w in py_res.get('weak_candidates', [])]} expected={expected_score}")

    # JS engine on the same f32 inputs + same gaps must match the Python JSON field-for-field
    ctx2 = Context()
    ctx2.add_callable("read_b64", lambda p: base64.b64encode(open(p, "rb").read()).decode("ascii"))
    ctx2.eval("""
function b64ToF32(b64) {
  var chars='ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
  var table=new Int16Array(128).fill(-1);
  for (var i=0;i<chars.length;i++) table[chars.charCodeAt(i)]=i;
  var len=b64.length, pad=0;
  if (b64.charAt(len-1)==='=') pad++;
  if (b64.charAt(len-2)==='=') pad++;
  var out=new Uint8Array((len/4)*3-pad), p=0;
  for (i=0;i<len;i+=4) {
    var c0=table[b64.charCodeAt(i)], c1=table[b64.charCodeAt(i+1)];
    var ch2=b64.charCodeAt(i+2), ch3=b64.charCodeAt(i+3);
    var c2=ch2===61?-1:table[ch2], c3=ch3===61?-1:table[ch3];
    out[p++]=(c0<<2)|(c1>>4);
    if (c2>=0) out[p++]=((c1&15)<<4)|(c2>>2);
    if (c3>=0) out[p++]=((c2&3)<<6)|c3;
  }
  return new Float32Array(out.buffer);
}
""")
    ctx2.eval(ENGINE_JS.read_text(encoding="utf-8"))
    ctx2.add_callable("read_model", lambda: (SITE / "comet_model.json").read_text(encoding="utf-8"))
    ctx2.eval("var MODEL = JSON.parse(read_model());")
    js_code = ("var fr=[b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s')),b64ToF32(read_b64('%s'))];"
               "JSON.stringify(SohoCometEngine.analyzeFrames(fr,'C2',1024,MODEL,12.0,[6.0,24.0]))") % (
        FIX / "C2_synthetic_f0.f32", FIX / "C2_synthetic_f1.f32", FIX / "C2_synthetic_f2.f32")
    js_res = json.loads(ctx2.eval(js_code))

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
        elif a != b:
            diffs.append((path, a, b))
        return diffs

    diffs = compare(py_res, js_res)
    check("engine.js analyzeFrames(..., gap_min=12, gaps=[6,24]) matches Python JSON exactly", not diffs,
          json.dumps(diffs[:8], ensure_ascii=False))

    # -----------------------------------------------------------------------
    # 5. All 10 normal fixture scenarios stay uniform & identical to the pre-v14 scores
    # -----------------------------------------------------------------------
    manifest = json.loads((FIX / "manifest.json").read_text(encoding="utf-8"))
    uniform_ok = True
    bad = []
    for item in manifest:
        d = json.loads((FIX / item["python_result"]).read_text(encoding="utf-8"))
        if d.get("is_uniform_cadence") is not True or d.get("cadence_penalty") != 1.0 or d.get("cadence_warning") != "":
            uniform_ok = False
            bad.append(item["name"])
    check("all 10 normal fixture scenarios keep is_uniform_cadence=true, penalty 1.0, no warning",
          uniform_ok and len(manifest) == 10, f"count={len(manifest)} bad={bad}")

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
