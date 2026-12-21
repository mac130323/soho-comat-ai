#!/usr/bin/env python3
"""v19 deterministic harness: 📜 24-hour discovery history + ⏪ backlog scan (up to 24h).

Runs the page's inline script in QuickJS against a DOM / Canvas / fetch / Web Audio mock.
Covers both the GitHub Pages PWA (engine.js path) and the Pickle mini-app page (api/* path).

Discovery history (soho_comet_history_12h_v1):
  - panel starts with the exact empty message
  - manual 70+ candidate is saved; score <70 and background-star candidates are not
  - exact timeline format: `05:00 x=22.3, y=55.6 → 05:12 x=72.7, y=33.3 → 05:24 x=125.5, y=54.7`
  - badges (camera, score, predicted group, KST HH:MM:SS) render
  - non-SOHO filenames fall back to 1번·2번·3번
  - automatic C2 analysis saves its 70+ candidate and updates last_seen
  - duplicate same camera + same 3 frames (filenames or times) + avg coord distance <=8px
    is merged, keeping the higher score
  - 복사 copies the exact timeline and shows 복사됨; 기록 비우기 clears storage + panel
  - all six cameras (C2/C3/CCOR1/CCOR2/COR2A/HI1A) save with their display badges
  - retained at 23:59:59.999 and 24:00:00.000, expired at 24:00:00.001
  - browser reload simulation: a fresh context with the saved localStorage JSON still
    renders the records within 24h, and prunes them after 24h+1ms on load

Backlog scan (soho_comet_last_seen_v1):
  - sliding windows overlap the previous 2 frames after last_seen
  - non-uniform time-jump windows are skipped
  - first visit without last_seen scans all normal consecutive triples in the last 24h
    (no 10-frame cap), windows older than 24h are cut, and last_seen older than 24h
    falls back to the full 24h scan
  - 6-camera scan shows progress (`C2 2/3 스캔 중 · 전체 2/11`), runs button becomes ⏹️ 중지
  - 0-backlog camera skips as `최신 상태(밀린 구간 없음)`
  - 70+ discoveries save immediately to the 24h history and trigger the discovery chime
  - every completed camera's last_seen advances to its latest frame time + lastCheckedAt
  - a second run finds 0 backlog on all six cameras (latest state, no re-analysis)
  - clicking while running requests cancellation

Usage: python3 tests/discovery_history_12h_harness.py [path/to/index.html]
"""
import json
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "index.html"

T0 = 1797831015000  # 2026-12-21 05:30:15 UTC = 14:30:15 KST

FRAME_SETS = {
    "C2": [f"20261221_{t}_c2_1024.jpg" for t in
           ["0424", "0436", "0448", "0500", "0512", "0524", "0600", "0612", "0624"]],
    "C3": [f"20261221_{t}_c3_1024.jpg" for t in ["0448", "0500", "0512", "0524"]],
    "CCOR1": [f"20261221_{t}_ccor1_1024by960.jpg" for t in ["0430", "0445", "0500", "0515"]],
    "CCOR2": [f"20261221_{t}_ccor2_1024by960.jpg" for t in ["0430", "0445", "0500", "0515"]],
    "COR2A": [f"20261221_{t}_dbc2A.png" for t in ["043000", "044500", "050000", "051500"]],
    "HI1A": [f"20261221_{t}_tbh1A.png" for t in ["024000", "032000", "040000", "044000"]],
}
AUTO_FILES_SETS = {
    "C2": [
        ["20261221_1000_c2_1024.jpg", "20261221_1012_c2_1024.jpg", "20261221_1024_c2_1024.jpg"],
        ["20261221_1012_c2_1024.jpg", "20261221_1024_c2_1024.jpg", "20261221_1036_c2_1024.jpg"],
    ],
    "C3": [
        ["20261221_1006_c3_1024.jpg", "20261221_1018_c3_1024.jpg", "20261221_1030_c3_1024.jpg"],
        ["20261221_1018_c3_1024.jpg", "20261221_1030_c3_1024.jpg", "20261221_1042_c3_1024.jpg"],
    ],
    "CCOR1": [
        ["20261221_1000_ccor1_1024by960.jpg", "20261221_1015_ccor1_1024by960.jpg", "20261221_1030_ccor1_1024by960.jpg"],
        ["20261221_1015_ccor1_1024by960.jpg", "20261221_1030_ccor1_1024by960.jpg", "20261221_1045_ccor1_1024by960.jpg"],
    ],
    "CCOR2": [
        ["20261221_1000_ccor2_1024by960.jpg", "20261221_1015_ccor2_1024by960.jpg", "20261221_1030_ccor2_1024by960.jpg"],
        ["20261221_1015_ccor2_1024by960.jpg", "20261221_1030_ccor2_1024by960.jpg", "20261221_1045_ccor2_1024by960.jpg"],
    ],
    "COR2A": [
        ["20261221_100000_dbc2A.png", "20261221_101500_dbc2A.png", "20261221_103000_dbc2A.png"],
        ["20261221_101500_dbc2A.png", "20261221_103000_dbc2A.png", "20261221_104500_dbc2A.png"],
    ],
    "HI1A": [
        ["20261221_100000_tbh1A.png", "20261221_104000_tbh1A.png", "20261221_112000_tbh1A.png"],
        ["20261221_104000_tbh1A.png", "20261221_112000_tbh1A.png", "20261221_120000_tbh1A.png"],
    ],
}

