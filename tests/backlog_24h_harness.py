#!/usr/bin/env python3
"""v19 deterministic harness: ⏪ backlog scan 24-hour window (PWA + Pickle mini-app + backend).

Verifies the v19 "밀린 후보 검사 24시간" upgrade end to end without the network:

  Static (both PWA index.html and Pickle mini-app index.html):
    - BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000, DISCOVERY_HISTORY_TTL_MS = 24h
    - no 10-frame fallback remains (BACKLOG_FALLBACK_FRAMES / 최신 10프레임 gone)
    - both buttons exist: ⏪ 밀린 후보 검사 (최대 24시간) + 🕓 24시간 전체 다시 검사

  PWA (QuickJS, mocked DOM/Canvas/fetch, controlled clock):
    - first visit (no last_seen): scans EVERY normal consecutive triple in the last 24h
      ending at the newest frame — ~119 windows for 12-min C2 frames, NOT capped at 10 frames
    - frames / windows older than newest-24h are cut (cutFrames counted, first window starts
      at the exact 24h boundary frame)
    - recent last_seen (within 24h): only windows from last_seen (2-frame overlap) to newest
    - last_seen older than 24h: falls back to the full 24h scan
    - full:true (🕓 button): re-scans the full 24h even with a recent last_seen
    - HI1A upload lag: 24h window is anchored at the newest available frame, not wall clock
    - CCOR1 list: >24h jpegs.json list is cut to the 24h window
    - C2/C3 24h fetch requests BOTH yesterday and today UTC date folders (and merges names);
      also at the 00:05 UTC midnight boundary
    - SECCHI backlog fetch reads the newest 3 available day folders (covers 24h + upload lag)
    - UI: main button finds no backlog when last_seen is latest; 🕓 button analyses all
      24h windows, progress/status update, yieldFrame (requestAnimationFrame) is used,
      and clicking ⏹️ during the 24h scan stops after the current window

  Pickle mini-app page (QuickJS, api/* mocked):
    - backlogFetchNames sends backlog=1 without since for first visit / stale / full rescan
    - sends since=<recent last_seen> for a normal incremental backlog scan
    - buildBacklogWindows 24h cutoff matches the PWA

  Mini-app backend (app.py, requests mocked, Flask test client):
    - BACKLOG_WINDOW_MS = 24h
    - /api/latest?cam=c2|c3&backlog=1 fetches yesterday UTC + today UTC folders (even with since)
    - /api/latest?cam=hi1a&backlog=1 reads only the newest 3 SECCHI day folders (24h + HI1A lag)

Usage: python3 tests/backlog_24h_harness.py
"""
import importlib.util
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PWA_PAGE = ROOT / "index.html"
MINI_DIR = ROOT.parent.parent / "mini-apps" / "soho-comet-ai"
MINI_PAGE = MINI_DIR / "index.html"
APP_PY = MINI_DIR / "app.py"

T0 = 1797831015000  # 2026-12-21 05:30:15 UTC = 14:30:15 KST


def _load_discovery_harness():
    spec = importlib.util.spec_from_file_location(
        "_discovery_history_12h_harness_for_v19", ROOT / "tests" / "discovery_history_12h_harness.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DH = _load_discovery_harness()
PRELUDE = DH.PRELUDE


def _ms(name: str) -> int:
    m = re.match(r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})?", name)
    y, mo, d, hh, mm = (int(m.group(i)) for i in range(1, 6))
    ss = int(m.group(6)) if m.group(6) else 0
    return int(datetime(y, mo, d, hh, mm, ss, tzinfo=timezone.utc).timestamp() * 1000)


def _series(prefix: str, start: datetime, count: int, step_min: int) -> list[str]:
    out = []
    t = start
    for _ in range(count):
        out.append(t.strftime("%Y%m%d_%H%M") + prefix)
        t += timedelta(minutes=step_min)
    return out


# C2: 30h of 12-min frames ending 2026-12-21 05:24 UTC (newest). 24h cutoff = 2026-12-20 05:24.
D24 = _series("_c2_1024.jpg", datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc), 148, 12)
D24_LATEST = _ms(D24[-1])
D24_CUTOFF = D24_LATEST - 24 * 3600 * 1000
D24_INCLUDED = [n for n in D24 if _ms(n) >= D24_CUTOFF]
EXPECT_D24_CUT = D24.index(D24_INCLUDED[0])
EXPECT_D24_WINDOWS = len(D24_INCLUDED) - 2
assert D24[-1].startswith("20261221_0524")
assert EXPECT_D24_CUT == 27 and len(D24_INCLUDED) == 121 and EXPECT_D24_WINDOWS == 119

# CCOR1: 29h15m of 15-min frames ending 2026-12-21 05:15 UTC.
CCOR1_30H = _series("_ccor1_1024by960.jpg", datetime(2026, 12, 20, 0, 0, tzinfo=timezone.utc), 118, 15)
CCOR1_LATEST = _ms(CCOR1_30H[-1])
CCOR1_INCLUDED = [n for n in CCOR1_30H if _ms(n) >= CCOR1_LATEST - 24 * 3600 * 1000]
EXPECT_CCOR1_CUT = CCOR1_30H.index(CCOR1_INCLUDED[0])
EXPECT_CCOR1_WINDOWS = len(CCOR1_INCLUDED) - 2
assert CCOR1_30H[-1].startswith("20261221_0515")
assert EXPECT_CCOR1_CUT == 21 and EXPECT_CCOR1_WINDOWS == 95