PRELUDE = r"""
const log = [];
function makeClassList() {
  const set = new Set();
  return {
    add: (...c) => c.forEach((x) => set.add(x)),
    remove: (...c) => c.forEach((x) => set.delete(x)),
    contains: (c) => set.has(c),
    toggle: (c, v) => {
      if (v === undefined) { set.has(c) ? set.delete(c) : set.add(c); }
      else if (v) set.add(c); else set.delete(c);
      return set.has(c);
    },
    _set: set,
  };
}
function makeEl(tag, id) {
  const el = {
    tagName: String(tag || 'div').toUpperCase(),
    id: id || '', className: '', title: '', textContent: '', hidden: false,
    checked: false, disabled: false, value: '', style: {}, dataset: {},
    children: [], handlers: {}, _innerHTML: '', width: 512, height: 512,
    classList: makeClassList(),
    addEventListener(type, fn) { (this.handlers[type] = this.handlers[type] || []).push(fn); },
    dispatch(type, ev) {
      const e = ev || { target: this, currentTarget: this, closest: () => this };
      (this.handlers[type] || []).forEach((fn) => fn(e));
    },
    appendChild(c) { this.children.push(c); return c; },
    closest() { return this; },
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; },
    querySelectorAll(sel) {
      const res = [];
      if (sel === '.seg-btn') {
        this.children.forEach((c) => { if (String(c.className || '').includes('seg-btn')) res.push(c); });
      } else if (sel === 'img') {
        this.children.forEach((c) => { if (c.tagName === 'IMG') res.push(c); });
      }
      return res;
    },
    getAttribute(name) {
      const key = String(name || '').replace(/^data-/, '').replace(/-([a-z])/g, (m, c) => c.toUpperCase());
      return this.dataset && this.dataset[key] !== undefined ? String(this.dataset[key]) : null;
    },
  };
  Object.defineProperty(el, 'innerHTML', {
    get() {
      const render = (c) => `<${String(c.tagName).toLowerCase()} class="${c.className || ''}">${c._innerHTML || ''}${(c.children || []).map(render).join('')}</${String(c.tagName).toLowerCase()}>`;
      return this._innerHTML + this.children.map(render).join('');
    },
    set(v) { this._innerHTML = String(v); this.children = []; },
  });
  if (String(tag).toLowerCase() === 'canvas') {
    let lastSrc = '';
    const ctx = {
      clearRect() {}, drawImage(img) { lastSrc = (img && img._src) || ''; },
      save() {}, restore() {}, setLineDash() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
      arc() {}, fillText() {},
      getImageData(x, y, w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; },
    };
    el.getContext = () => ctx;
    el.toDataURL = () => 'data:image/jpeg;base64,' + encodeURIComponent(lastSrc || 'MOCK');
    el.width = 512;
    el.height = 512;
  }
  return el;
}

const els = {};
globalThis.__els = els;
globalThis.__log = log;
globalThis.document = {
  visibilityState: 'visible',
  _handlers: {},
  body: makeEl('body'),
  getElementById(id) {
    if (!els[id]) {
      const tag = /canvas/i.test(String(id)) ? 'canvas' : 'div';
      els[id] = makeEl(tag, id);
    }
    return els[id];
  },
  createElement(tag) { return makeEl(tag); },
  querySelectorAll(sel) { return []; },
  addEventListener(type, fn) { (this._handlers[type] = this._handlers[type] || []).push(fn); },
  _fire(type) { (this._handlers[type] || []).forEach((fn) => fn()); },
  execCommand() { return false; },
};
globalThis.window = globalThis;
globalThis.initialData = {
  learned_count: 4409,
  model_info: { years_covered: '2000~2026', distinct_comets: 100 },
  reports: [],
};

let __timerId = 0;
globalThis.setTimeout = () => ++__timerId;
globalThis.requestAnimationFrame = (cb) => { Promise.resolve().then(() => cb(0)); return ++__timerId; };
globalThis.clearTimeout = () => {};
globalThis.setInterval = () => ++__timerId;
globalThis.clearInterval = () => {};
globalThis.AbortController = class { constructor() { this.signal = {}; } abort() {} };
globalThis.URL = { createObjectURL: () => 'blob:mock', revokeObjectURL: () => {} };
globalThis.Image = class {
  constructor() { this.width = 1024; this.height = 1024; this.onload = null; this.onerror = null; }
  set src(v) {
    this._src = v;
    Promise.resolve().then(() => { if (this.onload) this.onload(); });
  }
  get src() { return this._src; }
};

// ---- localStorage mock ----
globalThis.__storage = {};
globalThis.localStorage = {
  getItem(k) { return Object.prototype.hasOwnProperty.call(__storage, k) ? __storage[k] : null; },
  setItem(k, v) { __storage[k] = String(v); },
  removeItem(k) { delete __storage[k]; },
  clear() { __storage = {}; },
};

// ---- controlled clock + clipboard ----
globalThis.__now = Date.now();
Date.now = function () { return __now; };
globalThis.__clipboard = { text: null, calls: 0 };
globalThis.navigator = {
  clipboard: {
    writeText(text) { __clipboard.text = String(text); __clipboard.calls++; return Promise.resolve(); },
  },
};

// ---- Web Audio mock ----
globalThis.__audio = { contexts: 0, resumes: 0, oscs: [], starts: 0, stops: 0, lastCtx: null };
class MockAudioContext {
  constructor() {
    this.state = 'suspended';
    this.currentTime = 1.0;
    this.destination = {};
    __audio.contexts++;
    __audio.lastCtx = this;
  }
  resume() { __audio.resumes++; this.state = 'running'; return Promise.resolve(); }
  createGain() {
    const param = {
      value: 0,
      setValueAtTime() {},
      exponentialRampToValueAtTime() {},
    };
    return { gain: param, connect() {} };
  }
  createOscillator() {
    const freqEvents = [];
    const osc = {
      type: 'sine',
      frequency: { setValueAtTime(v) { freqEvents.push(v); } },
      connect() {},
      start(t) { __audio.starts++; __audio.oscs.push({ type: osc.type, freq: freqEvents[0], start: t }); },
      stop() { __audio.stops++; },
    };
    return osc;
  }
}
globalThis.AudioContext = MockAudioContext;

// ---- frame/fixture data ----
globalThis.FRAME_SETS = __FRAME_SETS__;
globalThis.AUTO_FILES_SETS = __AUTO_FILES_SETS__;
globalThis.__useBacklogFrames = false;
globalThis.__autoRev = 0;
globalThis.__analyzeQueue = [];
globalThis.__engineCalls = [];
globalThis.__analyzeCalls = [];

function currentNamesFor(cam) {
  if (__useBacklogFrames) return (FRAME_SETS[cam] || []).slice();
  const sets = AUTO_FILES_SETS[cam] || [];
  return (sets[Math.min(__autoRev | 0, sets.length - 1)] || []).slice();
}

function makeResult(cam, spec) {
  const defaultScores = { C2: 91.1, C3: 88.8, CCOR1: 80.0, CCOR2: 79.0, COR2A: 78.0, HI1A: 77.0 };
  const defaultGroups = { C2: 'Kreutz-C2', C3: 'Meyer-C3', CCOR1: 'Kreutz', CCOR2: 'Kreutz', COR2A: 'Kreutz', HI1A: 'Kreutz' };
  let score = defaultScores[cam] !== undefined ? defaultScores[cam] : 75.0;
  let group = defaultGroups[cam] || 'Kreutz';
  let pts = [[20, 20], [40, 40], [60, 60]];
  if (typeof spec === 'number') score = spec;
  else if (spec && typeof spec === 'object') {
    if (spec.score !== undefined) score = spec.score;
    if (spec.group) group = spec.group;
    if (Array.isArray(spec.pts_orig) && spec.pts_orig.length === 3) pts = spec.pts_orig;
  }
  const cand = {
    score: score, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
    pts_512: [[10, 10], [20, 20], [30, 30]],
    pts_orig: pts,
    pts_1024: [[40, 40], [80, 80], [120, 120]],
    known_match: null, predicted_group: group, group_similarity: 0.9,
    morphology: { comet_likeness: 0.8 },
  };
  return {
    ok: true, camera: cam,
    candidates: score >= 70 ? [cand] : [],
    bg_stars: [{ pts_512: [[1, 1], [2, 2], [3, 3]], score: 88 }, { pts_512: [[4, 4], [5, 5], [6, 6]], score: 84 }],
    weak_candidates: score < 70 ? [] : [{ score: 55.5, speed_px_hr: 40, cos_sun: 0.8, predicted_group: 'weak-' + cam, pts_1024: [[1, 2], [3, 4], [5, 6]] }],
    weak_count: score < 70 ? 0 : 1, rejected_speed_count: 3, candidate_cutoff: 70,
    reports_checked: 80, learned_count: 4409, model_info: { years_covered: '2000~2026' },
    known_reports_for_camera: 0,
  };
}
function nextSpec() { return __analyzeQueue.length ? __analyzeQueue.shift() : null; }

function textRes(text) { return { ok: true, status: 200, text: async () => text, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) }; }
function jsonRes(obj) { return { ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj), blob: async () => ({ size: 0, type: '' }) }; }
function blobRes() { return { ok: true, status: 200, blob: async () => ({ size: 5000, type: 'image/jpeg' }), text: async () => '', json: async () => ({}) }; }

if (window.__PAGE_MODE === 'mini') {
  globalThis.fetch = function (url, opts) {
    url = String(url);
    if (url.indexOf('api/latest?') === 0) {
      const m = /[?&]cam=([a-z0-9]+)/i.exec(url);
      const cam = m ? m[1].toUpperCase() : 'C2';
      const names = currentNamesFor(cam);
      const files = names.map((n) => ({
        name: n, image: 'api/latest_image?cam=' + cam.toLowerCase() + '&name=' + n,
        orig_w: (cam === 'CCOR1' || cam === 'CCOR2') ? 1204 : 1024,
        orig_h: (cam === 'CCOR1' || cam === 'CCOR2') ? 1205 : 1024,
      }));
      return Promise.resolve(jsonRes({
        ok: true, camera: cam, cadence_status: 'ok', waiting: false,
        latest_key: names.join('|'), names: names, files: files,
      }));
    }
    if (url.indexOf('api/analyze') === 0) {
      const body = JSON.parse((opts && opts.body) || '{}');
      __analyzeCalls.push({
        cam: body.camera, orig_size: body.orig_size, images: (body.images || []).length,
        gap_min: body.gap_min, gap12_min: body.gap12_min, gap23_min: body.gap23_min,
      });
      return Promise.resolve(jsonRes(makeResult(body.camera, nextSpec())));
    }
    if (url.indexOf('api/reports') === 0) return Promise.resolve(jsonRes({ reports: [] }));
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}), text: async () => '', blob: async () => ({ size: 0, type: '' }) });
  };
} else {
  globalThis.SohoCometEngine = {
    modelInfo: () => ({ years_covered: '2000~2026', distinct_comets: 100, cameras_supported: ['C2', 'C3', 'CCOR1', 'CCOR2', 'COR2A', 'HI1A'] }),
    analyzeFrames(frames, cam, origSize, model, gapMin, gaps) {
      __engineCalls.push({ cam: cam, origSize: origSize, gapMin: gapMin, gaps: gaps });
      return makeResult(cam, nextSpec());
    },
    parseReportsMarkdown: () => [],
    parseReportsHtml: () => [],
  };
  globalThis.fetch = function (url) {
    url = String(url);
    if (url.indexOf('comet_model.json') >= 0) return Promise.resolve(jsonRes({ learned_count: 4409 }));
    if (url.indexOf('sungrazer.nrl.navy.mil/reports') >= 0) return Promise.resolve(textRes(''));
    if (url.indexOf('soho.nascom.nasa.gov') >= 0) {
      const camLower = url.indexOf('/c2/') >= 0 ? 'c2' : (url.indexOf('/c3/') >= 0 ? 'c3' : null);
      if (camLower && url.slice(-1) === '/') {
        return Promise.resolve(textRes(currentNamesFor(camLower.toUpperCase()).join(' ')));
      }
      if (/\.(jpg|jpeg|png)(\?|$)/i.test(url)) return Promise.resolve(blobRes());
    }
    if (url.indexOf('services.swpc.noaa.gov') >= 0) {
      const cam = url.indexOf('ccor2') >= 0 ? 'CCOR2' : 'CCOR1';
      if (url.indexOf('jpegs.json') >= 0) {
        const arr = currentNamesFor(cam).map((n) => ({ url: 'https://services.swpc.noaa.gov/products/' + cam.toLowerCase() + '/jpegs/' + n }));
        return Promise.resolve(jsonRes(arr));
      }
      if (/\.jpg/i.test(url)) return Promise.resolve(blobRes());
    }
    if (url.indexOf('secchi.nrl.navy.mil') >= 0) {
      const cam = url.indexOf('/cor2/') >= 0 ? 'COR2A' : 'HI1A';
      if (/\.png/i.test(url)) return Promise.resolve(blobRes());
      if (/\/\d{8}\/1024\/$/.test(url)) {
        return Promise.resolve(textRes(currentNamesFor(cam).join('\n')));
      }
      if (url.slice(-1) === '/') return Promise.resolve(textRes('<a href="20261221/">20261221/</a> (SECCHI year listing)'));
    }
    return Promise.resolve({ ok: false, status: 404, text: async () => '', json: async () => ({}), blob: async () => ({ size: 0, type: '' }) });
  };
}
""".replace("__FRAME_SETS__", json.dumps(FRAME_SETS)).replace("__AUTO_FILES_SETS__", json.dumps(AUTO_FILES_SETS))


def new_context(html: str, mode: str, storage_json: dict, now_ms: int):
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found in index.html")
    src = scripts[-1]
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{mode}';")
    ctx.eval(PRELUDE)
    ctx.eval("globalThis.__storage = " + json.dumps(storage_json) + ";")
    ctx.eval(f"globalThis.__now = {now_ms};")
    ctx.eval(src)
    return ctx, src


def pump(ctx, limit=400000):
    for _ in range(limit):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:
            return str(e)
    return None


EPILOGUE_HISTORY = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const KEY = 'soho_comet_history_12h_v1';
  const T0 = __now;
  async function pump(n) { for (let i = 0; i < (n || 30); i++) await Promise.resolve(); }
  function readHist() { try { return JSON.parse(localStorage.getItem(KEY) || '[]'); } catch (e) { return []; } }
  function fakeView(cam, names) {
    return {
      kind: 'manual', cam: cam, names: names.slice(), loadedImgs: [null, null, null],
      grayFrames: [null, null, null], ctx: null, viewerEl: makeEl('div'), resultEl: makeEl('div'),
      statusEl: makeEl('div'), metaEl: makeEl('div'), candList: makeEl('div'), weakExpanded: false,
      curFrame: 0, playing: true, origSize: 1024, origW: 1024, origH: 1024, lastResult: null,
    };
  }
  function resultWith(score, ptsOrig, opts) {
    const o = opts || {};
    const cand = {
      score: score, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
      pts_512: [[10, 10], [20, 20], [30, 30]], pts_orig: ptsOrig,
      pts_1024: [[10, 10], [20, 20], [30, 30]], known_match: null,
      predicted_group: o.group || 'Kreutz', group_similarity: 0.9,
      morphology: { comet_likeness: 0.8 }, is_star: !!o.is_star, is_star_drift: !!o.is_star,
    };
    return {
      ok: true, camera: o.camera || 'C2', candidates: o.inCandidates === false ? [] : [cand],
      bg_stars: [{ pts_512: [[1, 1], [2, 2], [3, 3]], score: 95 }],
      weak_candidates: [], weak_count: 0, rejected_speed_count: 0, candidate_cutoff: 70,
      reports_checked: 80, learned_count: 4409, model_info: { years_covered: '2000~2026' },
      known_reports_for_camera: 0,
    };
  }

  // 1. initial state
  check('history panel starts with exact empty message',
    E.discoveryHistoryList.innerHTML.indexOf('아직 최근 24시간 내 70점 이상 발견 기록이 없어요') >= 0,
    E.discoveryHistoryList.innerHTML);
  check('history storage starts empty', readHist().length === 0);

  // 2. manual 70+ candidate, exact user example format
  const namesEx = ['20261221_0500_c2_1024.jpg', '20261221_0512_c2_1024.jpg', '20261221_0524_c2_1024.jpg'];
  const ptsEx = [[22.3, 55.6], [72.7, 33.3], [125.5, 54.7]];
  applyResultToView(fakeView('C2', namesEx), resultWith(78.1, ptsEx, { group: 'Kreutz', camera: 'C2' }));
  let hist = readHist();
  check('manual 70+ candidate is saved', hist.length === 1 && hist[0].score === 78.1 && hist[0].camera === 'C2', JSON.stringify(hist));
  const expectedTimeline = '05:00 x=22.3, y=55.6 → 05:12 x=72.7, y=33.3 → 05:24 x=125.5, y=54.7';
  check('timeline format exactly matches user example',
    hist[0] && formatDiscoveryTimeline(hist[0]) === expectedTimeline,
    hist[0] ? formatDiscoveryTimeline(hist[0]) : '');
  const html1 = E.discoveryHistoryList.innerHTML;
  check('panel renders camera / score / group / KST time badges',
    html1.indexOf(expectedTimeline) >= 0 && html1.indexOf('>C2<') >= 0 && html1.indexOf('78.1점') >= 0
      && html1.indexOf('Kreutz') >= 0 && html1.indexOf('14:30:15') >= 0,
    html1.slice(0, 320));

  // 3. <70 and background stars are excluded
  applyResultToView(fakeView('C2', ['20261221_0600_c2_1024.jpg', '20261221_0612_c2_1024.jpg', '20261221_0624_c2_1024.jpg']),
    resultWith(69.9, [[1, 2], [3, 4], [5, 6]], { inCandidates: false, camera: 'C2' }));
  applyResultToView(fakeView('CCOR1', ['20261221_0600_ccor1_1024by960.jpg', '20261221_0615_ccor1_1024by960.jpg', '20261221_0630_ccor1_1024by960.jpg']),
    resultWith(95, [[1, 2], [3, 4], [5, 6]], { is_star: true, camera: 'CCOR1' }));
  check('score <70 and background-star candidates are not saved', readHist().length === 1, 'len=' + readHist().length);

  // 4. non-SOHO filenames fallback
  applyResultToView(fakeView('C3', ['IMG_001.jpg', 'IMG_002.jpg', 'IMG_003.jpg']),
    resultWith(72, [[10, 20], [30, 40], [50, 60]], { camera: 'C3', group: 'Meyer' }));
  const fb = readHist().filter((r) => r.camera === 'C3')[0];
  check('non-SOHO filenames fall back to 1번·2번·3번',
    fb && formatDiscoveryTimeline(fb) === '1번 x=10.0, y=20.0 → 2번 x=30.0, y=40.0 → 3번 x=50.0, y=60.0',
    fb ? formatDiscoveryTimeline(fb) : '');

  clearDiscoveryHistory();
  await pump(3);
  check('clear button clears storage and restores empty message',
    readHist().length === 0 && E.discoveryHistoryList.innerHTML.indexOf('아직 최근 24시간') >= 0);

  // 5. auto C2 integration: saves 70+ and updates last_seen
  __useBacklogFrames = false; __autoRev = 0; __analyzeQueue.length = 0;
  E.autoC2.checked = true; E.autoC2.dispatch('change');
  let line = '';
  for (let i = 0; i < 1500; i++) {
    line = E.autoLineC2.textContent;
    if (line.indexOf('분석 완료') >= 0) break;
    await Promise.resolve();
  }
  hist = readHist();
  check('auto C2 70+ candidate saves through applyResultToView',
    hist.length === 1 && hist[0].camera === 'C2' && hist[0].score === 91.1, line + ' / ' + JSON.stringify(hist));
  check('auto C2 updates last_seen newest frame and lastCheckedAt', (() => {
    const m = backlogReadLastSeen();
    return m.C2 && m.C2.lastFile === '20261221_1024_c2_1024.jpg'
      && m.C2.lastFrameTimeMs === Date.UTC(2026, 11, 21, 10, 24) && m.C2.lastCheckedAt === __now;
  })(), JSON.stringify(backlogReadLastSeen().C2));
  E.autoC2.checked = false; E.autoC2.dispatch('change');

  // 6. auto run without a 70+ candidate does not add history
  __autoRev = 1; __analyzeQueue.length = 0; __analyzeQueue.push({ score: 65 });
  E.autoC2.checked = true; E.autoC2.dispatch('change');
  for (let i = 0; i < 1500; i++) {
    line = E.autoLineC2.textContent;
    if (line.indexOf('확실 후보 0개') >= 0) break;
    await Promise.resolve();
  }
  E.autoC2.checked = false; E.autoC2.dispatch('change');
  check('auto run with no 70+ candidate adds no history', readHist().length === 1 && line.indexOf('확실 후보 0개') >= 0, line);

  // 7. duplicate prevention: same camera + frames (names or times) + avg distance <=8px
  applyResultToView(fakeView('C2', namesEx), resultWith(78.1, ptsEx, { group: 'Kreutz', camera: 'C2' }));
  check('different frames from same camera add a separate record', readHist().length === 2, 'len=' + readHist().length);
  const shift1 = ptsEx.map((p) => [p[0] + 1, p[1] + 1]);
  applyResultToView(fakeView('C2', namesEx), resultWith(85.0, shift1, { group: 'Kreutz', camera: 'C2' }));
  hist = readHist();
  let recEx = hist.filter((r) => r.names[0] === namesEx[0])[0];
  check('same frames + close coords (avg 1.41px) merges, not duplicates', hist.length === 2 && recEx && recEx.score === 85.0,
    'len=' + hist.length + ' score=' + (recEx ? recEx.score : ''));
  const shift5 = ptsEx.map((p) => [p[0] + 5, p[1] + 5]); // avg distance 7.07px <= 8px
  applyResultToView(fakeView('C2', namesEx), resultWith(72.0, shift5, { group: 'Kreutz', camera: 'C2' }));
  recEx = readHist().filter((r) => r.names[0] === namesEx[0])[0];
  check('duplicate with lower score keeps the higher score (85.0)', readHist().length === 2 && recEx.score === 85.0, JSON.stringify(recEx));
  const altNames = ['20261221_0500_c2_v2.jpg', '20261221_0512_c2_v2.jpg', '20261221_0524_c2_v2.jpg'];
  applyResultToView(fakeView('C2', altNames), resultWith(80.0, ptsEx, { group: 'Kreutz', camera: 'C2' }));
  check('same 3 frame times with different filenames also dedupes', readHist().length === 2, 'len=' + readHist().length);

  // 8. copy button + feedback
  recEx = readHist().filter((r) => r.names[0] === namesEx[0])[0];
  const fakeBtn = {
    textContent: '복사', classList: makeClassList(),
    dataset: { historyAction: 'copy', historyId: recEx.id },
    closest() { return this; },
    getAttribute(name) {
      const key = String(name || '').replace(/^data-/, '').replace(/-([a-z])/g, (m, c) => c.toUpperCase());
      return this.dataset[key] !== undefined ? String(this.dataset[key]) : null;
    },
  };
  const copyExpected = formatDiscoveryTimeline(recEx);
  E.discoveryHistoryList.dispatch('click', { target: fakeBtn });
  await pump(10);
  check('copy button writes exact timeline string to clipboard', __clipboard.text === copyExpected && copyExpected.indexOf('05:00 x=') === 0, __clipboard.text || '');
  check('copy button shows 복사됨 feedback', fakeBtn.textContent === '복사됨', fakeBtn.textContent);

  // capture saved JSON for reload simulation (2 records)
  globalThis.__reloadSeed = localStorage.getItem(KEY);

  // 9. clear button clears
  E.discoveryHistoryClearBtn.dispatch('click');
  check('기록 비우기 button clears history', readHist().length === 0 && E.discoveryHistoryList.innerHTML.indexOf('아직 최근 24시간') >= 0);

  // 10. all six cameras save with display labels
  const six = [
    ['C2', ['20261221_0700_c2_1024.jpg', '20261221_0712_c2_1024.jpg', '20261221_0724_c2_1024.jpg']],
    ['C3', ['20261221_0700_c3_1024.jpg', '20261221_0712_c3_1024.jpg', '20261221_0724_c3_1024.jpg']],
    ['CCOR1', ['20261221_0700_ccor1_1024by960.jpg', '20261221_0715_ccor1_1024by960.jpg', '20261221_0730_ccor1_1024by960.jpg']],
    ['CCOR2', ['20261221_0700_ccor2_1024by960.jpg', '20261221_0715_ccor2_1024by960.jpg', '20261221_0730_ccor2_1024by960.jpg']],
    ['COR2A', ['20261221_070000_dbc2A.png', '20261221_071500_dbc2A.png', '20261221_073000_dbc2A.png']],
    ['HI1A', ['20261221_070000_tbh1A.png', '20261221_074000_tbh1A.png', '20261221_082000_tbh1A.png']],
  ];
  six.forEach(([cam, names], i) => {
    applyResultToView(fakeView(cam, names), resultWith(71 + i, [[10 + i, 20], [30, 40], [50, 60]], { camera: cam, group: 'Kreutz' }));
  });
  const htmlSix = E.discoveryHistoryList.innerHTML;
  check('all six cameras save to history', readHist().length === 6, 'len=' + readHist().length);
  check('all six camera badges render (C2 C3 CCOR-1 CCOR-2 COR2-A HI1-A)',
    ['C2', 'C3', 'CCOR-1', 'CCOR-2', 'COR2-A', 'HI1-A'].every((x) => htmlSix.indexOf('>' + x + '<') >= 0), htmlSix.slice(0, 600));

  // 11. TTL expiry: retain through 24h, expire at 24h + 1ms (render/load/save pruning)
  clearDiscoveryHistory();
  applyResultToView(fakeView('C2', namesEx), resultWith(78.1, ptsEx, { camera: 'C2', group: 'Kreutz' }));
  check('TTL seed saved at T0', readHist().length === 1 && readHist()[0].detectedAt === T0);
  globalThis.__now = T0 + 24 * 3600 * 1000 - 1;
  renderDiscoveryHistory();
  check('record retained at 23:59:59.999', readHist().length === 1, 'len=' + readHist().length);
  globalThis.__now = T0 + 24 * 3600 * 1000;
  renderDiscoveryHistory();
  check('record retained at exactly 24:00:00.000', readHist().length === 1, 'len=' + readHist().length);
  globalThis.__now = T0 + 24 * 3600 * 1000 + 1;
  renderDiscoveryHistory();
  check('record expired at 24h + 1ms and removed from storage',
    readHist().length === 0 && E.discoveryHistoryList.innerHTML.indexOf('아직 최근 24시간') >= 0,
    'len=' + readHist().length + ' html=' + E.discoveryHistoryList.innerHTML);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('history test failed');
})();
"""

EPILOGUE_BACKLOG = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const HKEY = 'soho_comet_history_12h_v1';
  const T0 = __now;
  async function pump(n) { for (let i = 0; i < (n || 30); i++) await Promise.resolve(); }
  function readHist() { try { return JSON.parse(localStorage.getItem(HKEY) || '[]'); } catch (e) { return []; } }
  function readSeen() { try { return backlogReadLastSeen(); } catch (e) { return {}; } }

  // --- unit: sliding windows / overlap / time-jump skip / first-visit fallback ---
  const c2Seen = { lastFrameTimeMs: Date.UTC(2026, 11, 21, 5, 0, 0), lastFile: '20261221_0500_c2_1024.jpg' };
  const w = buildBacklogWindows('C2', FRAME_SETS.C2, c2Seen);
  check('last_seen 이후 첫 새 프레임 + 앞 2장 겹침 슬라이딩 윈도우 (3개)',
    w.windows.length === 3
      && w.windows[0].names.join('|') === '20261221_0448_c2_1024.jpg|20261221_0500_c2_1024.jpg|20261221_0512_c2_1024.jpg'
      && w.windows[1].names.join('|') === '20261221_0500_c2_1024.jpg|20261221_0512_c2_1024.jpg|20261221_0524_c2_1024.jpg',
    JSON.stringify(w.windows.map((x) => x.names)));
  check('시간 점프(위성 수신 갭) 구간은 건너뛰고 이후 정상 3장은 유지',
    w.skipped_gap === 2 && w.windows[2].names.join('|') === '20261221_0600_c2_1024.jpg|20261221_0612_c2_1024.jpg|20261221_0624_c2_1024.jpg',
    'skipped=' + w.skipped_gap + ' last=' + JSON.stringify(w.windows[2] && w.windows[2].names));
  const c3Seen = { lastFrameTimeMs: Date.UTC(2026, 11, 21, 5, 24, 0), lastFile: '20261221_0524_c3_1024.jpg' };
  check('최신 프레임이 이미 last_seen이면 밀린 구간 0개', buildBacklogWindows('C3', FRAME_SETS.C3, c3Seen).windows.length === 0);
  const twelve = [];
  for (let i = 0; i < 12; i++) {
    const mins = 4 * 60 + i * 12;
    const hh = String(Math.floor(mins / 60)).padStart(2, '0');
    const mm = String(mins % 60).padStart(2, '0');
    twelve.push(`20261221_${hh}${mm}_c2_1024.jpg`);
  }
  const fb = buildBacklogWindows('C2', twelve, null);
  check('최초 방문(last_seen 없음)은 10프레임 제한 없이 최근 24시간 전체(10개 윈도우) 스캔',
    fb.windows.length === 10 && fb.windows[0].names[0] === twelve[0] && fb.mode === '24h',
    'windows=' + fb.windows.length + ' first=' + (fb.windows[0] && fb.windows[0].names[0]));

  // --- full 6-camera backlog scan ---
  __useBacklogFrames = true;
  const queue = [
    { score: 60 },
    { score: 78.1, group: 'Kreutz', pts_orig: [[150, 250], [180, 260], [210, 270]] },
    { score: 65 },
    { score: 80.0, group: 'Kreutz', pts_orig: [[10, 20], [20, 30], [30, 40]] },
    { score: 50 }, { score: 50 }, { score: 55 }, { score: 51 }, { score: 52 }, { score: 53 }, { score: 54 }
  ];
  __analyzeQueue.length = 0; queue.forEach((q) => __analyzeQueue.push(q));
  const engineBefore = (__engineCalls || []).length + (__analyzeCalls || []).length;

  // capture live status + button text transitions
  const statusLog = [];
  const statusEl = document.getElementById('backlogStatus');
  E.backlogStatus = statusEl;
  let statusVal = statusEl.textContent || '';
  Object.defineProperty(statusEl, 'textContent', {
    configurable: true,
    get() { return statusVal; },
    set(v) { statusVal = String(v); statusLog.push(statusVal); },
  });
  const btnLog = [];
  let btnVal = '⏪ 밀린 후보 검사 (최대 24시간)';
  Object.defineProperty(E.backlogScanBtn, 'textContent', {
    configurable: true,
    get() { return btnVal; },
    set(v) { btnVal = String(v); btnLog.push(btnVal); },
  });
  E.backlogScanBtn.textContent = '⏪ 밀린 후보 검사 (최대 24시간)';

  E.backlogScanBtn.dispatch('click');
  let final = '';
  for (let i = 0; i < 30000; i++) {
    await Promise.resolve();
    final = statusVal;
    if (final.indexOf('밀린 후보 검사 완료') >= 0 || final.indexOf('오류:') >= 0) break;
  }
  check('6개 카메라 밀린 후보 검사 완료 상태 표시',
    final.indexOf('밀린 후보 검사 완료') >= 0 && final.indexOf('11개 구간 분석') >= 0
      && final.indexOf('✨ 2개 발견') >= 0 && final.indexOf('최신 1개') >= 0,
    final);
  check('진행 표시: `C2 2/3 스캔 중 · 전체 2/11` 패턴이 실시간 로그에 있음',
    statusLog.some((s) => /C2 2\/3 스캔 중 · 전체 \d+\/11/.test(s)),
    JSON.stringify(statusLog.slice(0, 8)));
  check('실행 중 버튼이 ⏹️ 중지로 바뀌었다가 완료 후 ⏪ 밀린 후보 검사 (최대 24시간)으로 복귀',
    btnLog.indexOf('⏹️ 중지') >= 0 && btnLog[btnLog.length - 1] === '⏪ 밀린 후보 검사 (최대 24시간)',
    JSON.stringify(btnLog));

  const c3Row = E.backlogCamC3;
  check('밀린 사진 0개인 C3는 최신 상태(밀린 구간 없음)로 빠르게 스킵',
    c3Row.textContent.indexOf('최신 상태(밀린 구간 없음)') >= 0 && c3Row.classList.contains('skip'),
    c3Row.textContent);
  const c2Row = E.backlogCamC2;
  check('C2 완료 행: 3개 검사 · 1개 발견 · 시간점프 2구간 제외',
    c2Row.textContent.indexOf('완료 · 3개 검사') >= 0 && c2Row.textContent.indexOf('✨ 1개 발견') >= 0
      && c2Row.textContent.indexOf('시간점프 2구간 제외') >= 0,
    c2Row.textContent);

  const hist = readHist();
  check('70점+ 발견 2건이 24시간 기록에 즉시 저장됨 (C2 78.1 / CCOR-1 80.0)',
    hist.length === 2
      && hist.some((r) => r.camera === 'C2' && r.score === 78.1 && r.names.join('|') === '20261221_0500_c2_1024.jpg|20261221_0512_c2_1024.jpg|20261221_0524_c2_1024.jpg')
      && hist.some((r) => r.camera === 'CCOR1' && r.score === 80.0 && r.names.join('|') === '20261221_0430_ccor1_1024by960.jpg|20261221_0445_ccor1_1024by960.jpg|20261221_0500_ccor1_1024by960.jpg'),
    JSON.stringify(hist));
  const c2Rec = hist.filter((r) => r.camera === 'C2')[0];
  check('발견 기록 timeline이 원본 좌표 + UTC HH:MM으로 렌더됨',
    c2Rec && formatDiscoveryTimeline(c2Rec) === '05:00 x=150.0, y=250.0 → 05:12 x=180.0, y=260.0 → 05:24 x=210.0, y=270.0'
      && E.discoveryHistoryList.innerHTML.indexOf('05:00 x=150.0, y=250.0') >= 0,
    c2Rec ? formatDiscoveryTimeline(c2Rec) : '');
  check('발견 알림음(2회 × 8 오실레이터)과 발견 배너/차임 상태줄 갱신',
    __audio.oscs.length === 16 && E.discoveryBanner.hidden === false
      && E.discoveryBanner.textContent.indexOf('CCOR1') >= 0 && E.discoveryBanner.textContent.indexOf('80') >= 0
      && E.chimeLine.textContent.indexOf('혜성 의심 후보 발견') >= 0,
    'oscs=' + __audio.oscs.length + ' banner=' + E.discoveryBanner.textContent);

  const seen = readSeen();
  const wantLatest = {
    C2: Date.UTC(2026, 11, 21, 6, 24), C3: Date.UTC(2026, 11, 21, 5, 24),
    CCOR1: Date.UTC(2026, 11, 21, 5, 15), CCOR2: Date.UTC(2026, 11, 21, 5, 15),
    COR2A: Date.UTC(2026, 11, 21, 5, 15), HI1A: Date.UTC(2026, 11, 21, 4, 40),
  };
  check('스캔 완료 후 6개 카메라 last_seen이 최신 프레임 시각/파일과 lastCheckedAt으로 갱신',
    ['C2', 'C3', 'CCOR1', 'CCOR2', 'COR2A', 'HI1A'].every((c) => seen[c]
      && seen[c].lastFrameTimeMs === wantLatest[c] && seen[c].lastCheckedAt === T0 && seen[c].lastFile),
    JSON.stringify(seen));

  // --- second run: no backlog on all six, no extra analysis ---
  __analyzeQueue.length = 0;
  const engineMid = (__engineCalls || []).length + (__analyzeCalls || []).length;
  E.backlogScanBtn.dispatch('click');
  let final2 = '';
  for (let i = 0; i < 30000; i++) {
    await Promise.resolve();
    final2 = statusVal;
    if (final2.indexOf('추가 분석 없음') >= 0 || final2.indexOf('오류:') >= 0) break;
  }
  const engineAfter = (__engineCalls || []).length + (__analyzeCalls || []).length;
  check('두 번째 실행은 6개 카메라 모두 최신 상태로 스킵하고 재분석하지 않음',
    final2.indexOf('추가 분석 없음') >= 0 && final2.indexOf('최신 상태 6개 카메라') >= 0
      && engineAfter === engineMid && readHist().length === 2,
    final2 + ' / analyses=' + (engineMid - engineBefore) + '->' + (engineAfter - engineBefore));

  // --- stop button while running requests cancellation ---
  backlogRunning = true;
  backlogCancelRequested = false;
  E.backlogScanBtn.disabled = false;
  E.backlogScanBtn.dispatch('click');
  const stopRequested = backlogCancelRequested === true && E.backlogScanBtn.textContent.indexOf('중지') >= 0;
  backlogRunning = false;
  backlogCancelRequested = false;
  E.backlogScanBtn.textContent = '⏪ 밀린 후보 검사 (최대 24시간)';
  check('실행 중 버튼 클릭은 중지 요청(⏹️ 중지 중…)으로 동작', stopRequested, E.backlogScanBtn.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('backlog test failed');
})();
"""