# HI1A: upload-lagged SECCHI frames ending 2026-12-18 23:20 UTC (now is 2026-12-21 05:30 UTC).
HI1A_DELAYED = _series("_tbh1A.png", datetime(2026, 12, 17, 12, 0, tzinfo=timezone.utc), 54, 40)
HI1A_LATEST = _ms(HI1A_DELAYED[-1])
HI1A_INCLUDED = [n for n in HI1A_DELAYED if _ms(n) >= HI1A_LATEST - 24 * 3600 * 1000]
EXPECT_HI_CUT = HI1A_DELAYED.index(HI1A_INCLUDED[0])
EXPECT_HI_WINDOWS = len(HI1A_INCLUDED) - 2
assert HI1A_DELAYED[-1].startswith("20261218_2320")
assert EXPECT_HI_CUT == 17 and EXPECT_HI_WINDOWS == 35

# PWA day-folder fetch data (yesterday + today relative to T0 = 2026-12-21 05:30 UTC)
DAY_MAP = {
    "20261220": ["20261220_2340_c2_1024.jpg", "20261220_2352_c2_1024.jpg"],
    "20261221": ["20261221_0500_c2_1024.jpg", "20261221_0512_c2_1024.jpg"],
}
SECCHI_DAY_MAP = {
    "20261215": ["20261215_120000_tbh1A.png", "20261215_124000_tbh1A.png", "20261215_132000_tbh1A.png"],
    "20261216": ["20261216_120000_tbh1A.png", "20261216_124000_tbh1A.png", "20261216_132000_tbh1A.png"],
    "20261217": ["20261217_120000_tbh1A.png", "20261217_124000_tbh1A.png", "20261217_132000_tbh1A.png"],
    "20261218": ["20261218_220000_tbh1A.png", "20261218_224000_tbh1A.png", "20261218_232000_tbh1A.png"],
}

CLOCK_PRELUDE = r"""
globalThis.__rafCalls = 0;
globalThis.requestAnimationFrame = (cb) => {
  globalThis.__rafCalls++;
  Promise.resolve().then(() => cb(0));
  return globalThis.__rafCalls;
};
const __RealDate = Date;
class __MockDate extends __RealDate {
  constructor(...args) { if (args.length === 0) super(__now); else super(...args); }
  static now() { return __now; }
}
globalThis.Date = __MockDate;
"""

PWA_FETCH_EXTRA = r"""
globalThis.__fetchedUrls = [];
globalThis.__dayMap = __DAY_MAP__;
globalThis.__secchiDayMap = __SECCHI_DAY_MAP__;
globalThis.__yearDays = ['20261215', '20261216', '20261217', '20261218'];
const __pwaOrigFetch = globalThis.fetch;
function __mkText(t) { return { ok: true, status: 200, text: async () => t, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) }; }
globalThis.fetch = function (url, opts) {
  url = String(url);
  __fetchedUrls.push(url);
  if (url.indexOf('soho.nascom.nasa.gov') >= 0) {
    const m = /\/(\d{8})\/(?:\?|$)/.exec(url);
    if (m) {
      const names = __dayMap[m[1]] || [];
      return Promise.resolve(__mkText(names.map((n) => '<a href="' + n + '">' + n + '</a>').join('\n')));
    }
  }
  if (url.indexOf('secchi.nrl.navy.mil') >= 0) {
    const m = /\/\d{4}\/(\d{8})\/1024\//.exec(url);
    if (m) {
      const names = __secchiDayMap[m[1]] || [];
      return Promise.resolve(__mkText(names.map((n) => '<a href="' + n + '">' + n + '</a>').join('\n')));
    }
    if (/\/hi\/\d{4}\/(?:\?|$)/.test(url)) {
      return Promise.resolve(__mkText(__yearDays.map((d) => '<a href="' + d + '/">' + d + '/</a>').join('\n')));
    }
  }
  return __pwaOrigFetch(url, opts);
};
"""

MINI_FETCH_EXTRA = r"""
globalThis.__urls = [];
const __miniOrigFetch = globalThis.fetch;
globalThis.fetch = function (url, opts) {
  __urls.push(String(url));
  return __miniOrigFetch(url, opts);
};
"""


def new_ctx(html: str, mode: str, storage: dict, now_ms: int, extras: list[str], globals_js: str = ""):
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found")
    src = scripts[-1]
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{mode}';")
    ctx.eval(PRELUDE)
    ctx.eval(f"globalThis.__now = {now_ms};")
    ctx.eval(CLOCK_PRELUDE)
    ctx.eval("globalThis.__storage = " + json.dumps(storage) + ";")
    if globals_js:
        ctx.eval(globals_js)
    for ex in extras:
        ctx.eval(ex)
    ctx.eval(src)
    return ctx


def pump(ctx, limit=900000):
    for _ in range(limit):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:  # noqa: BLE001
            return str(e)
    return None


EPILOGUE_PWA_UNIT = r"""
(async () => {
  const results = [];
  globalThis.__results = results;
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const T0 = __now;
  const D24 = __D24, HI1A = __HI1A_DELAYED, CCOR1 = __CCOR1_30H;

  check('PWA BACKLOG_WINDOW_MS = 24h constant', typeof BACKLOG_WINDOW_MS === 'number' && BACKLOG_WINDOW_MS === 24 * 60 * 60 * 1000, String(BACKLOG_WINDOW_MS));
  check('PWA DISCOVERY_HISTORY_TTL_MS = 24h constant', typeof DISCOVERY_HISTORY_TTL_MS === 'number' && DISCOVERY_HISTORY_TTL_MS === 24 * 60 * 60 * 1000, String(DISCOVERY_HISTORY_TTL_MS));
  check('yieldFrame helper exists for UI repaint', typeof yieldFrame === 'function');

  // ---- first visit: every normal triple in the last 24h, no 10-frame cap ----
  const wFull = buildBacklogWindows('C2', D24, null, { nowMs: T0 });
  check('first visit (no last_seen): full 24h scan, no 10-frame cap (119 windows)',
    wFull.mode === '24h' && wFull.windows.length === __EXPECT_D24_WINDOWS && wFull.windows.length > 8
      && wFull.windows[0].names[0] === D24[__EXPECT_D24_CUT],
    'mode=' + wFull.mode + ' windows=' + wFull.windows.length + ' first=' + (wFull.windows[0] && wFull.windows[0].names[0]));
  check('first visit: frames older than newest-24h are cut (27 frames)',
    wFull.cutFrames === __EXPECT_D24_CUT && wFull.totalFrames === D24.length
      && wFull.anchorMs === __D24_LATEST && wFull.cutoffMs === __D24_LATEST - 86400000,
    'cut=' + wFull.cutFrames + ' anchor=' + wFull.anchorMs + ' cutoff=' + wFull.cutoffMs);
  check('every window lies inside the 24h cutoff',
    wFull.windows.every((w) => w.times[0] >= __D24_LATEST - 86400000 && w.times[2] <= __D24_LATEST),
    'windows=' + wFull.windows.length);
  check('window spanning the UTC midnight boundary is kept (yesterday -> today folder)',
    wFull.windows.some((w) => w.times[0] < Date.UTC(2026, 11, 21, 0, 0) && w.times[2] > Date.UTC(2026, 11, 21, 0, 0)),
    JSON.stringify(wFull.windows.filter((w) => w.times[0] < Date.UTC(2026, 11, 21, 0, 0) && w.times[2] > Date.UTC(2026, 11, 21, 0, 0)).slice(0, 1)));

  // ---- recent last_seen: only since last_seen (2-frame overlap) to newest ----
  const lastIdx = D24.length - 6;
  const recentSeen = { lastFrameTimeMs: parseFrameTimeMs(D24[lastIdx]), lastFile: D24[lastIdx] };
  const p = lastIdx + 1;
  const expSinceWindows = D24.length - p;
  const wSince = buildBacklogWindows('C2', D24, recentSeen, { nowMs: T0 });
  check('recent last_seen (<24h): scans since last_seen with 2-frame overlap, not the whole 24h',
    wSince.mode === 'since' && wSince.windows.length === expSinceWindows && wSince.windows.length < wFull.windows.length,
    'mode=' + wSince.mode + ' windows=' + wSince.windows.length + ' expected=' + expSinceWindows);
  check('recent last_seen: first window starts 2 frames before first new frame, last ends at newest',
    wSince.firstNewIndex >= 0 && wSince.frames[wSince.firstNewIndex].name === D24[p]
      && wSince.windows[0].names[0] === D24[p - 2]
      && wSince.windows[wSince.windows.length - 1].names[2] === D24[D24.length - 1],
    (wSince.windows[0] && wSince.windows[0].names.join('|')) + ' .. ' + (wSince.windows[wSince.windows.length - 1] && wSince.windows[wSince.windows.length - 1].names.join('|')));

  // ---- last_seen older than 24h -> full 24h fallback ----
  const staleSeen = { lastFrameTimeMs: T0 - 25 * 3600 * 1000, lastFile: '20261220_0430_c2_1024.jpg' };
  const wStale = buildBacklogWindows('C2', D24, staleSeen, { nowMs: T0 });
  check('last_seen older than 24h falls back to the full 24h scan',
    wStale.mode === '24h' && wStale.windows.length === wFull.windows.length
      && wStale.windows[0].names[0] === D24[__EXPECT_D24_CUT],
    'mode=' + wStale.mode + ' windows=' + wStale.windows.length);

  // ---- full 24h re-scan ignores a recent last_seen ----
  const wForce = buildBacklogWindows('C2', D24, recentSeen, { nowMs: T0, full: true });
  check('full:true (24h rescan) ignores recent last_seen and scans all 24h windows',
    wForce.mode === '24h' && wForce.windows.length === wFull.windows.length,
    'mode=' + wForce.mode + ' windows=' + wForce.windows.length);

  // ---- HI1A upload lag: anchor at newest available frame ----
  const wHi = buildBacklogWindows('HI1A', HI1A, null, { nowMs: T0 });
  const hiLatest = parseFrameTimeMs(HI1A[HI1A.length - 1]);
  check('HI1A upload lag: 24h window ends at newest available frame, cut older frames, keeps 40-min triples',
    wHi.mode === '24h' && wHi.anchorMs === hiLatest && wHi.anchorMs < T0 - 24 * 3600 * 1000
      && wHi.cutFrames === __EXPECT_HI_CUT && wHi.windows.length === __EXPECT_HI_WINDOWS && wHi.skipped_gap === 0,
    'anchor=' + wHi.anchorMs + ' latest=' + hiLatest + ' cut=' + wHi.cutFrames + ' windows=' + wHi.windows.length);

  // ---- CCOR1: full jpegs.json list cut to 24h ----
  const wCcor = buildBacklogWindows('CCOR1', CCOR1, null, { nowMs: T0 });
  check('CCOR1 >24h list cut to 24h window with 15-min triples (95 windows)',
    wCcor.mode === '24h' && wCcor.cutFrames === __EXPECT_CCOR1_CUT && wCcor.windows.length === __EXPECT_CCOR1_WINDOWS,
    'cut=' + wCcor.cutFrames + ' windows=' + wCcor.windows.length);

  // ---- PWA date folders: yesterday + today UTC ----
  const urlsBefore = __fetchedUrls.length;
  const namesC2 = await fetchNasaBacklogNames('C2', null);
  const urlsC2 = __fetchedUrls.slice(urlsBefore).filter((u) => u.indexOf('soho.nascom.nasa.gov') >= 0);
  check('PWA C2 24h fetch requests BOTH yesterday (20261220) and today (20261221) UTC folders',
    urlsC2.some((u) => u.indexOf('/2026/c2/20261220/') >= 0) && urlsC2.some((u) => u.indexOf('/2026/c2/20261221/') >= 0),
    JSON.stringify(urlsC2));
  check('PWA C2 24h fetch merges frame names from both day folders',
    namesC2.length === 4 && namesC2.indexOf('20261220_2340_c2_1024.jpg') >= 0 && namesC2.indexOf('20261221_0512_c2_1024.jpg') >= 0,
    JSON.stringify(namesC2));
  const urlsBeforeC3 = __fetchedUrls.length;
  await fetchNasaBacklogNames('C3', null);
  const urlsC3 = __fetchedUrls.slice(urlsBeforeC3).filter((u) => u.indexOf('soho.nascom.nasa.gov') >= 0);
  check('PWA C3 24h fetch also requests yesterday + today UTC folders',
    urlsC3.some((u) => u.indexOf('/2026/c3/20261220/') >= 0) && urlsC3.some((u) => u.indexOf('/2026/c3/20261221/') >= 0),
    JSON.stringify(urlsC3));

  // UTC midnight boundary (00:05 UTC still needs yesterday + today folders)
  const realNow = __now;
  __now = Date.UTC(2026, 11, 21, 0, 5, 0);
  const urlsBeforeMid = __fetchedUrls.length;
  await fetchNasaBacklogNames('C2', null);
  const urlsMid = __fetchedUrls.slice(urlsBeforeMid).filter((u) => u.indexOf('soho.nascom.nasa.gov') >= 0);
  __now = realNow;
  check('UTC midnight boundary (00:05 UTC): still requests yesterday + today folders',
    urlsMid.some((u) => u.indexOf('/2026/c2/20261220/') >= 0) && urlsMid.some((u) => u.indexOf('/2026/c2/20261221/') >= 0),
    JSON.stringify(urlsMid));

  // SECCHI newest 3 day folders (covers 24h + upload lag)
  const urlsBeforeSec = __fetchedUrls.length;
  const secNames = await fetchSecchiBacklogNames('HI1A', null);
  const urlsSec = __fetchedUrls.slice(urlsBeforeSec).filter((u) => u.indexOf('secchi.nrl.navy.mil') >= 0);
  const secDays = Array.from(new Set(urlsSec.join(' ').match(/\/hi\/\d{4}\/(\d{8})\/1024\//g) || [])).sort();
  check('PWA SECCHI HI1A backlog fetch reads only the newest 3 available day folders (not older days)',
    urlsSec.some((u) => u.indexOf('/20261216/1024/') >= 0) && urlsSec.some((u) => u.indexOf('/20261217/1024/') >= 0)
      && urlsSec.some((u) => u.indexOf('/20261218/1024/') >= 0) && !urlsSec.some((u) => u.indexOf('/20261215/1024/') >= 0),
    JSON.stringify(urlsSec));
  check('PWA SECCHI fetch merges frames from newest 3 day folders',
    secNames.length === 9 && secNames.indexOf('20261218_232000_tbh1A.png') >= 0 && secNames.indexOf('20261216_120000_tbh1A.png') >= 0,
    JSON.stringify(secNames));

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('PWA unit failed');
})();
"""