def run_epilogue(html: str, mode: str, storage: dict, now_ms: int, epilogue: str):
    ctx, _ = new_context(html, mode, storage, now_ms)
    ctx.eval(epilogue)
    err = pump(ctx, 800000)
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    return ctx, results, err


def main() -> int:
    html = PAGE.read_text(encoding="utf-8")
    mode = "mini" if "api/analyze" in html else "site"
    all_results = []
    errors = []

    # ---------- run 1: history core ----------
    ctx, res1, err1 = run_epilogue(html, mode, {}, T0, EPILOGUE_HISTORY)
    all_results.extend(res1)
    if err1:
        errors.append("history: " + err1)
    reload_seed = None
    if not err1:
        raw = ctx.eval("globalThis.__reloadSeed || null")
        reload_seed = str(raw) if raw else None  # localStorage value is a JSON string

    # static title / version checks
    all_results.append(("PASS " if "📜 최근 24시간 발견 기록 (70점+)" in html else "FAIL ")
                       + "panel title 최근 24시간 발견 기록 (70점+) exists")
    all_results.append(("PASS " if "⏪ 밀린 후보 검사 (최대 24시간)" in html else "FAIL ")
                       + "button label ⏪ 밀린 후보 검사 (최대 24시간) exists")
    all_results.append(("PASS " if "🕓 24시간 전체 다시 검사" in html else "FAIL ")
                       + "button label 🕓 24시간 전체 다시 검사 exists")
    all_results.append(("PASS " if "const BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000;" in html else "FAIL ")
                       + "BACKLOG_WINDOW_MS = 24h constant exists")
    all_results.append(("PASS " if "const DISCOVERY_HISTORY_TTL_MS = 24 * 60 * 60 * 1000;" in html else "FAIL ")
                       + "DISCOVERY_HISTORY_TTL_MS = 24h constant exists")

    # ---------- run 2: browser reload simulation within 24h ----------
    if reload_seed:
        st = {"soho_comet_history_12h_v1": reload_seed}
        ctx2, _ = new_context(html, mode, st, T0 + 12 * 3600 * 1000)
        err2 = pump(ctx2, 200000)
        if err2:
            errors.append("reload 12h: " + err2)
        info2 = json.loads(ctx2.eval(
            "JSON.stringify({len:(JSON.parse(localStorage.getItem('soho_comet_history_12h_v1')||'[]')).length,"
            "html:document.getElementById('discoveryHistoryList').innerHTML})"
        ))
        ok2 = (info2["len"] == 2 and "05:00 x=" in info2["html"]
               and ("85.0" in info2["html"] or "91.1" in info2["html"]))
        all_results.append(("PASS " if ok2 else "FAIL ")
                           + "reload (fresh context) 12h later still shows 24h history from localStorage :: "
                           + f"len={info2['len']}")

        # ---------- run 3: browser reload after 24h + 1ms -> pruned on load ----------
        ctx3, _ = new_context(html, mode, st, T0 + 24 * 3600 * 1000 + 1)
        err3 = pump(ctx3, 200000)
        if err3:
            errors.append("reload expired: " + err3)
        info3 = json.loads(ctx3.eval(
            "JSON.stringify({len:(JSON.parse(localStorage.getItem('soho_comet_history_12h_v1')||'[]')).length,"
            "html:document.getElementById('discoveryHistoryList').innerHTML})"
        ))
        ok3 = info3["len"] == 0 and "아직 최근 24시간" in info3["html"]
        all_results.append(("PASS " if ok3 else "FAIL ")
                           + "reload after 24h + 1ms prunes expired history on load :: "
                           + f"len={info3['len']}")
    else:
        all_results.append("FAIL reload seed captured from first context")

    # ---------- run 4: backlog scan ----------
    seen_seed = {
        "C2": {"lastFrameTimeMs": 1797829200000, "lastFile": "20261221_0500_c2_1024.jpg", "lastCheckedAt": T0 - 3600000},
        "C3": {"lastFrameTimeMs": 1797830640000, "lastFile": "20261221_0524_c3_1024.jpg", "lastCheckedAt": T0 - 3600000},
    }
    backlog_storage = {"soho_comet_last_seen_v1": json.dumps(seen_seed)}
    ctx4, res4, err4 = run_epilogue(html, mode, backlog_storage, T0, EPILOGUE_BACKLOG)
    all_results.extend(res4)
    if err4:
        errors.append("backlog: " + err4)

    for r in all_results:
        print(r)
    failed = [r for r in all_results if not r.startswith("PASS")]
    print(f"{len(all_results) - len(failed)}/{len(all_results)} checks passed")
    for e in errors:
        print("runtime error:", e, file=sys.stderr)
    return 1 if failed or not all_results or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