EPILOGUE_PWA_UI = r"""
(async () => {
  const results = [];
  globalThis.__results = results;
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const T0 = __now;
  async function waitFor(pred, limit) {
    for (let i = 0; i < (limit || 120000); i++) {
      await Promise.resolve();
      if (pred()) return true;
    }
    return false;
  }
  const statusEl = document.getElementById('backlogStatus');
  const statusLog = [];
  let statusVal = statusEl.textContent || '';
  Object.defineProperty(statusEl, 'textContent', {
    configurable: true,
    get() { return statusVal; },
    set(v) { statusVal = String(v); statusLog.push(statusVal); },
  });
  const fullDisabledLog = [];
  let fullDisabled = false;
  Object.defineProperty(E.backlogFullScanBtn, 'disabled', {
    configurable: true,
    get() { return fullDisabled; },
    set(v) { fullDisabled = Boolean(v); fullDisabledLog.push(fullDisabled); },
  });

  check('init rows show recent last_seen as 📡 최대 24시간 이어서 검사', 
    E.backlogCamC2.textContent.indexOf('최대 24시간 이어서 검사') >= 0, E.backlogCamC2.textContent);

  // 1) main button: last_seen is already latest -> no backlog, no analysis
  const engineBefore = (__engineCalls || []).length;
  E.backlogScanBtn.dispatch('click');
  const okMain = await waitFor(() => statusVal.indexOf('추가 분석 없음') >= 0 || statusVal.indexOf('오류:') >= 0);
  check('main ⏪ button with recent last_seen finds no backlog and analyses nothing',
    okMain && statusVal.indexOf('최신 상태 6개 카메라') >= 0 && (__engineCalls || []).length === engineBefore,
    statusVal);

  // 2) full 24h re-scan button
  let expectedFull = 0;
  AUTO_CAMERAS.forEach((c) => {
    expectedFull += buildBacklogWindows(c.key, FRAME_SETS[c.key], null, { nowMs: T0 }).windows.length;
  });
  check('expected full 24h windows > 0 across cameras', expectedFull > 10, 'expected=' + expectedFull);
  const engineMid = (__engineCalls || []).length;
  const rafMid = __rafCalls;
  statusLog.length = 0;
  E.backlogFullScanBtn.dispatch('click');
  const okFull = await waitFor(() => statusVal.indexOf('24시간 전체 검사 완료') >= 0 || statusVal.indexOf('오류:') >= 0, 200000);
  const engineDelta = (__engineCalls || []).length - engineMid;
  check('🕓 24시간 전체 다시 검사 button re-analyses every 24h window despite recent last_seen',
    okFull && statusVal.indexOf('24시간 전체 검사 완료') >= 0 && statusVal.indexOf(expectedFull + '개 구간 분석') >= 0
      && engineDelta === expectedFull,
    statusVal + ' / analyses=' + engineDelta + ' expected=' + expectedFull);
  check('full scan progress shows 🕓 24시간 전체 and C2 n/m 스캔 중 · 전체 n/N',
    statusLog.some((s) => s.indexOf('🕓 24시간 전체') >= 0)
      && statusLog.some((s) => /C2 \d+\/\d+ 스캔 중 · 전체 \d+\/\d+/.test(s)),
    JSON.stringify(statusLog.slice(0, 5)));
  check('yieldFrame (requestAnimationFrame) yielded during the 24h scan so UI/stop stay responsive',
    __rafCalls - rafMid >= expectedFull, 'raf=' + (__rafCalls - rafMid) + ' windows=' + expectedFull);
  check('🕓 button disabled while running, re-enabled after completion, main label restored',
    fullDisabledLog.indexOf(true) >= 0 && fullDisabled === false
      && E.backlogScanBtn.textContent === '⏪ 밀린 후보 검사 (최대 24시간)' && backlogRunning === false,
    'disabledLog=' + JSON.stringify(fullDisabledLog.slice(0, 4)) + ' label=' + E.backlogScanBtn.textContent);

  // 3) stop during full 24h scan: cancel requested mid-run stops after current window
  const origAnalyzeFrames = SohoCometEngine.analyzeFrames;
  let stopCalls = 0;
  SohoCometEngine.analyzeFrames = function () {
    stopCalls++;
    const out = origAnalyzeFrames.apply(this, arguments);
    if (stopCalls >= 2) backlogCancelRequested = true;
    return out;
  };
  statusLog.length = 0;
  E.backlogFullScanBtn.dispatch('click');
  const okStop = await waitFor(() => statusVal.indexOf('중지됨') >= 0 || statusVal.indexOf('오류:') >= 0, 200000);
  SohoCometEngine.analyzeFrames = origAnalyzeFrames;
  check('⏹️ stop during 24h full scan stops after current window and reports 중지됨',
    okStop && statusVal.indexOf('밀린 후보 검사 중지됨') >= 0 && stopCalls === 2 && backlogRunning === false
      && E.backlogScanBtn.textContent === '⏪ 밀린 후보 검사 (최대 24시간)',
    statusVal + ' / stopCalls=' + stopCalls + ' label=' + E.backlogScanBtn.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('PWA UI failed');
})();
"""

EPILOGUE_MINI = r"""
(async () => {
  const results = [];
  globalThis.__results = results;
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const T0 = __now;
  const D24 = __D24;

  function latestUrl() { return __urls.filter((u) => u.indexOf('api/latest?') === 0).slice(-1)[0] || ''; }
  __urls.length = 0;
  await backlogFetchNames('C2', null, false);
  check('mini-app first visit: api/latest?backlog=1 without since (full 24h)',
    latestUrl().indexOf('backlog=1') >= 0 && latestUrl().indexOf('since=') === -1, latestUrl());
  await backlogFetchNames('C2', { lastFrameTimeMs: T0 - 3600 * 1000 }, false);
  check('mini-app recent last_seen: sends since=<last_seen ms>',
    latestUrl().indexOf('backlog=1') >= 0 && latestUrl().indexOf('since=' + (T0 - 3600 * 1000)) >= 0, latestUrl());
  await backlogFetchNames('C2', { lastFrameTimeMs: T0 - 3600 * 1000 }, true);
  check('mini-app 24h full rescan: omits since even with a recent last_seen',
    latestUrl().indexOf('backlog=1') >= 0 && latestUrl().indexOf('since=') === -1, latestUrl());
  await backlogFetchNames('C2', { lastFrameTimeMs: T0 - 25 * 3600 * 1000 }, false);
  check('mini-app last_seen older than 24h: omits since (full 24h)',
    latestUrl().indexOf('backlog=1') >= 0 && latestUrl().indexOf('since=') === -1, latestUrl());

  const w = buildBacklogWindows('C2', D24, null, { nowMs: T0 });
  check('mini-app buildBacklogWindows: 24h cutoff + all 119 windows (same as PWA)',
    w.mode === '24h' && w.windows.length === __EXPECT_D24_WINDOWS && w.cutFrames === __EXPECT_D24_CUT,
    'windows=' + w.windows.length + ' cut=' + w.cutFrames);
  const wForce = buildBacklogWindows('C2', D24, { lastFrameTimeMs: parseFrameTimeMs(D24[D24.length - 6]) }, { nowMs: T0, full: true });
  check('mini-app buildBacklogWindows: full rescan ignores recent last_seen',
    wForce.mode === '24h' && wForce.windows.length === __EXPECT_D24_WINDOWS, 'windows=' + wForce.windows.length);

  check('mini-app BACKLOG_WINDOW_MS = 24h constant',
    typeof BACKLOG_WINDOW_MS === 'number' && BACKLOG_WINDOW_MS === 24 * 60 * 60 * 1000, String(BACKLOG_WINDOW_MS));

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('mini failed');
})();
"""


def run_epilogue(html, mode, storage, now_ms, epilogue, extras, globals_js=""):
    ctx = new_ctx(html, mode, storage, now_ms, extras, globals_js)
    ep = epilogue.rstrip()
    if ep.endswith("})();"):
        ep = ep[:-5] + "})().catch((e) => { globalThis.__results = (globalThis.__results || []).concat(['FAIL runtime exception :: ' + String((e && e.message) ? (e.message + ' :: ' + (e.stack || '')) : e)]); });"
    ctx.eval(ep)
    err = pump(ctx)
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    return ctx, results, err


def parse_ms(name: str) -> int:
    m = re.match(r"^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})?", name)
    y, mo, d, hh, mm = (int(m.group(i)) for i in range(1, 6))
    ss = int(m.group(6)) if m.group(6) else 0
    return int(datetime(y, mo, d, hh, mm, ss, tzinfo=timezone.utc).timestamp() * 1000)


def run_backend_checks():
    results = []
    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    spec = importlib.util.spec_from_file_location("soho_mini_app_v19_harness", APP_PY)
    backend = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backend)
    # v20: keep the backend's SECCHI fallback cache file inside a temp dir (not the repo)
    backend.SECCHI_CACHE_FILE = os.path.join(tempfile.mkdtemp(prefix="soho_v19_harness_"), "secchi_days_cache.json")
    check("mini-app backend defines BACKLOG_WINDOW_MS = 24h",
          getattr(backend, "BACKLOG_WINDOW_MS", None) == 24 * 60 * 60 * 1000,
          str(getattr(backend, "BACKLOG_WINDOW_MS", None)))

    now = datetime.now(timezone.utc).date()
    ymd_today = now.strftime("%Y%m%d")
    ymd_yest = (now - timedelta(days=1)).strftime("%Y%m%d")

    calls = []

    class Resp:
        def __init__(self, text="", status=200):
            self.text = text
            self.status_code = status
        def raise_for_status(self):
            return None
        def json(self):
            return json.loads(self.text or "null")

    secchi_days = [(now - timedelta(days=k)).strftime("%Y%m%d") for k in range(8, -1, -1)]
    newest3 = secchi_days[-3:]

    def fake_get(url, **kw):
        calls.append(url)
        m = re.search(r"/(c2|c3)/(\d{8})/$", url)
        if m:
            cam, d = m.group(1), m.group(2)
            names = [f"{d}_0000_{cam}_1024.jpg", f"{d}_0012_{cam}_1024.jpg", f"{d}_0024_{cam}_1024.jpg"]
            return Resp("\n".join(f'<a href="{n}">{n}</a>' for n in names))
        m = re.search(r"/png/a/(cor2|hi)/(\d{4})/$", url)
        if m:
            yr = m.group(2)
            days = [d for d in secchi_days if d.startswith(yr)]
            return Resp("\n".join(f'<a href="{d}/">{d}/</a>' for d in days))
        m = re.search(r"/png/a/hi/(\d{4})/(\d{8})/1024/$", url)
        if m:
            d = m.group(2)
            names = [f"{d}_000000_tbh1A.png", f"{d}_004000_tbh1A.png", f"{d}_012000_tbh1A.png", f"{d}_020000_tbh1A.png"]
            return Resp("\n".join(f'<a href="{n}">{n}</a>' for n in names))
        return Resp("", status=404)

    orig_get = backend.requests.get
    backend.requests.get = fake_get
    try:
        client = backend.app.test_client()

        # --- C2 backlog: yesterday + today UTC folders even when a since parameter is sent ---
        calls.clear()
        r = client.get("/api/latest?cam=c2&backlog=1&since=123")
        data = r.get_json() or {}
        folder_calls = [u for u in calls if re.search(r"/c2/\d{8}/$", u)]
        called_days = [re.search(r"/c2/(\d{8})/$", u).group(1) for u in folder_calls]
        check("backend C2 backlog fetches BOTH yesterday and today UTC folders (ignores old since)",
              ymd_yest in called_days and ymd_today in called_days and min(called_days) >= ymd_yest,
              str(called_days))
        names = data.get("names") or []
        check("backend C2 backlog response includes names from both UTC days",
              data.get("ok") is True and any(n.startswith(ymd_yest) for n in names)
              and any(n.startswith(ymd_today) for n in names),
              f"ok={data.get('ok')} n={len(names)}")

        # --- C3 backlog: same yesterday + today requirement ---
        calls.clear()
        r = client.get("/api/latest?cam=c3&backlog=1")
        data = r.get_json() or {}
        c3_days = [re.search(r"/c3/(\d{8})/$", u).group(1) for u in calls if re.search(r"/c3/\d{8}/$", u)]
        check("backend C3 backlog fetches BOTH yesterday and today UTC folders",
              ymd_yest in c3_days and ymd_today in c3_days, str(c3_days))

        # --- SECCHI HI1A backlog: newest 3 day folders only (24h + upload lag) ---
        calls.clear()
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        day_calls = sorted({m.group(1) for m in (re.search(r"/hi/\d{4}/(\d{8})/1024/$", u) for u in calls) if m})
        check("backend SECCHI HI1A backlog reads only the newest 3 available day folders",
              day_calls == newest3, f"{day_calls} vs {newest3}")
        names = data.get("names") or []
        check("backend HI1A backlog response carries names from newest 3 days and none older",
              data.get("ok") is True and len(names) == 12
              and any(n.startswith(newest3[-1]) for n in names)
              and not any(n[:8] < newest3[0] for n in names),
              f"ok={data.get('ok')} n={len(names)} first={names[0] if names else None}")

        # --- direct helper check ---
        calls.clear()
        sec = backend._secchi_latest_names("HI1A", full=True, since_ms=None)
        check("backend _secchi_latest_names(full=True) returns frames from newest 3 day folders",
              len(sec) == 12 and any(n.startswith(newest3[0]) for n in sec) and all(n[:8] >= newest3[0] for n in sec),
              f"n={len(sec)}")
    finally:
        backend.requests.get = orig_get
    return results


def main() -> int:
    pwa_html = PWA_PAGE.read_text(encoding="utf-8")
    mini_html = MINI_PAGE.read_text(encoding="utf-8")
    app_src = APP_PY.read_text(encoding="utf-8")

    all_results = []
    errors = []

    def static_check(name, cond, extra=""):
        all_results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    for label, html in (("PWA", pwa_html), ("mini-app", mini_html)):
        static_check(f"{label}: BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000 constant",
                     "const BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000;" in html)
        static_check(f"{label}: DISCOVERY_HISTORY_TTL_MS = 24h constant",
                     "const DISCOVERY_HISTORY_TTL_MS = 24 * 60 * 60 * 1000;" in html)
        static_check(f"{label}: 10-frame fallback removed (BACKLOG_FALLBACK_FRAMES / 최신 10프레임 absent)",
                     "BACKLOG_FALLBACK_FRAMES" not in html and "최신 10프레임" not in html)
        static_check(f"{label}: ⏪ 밀린 후보 검사 (최대 24시간) + 🕓 24시간 전체 다시 검사 buttons exist",
                     'id="backlogScanBtn"' in html and 'id="backlogFullScanBtn"' in html
                     and "⏪ 밀린 후보 검사 (최대 24시간)" in html and "🕓 24시간 전체 다시 검사" in html)
        static_check(f"{label}: history panel title/empty text updated to 최근 24시간",
                     "📜 최근 24시간 발견 기록 (70점+)" in html and "아직 최근 24시간 내 70점 이상 발견 기록이 없어요" in html
                     and "12시간" not in html)
        static_check(f"{label}: yieldFrame helper defined for smooth progress/stop",
                     "function yieldFrame()" in html and "requestAnimationFrame" in html)

    static_check("backend app.py defines BACKLOG_WINDOW_MS = 24h",
                 "BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000" in app_src)
    static_check("backend app.py C2/C3 backlog branch loops over (yest, today) UTC days",
                 "for day in (yest, today):" in app_src and "- timedelta(days=13)" not in app_src)

    # ---------- PWA unit checks ----------
    pwa_globals = (
        f"globalThis.__D24 = {json.dumps(D24)};\n"
        f"globalThis.__HI1A_DELAYED = {json.dumps(HI1A_DELAYED)};\n"
        f"globalThis.__CCOR1_30H = {json.dumps(CCOR1_30H)};\n"
        f"globalThis.__EXPECT_D24_WINDOWS = {EXPECT_D24_WINDOWS};\n"
        f"globalThis.__EXPECT_D24_CUT = {EXPECT_D24_CUT};\n"
        f"globalThis.__D24_LATEST = {D24_LATEST};\n"
        f"globalThis.__EXPECT_HI_CUT = {EXPECT_HI_CUT};\n"
        f"globalThis.__EXPECT_HI_WINDOWS = {EXPECT_HI_WINDOWS};\n"
        f"globalThis.__EXPECT_CCOR1_CUT = {EXPECT_CCOR1_CUT};\n"
        f"globalThis.__EXPECT_CCOR1_WINDOWS = {EXPECT_CCOR1_WINDOWS};\n"
    )
    pwa_extra = PWA_FETCH_EXTRA.replace("__DAY_MAP__", json.dumps(DAY_MAP)).replace(
        "__SECCHI_DAY_MAP__", json.dumps(SECCHI_DAY_MAP)
    )
    try:
        _, res_unit, err_unit = run_epilogue(
            pwa_html, "site", {}, T0, EPILOGUE_PWA_UNIT, [pwa_extra], pwa_globals
        )
        all_results.extend(res_unit)
        if err_unit:
            errors.append("pwa unit: " + err_unit)
    except Exception as e:  # noqa: BLE001
        errors.append("pwa unit exception: " + repr(e))

    # ---------- PWA UI full-scan button + stop checks ----------
    seen_seed = {}
    for cam, names in DH.FRAME_SETS.items():
        latest = names[-1]
        seen_seed[cam] = {
            "lastFrameTimeMs": parse_ms(latest),
            "lastFile": latest,
            "lastCheckedAt": T0 - 60000,
        }
    ui_storage = {"soho_comet_last_seen_v1": json.dumps(seen_seed)}
    try:
        ctx_ui = new_ctx(
            pwa_html, "site", ui_storage, T0, [], pwa_globals
        )
        # make all six cameras serve FRAME_SETS (the same lists the last_seen seed was built from)
        ctx_ui.eval("__useBacklogFrames = true; __autoRev = 0;")
        ctx_ui.eval("for (let i = 0; i < 40; i++) __analyzeQueue.push({ score: 40 });")
        ep_ui = EPILOGUE_PWA_UI.rstrip()
        ep_ui = ep_ui[:-5] + "})().catch((e) => { globalThis.__results = (globalThis.__results || []).concat(['FAIL runtime exception :: ' + String((e && e.message) ? (e.message + ' :: ' + (e.stack || '')) : e)]); });"
        ctx_ui.eval(ep_ui)
        err_ui = pump(ctx_ui)
        res_ui = json.loads(ctx_ui.eval("JSON.stringify(globalThis.__results || [])"))
        all_results.extend(res_ui)
        if err_ui:
            errors.append("pwa ui: " + err_ui)
    except Exception as e:  # noqa: BLE001
        errors.append("pwa ui exception: " + repr(e))

    # ---------- mini-app page checks ----------
    mini_globals = (
        f"globalThis.__D24 = {json.dumps(D24)};\n"
        f"globalThis.__EXPECT_D24_WINDOWS = {EXPECT_D24_WINDOWS};\n"
        f"globalThis.__EXPECT_D24_CUT = {EXPECT_D24_CUT};\n"
    )
    try:
        _, res_mini, err_mini = run_epilogue(
            mini_html, "mini", {}, T0, EPILOGUE_MINI, [MINI_FETCH_EXTRA], mini_globals
        )
        all_results.extend(res_mini)
        if err_mini:
            errors.append("mini: " + err_mini)
    except Exception as e:  # noqa: BLE001
        errors.append("mini exception: " + repr(e))

    # ---------- mini-app backend (app.py) ----------
    try:
        all_results.extend(run_backend_checks())
    except Exception as e:  # noqa: BLE001
        errors.append("backend exception: " + repr(e))

    for r in all_results:
        print(r)
    failed = [r for r in all_results if not r.startswith("PASS")]
    print(f"{len(all_results) - len(failed)}/{len(all_results)} checks passed")
    for e in errors:
        print("runtime error:", e, file=sys.stderr)
    return 1 if failed or not all_results or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
