#!/usr/bin/env python3
"""Deterministic test for the 🔔 discovery chime in index.html (PWA site or mini-app page).

Runs the page's inline script in QuickJS with a DOM / Canvas / fetch / Web Audio mock and checks:
  - default toggle ON and status line (both 🔔 discovery and v15 📸 new-photo chimes)
  - 🔊 소리 테스트 button unlocks AudioContext (resume) and plays the 4-note C5-E5-G5-C6 chime
  - v15 🔊 새 사진 소리 button plays a short 2-note G5 -> B5 soft-sine ding-dong (2 oscillators,
    clearly different from the 8-oscillator discovery chime)
  - switching C2/C3 auto mode ON unlocks AudioContext (resume)
  - a new 3-frame analysis with a confirmed >=70 candidate plays the discovery chime ONCE
    and shows the 🔔 혜성 의심 후보 발견! banner + status line (no new-photo chime overlap)
  - same-3-files skip rings nothing
  - a new analysis with no confirmed candidate rings ONLY the v15 new-photo chime
  - discovery sound toggle OFF suppresses the discovery chime while still showing the notice
    (a confirmed candidate never falls back to the new-photo chime)
  - new-photo sound toggle OFF suppresses the new-photo chime; ON unlocks audio again
  - page without AudioContext runs without errors (both chime functions return false)

Usage: python3 tests/discovery_chime_harness.py [path/to/index.html]
"""
import json
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "index.html"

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
    id: id || '',
    className: '',
    title: '',
    textContent: '',
    hidden: false,
    checked: false,
    disabled: false,
    style: {},
    dataset: {},
    children: [],
    handlers: {},
    _innerHTML: '',
    width: 512,
    height: 512,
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
  };
  Object.defineProperty(el, 'innerHTML', {
    get() {
      return this._innerHTML + this.children.map((c) => `<${String(c.tagName).toLowerCase()} class="${c.className || ''}">${c._innerHTML || ''}</${String(c.tagName).toLowerCase()}>`).join('');
    },
    set(v) { this._innerHTML = String(v); this.children = []; },
  });
  if (String(tag).toLowerCase() === 'canvas') {
    const calls = { clearRect: 0, drawImage: 0, arc: 0, fillText: 0 };
    el._ctxCalls = calls;
    const ctx = {
      clearRect() { calls.clearRect++; },
      drawImage() { calls.drawImage++; },
      save() {}, restore() {}, setLineDash() {}, beginPath() {}, moveTo() {}, lineTo() {}, stroke() {},
      arc() { calls.arc++; },
      fillText() { calls.fillText++; },
      getImageData(x, y, w, h) { return { data: new Uint8ClampedArray(w * h * 4) }; },
    };
    el.getContext = () => ctx;
    el.toDataURL = () => 'data:image/jpeg;base64,AAAA';
  }
  return el;
}

const ids = ['linkC2','linkC3','analyzeBtn','viewerPanel','resultPanel','blinkCanvas','framePill','frameSelect','playToggle','candList','statusSummary','reportsCheckedTxt','recentReportsList','learnedBadge','learnedDetail','camGroup','slot0','slot1','slot2','multiInput','autoWarning','autoC2','autoC3','wakeLockToggle','discoverySoundToggle','testChimeBtn','newPhotoSoundToggle','testPhotoChimeBtn','photoChimeLine','autoLineC2','autoLineC3','wakeLine','chimeLine','discoveryBanner','autoPanelC2','autoPanelC3','autoViewerC2','autoViewerC3','autoCanvasC2','autoCanvasC3','autoFramePillC2','autoFramePillC3','autoFrameSelectC2','autoFrameSelectC3','autoPlayC2','autoPlayC3','autoFilesC2','autoFilesC3','autoBadgeC2','autoBadgeC3','autoSummaryC2','autoSummaryC3','autoMetaC2','autoMetaC3','autoCandListC2','autoCandListC3','refreshReportsBtn','autoCCOR1','autoCCOR2','autoCOR2A','autoHI1A','autoLineCCOR1','autoLineCCOR2','autoLineCOR2A','autoLineHI1A','linkCCOR1','linkCCOR2','linkCOR2A','linkHI1A','autoPanelCCOR1','autoViewerCCOR1','autoCanvasCCOR1','autoFramePillCCOR1','autoFrameSelectCCOR1','autoPlayCCOR1','autoFilesCCOR1','autoBadgeCCOR1','autoSummaryCCOR1','autoMetaCCOR1','autoCandListCCOR1','autoPanelCCOR2','autoViewerCCOR2','autoCanvasCCOR2','autoFramePillCCOR2','autoFrameSelectCCOR2','autoPlayCCOR2','autoFilesCCOR2','autoBadgeCCOR2','autoSummaryCCOR2','autoMetaCCOR2','autoCandListCCOR2','autoPanelCOR2A','autoViewerCOR2A','autoCanvasCOR2A','autoFramePillCOR2A','autoFrameSelectCOR2A','autoPlayCOR2A','autoFilesCOR2A','autoBadgeCOR2A','autoSummaryCOR2A','autoMetaCOR2A','autoCandListCOR2A','autoPanelHI1A','autoViewerHI1A','autoCanvasHI1A','autoFramePillHI1A','autoFrameSelectHI1A','autoPlayHI1A','autoFilesHI1A','autoBadgeHI1A','autoSummaryHI1A','autoMetaHI1A','autoCandListHI1A'];
const els = {};
function reg(id, tag) { const e = makeEl(tag || 'div', id); els[id] = e; return e; }
ids.forEach((id) => {
  if (id === 'blinkCanvas' || id === 'autoCanvasC2' || id === 'autoCanvasC3' || id === 'autoCanvasCCOR1' || id === 'autoCanvasCCOR2' || id === 'autoCanvasCOR2A' || id === 'autoCanvasHI1A') reg(id, 'canvas');
  else reg(id, 'div');
});
['frameSelect', 'autoFrameSelectC2', 'autoFrameSelectC3', 'autoFrameSelectCCOR1', 'autoFrameSelectCCOR2', 'autoFrameSelectCOR2A', 'autoFrameSelectHI1A'].forEach((id) => {
  for (let f = 0; f < 3; f++) {
    const b = makeEl('button');
    b.className = 'seg-btn' + (f === 0 ? ' active' : '');
    b.dataset.f = String(f);
    els[id].appendChild(b);
  }
});
['C2', 'C3', 'CCOR1', 'CCOR2', 'COR2A', 'HI1A'].forEach((cam) => {
  const b = makeEl('button');
  b.className = 'seg-btn' + (cam === 'C2' ? ' active' : '');
  b.dataset.cam = cam;
  els.camGroup.appendChild(b);
});
els.autoWarning.hidden = true;
els.discoveryBanner.hidden = true;      // matches <div id="discoveryBanner" hidden>
els.discoverySoundToggle.checked = true; // matches <input ... checked>
els.newPhotoSoundToggle.checked = true; // v15: matches <input id="newPhotoSoundToggle" ... checked>
els.autoViewerC2.hidden = true;
els.autoViewerC3.hidden = true;
els.autoViewerCCOR1.hidden = true;
els.autoViewerCCOR2.hidden = true;
els.autoViewerCOR2A.hidden = true;
els.autoViewerHI1A.hidden = true;

globalThis.__els = els;
globalThis.__log = log;
globalThis.document = {
  visibilityState: 'visible',
  _handlers: {},
  getElementById(id) { return els[id] || (els[id] = makeEl('div', id)); },
  createElement(tag) { return makeEl(tag); },
  querySelectorAll(sel) {
    if (sel === '#camGroup .seg-btn') return els.camGroup.querySelectorAll('.seg-btn');
    if (sel === '.slot input[type="file"]') return [];
    return [];
  },
  addEventListener(type, fn) { (this._handlers[type] = this._handlers[type] || []).push(fn); },
  _fire(type) { (this._handlers[type] || []).forEach((fn) => fn()); },
};
globalThis.window = globalThis;
globalThis.initialData = {
  learned_count: 4409,
  model_info: { years_covered: '2000~2026', distinct_comets: 100 },
  reports: [],
};

let __timerId = 0;
globalThis.setTimeout = () => ++__timerId;
globalThis.clearTimeout = () => {};
globalThis.setInterval = () => ++__timerId;
globalThis.clearInterval = () => {};
globalThis.AbortController = class { constructor() { this.signal = {}; } abort() {} };
globalThis.URL = { createObjectURL: () => 'blob:mock', revokeObjectURL: () => {} };
globalThis.Image = class {
  constructor() { this.width = 1024; this.height = 1024; this.onload = null; this.onerror = null; }
  set src(v) { this._src = v; Promise.resolve().then(() => { if (this.onload) this.onload(); }); }
  get src() { return this._src; }
};
Object.defineProperty(globalThis, 'navigator', { value: {}, configurable: true });

globalThis.__nextScore = null; // null -> cam default (C2 91.1 / C3 88.8)
globalThis.__fileRev = 0;
const FILE_SETS = {
  c2: [
    ['20261221_1000_c2_1024.jpg', '20261221_1012_c2_1024.jpg', '20261221_1024_c2_1024.jpg'],
    ['20261221_1012_c2_1024.jpg', '20261221_1024_c2_1024.jpg', '20261221_1036_c2_1024.jpg'],
    ['20261221_1024_c2_1024.jpg', '20261221_1036_c2_1024.jpg', '20261221_1048_c2_1024.jpg']
  ],
  c3: [
    ['20261221_1006_c3_1024.jpg', '20261221_1018_c3_1024.jpg', '20261221_1030_c3_1024.jpg'],
    ['20261221_1018_c3_1024.jpg', '20261221_1030_c3_1024.jpg', '20261221_1042_c3_1024.jpg'],
    ['20261221_1030_c3_1024.jpg', '20261221_1042_c3_1024.jpg', '20261221_1054_c3_1024.jpg']
  ]
};
function revFiles(camLower) {
  const arr = FILE_SETS[camLower] || FILE_SETS.c2;
  const idx = Math.max(0, Math.min(arr.length - 1, __fileRev | 0));
  return arr[idx].slice();
}

function makeResult(cam, manual) {
  const score = __nextScore !== null ? __nextScore : (cam === 'C2' ? 91.1 : 88.8);
  const cand = {
    score: score, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
    pts_512: [[10, 10], [20, 20], [30, 30]],
    pts_orig: [[20, 20], [40, 40], [60, 60]],
    pts_1024: [[40, 40], [80, 80], [120, 120]],
    known_match: null, predicted_group: cam === 'C2' ? 'Kreutz-C2' : 'Meyer-C3',
    group_similarity: 0.9, morphology: { comet_likeness: 0.8 },
  };
  return {
    ok: true,
    candidates: score >= 70 ? [cand] : [],
    bg_stars: [{ pts_512: [[1, 1], [2, 2], [3, 3]] }, { pts_512: [[4, 4], [5, 5], [6, 6]] }],
    weak_candidates: score < 70 ? [] : [{ score: 55.5, speed_px_hr: 40, cos_sun: 0.8, predicted_group: 'weak-' + cam, pts_1024: [[1, 2], [3, 4], [5, 6]] }],
    weak_count: score < 70 ? 0 : 1, rejected_speed_count: 3, candidate_cutoff: 70, reports_checked: 80,
    learned_count: 4409, model_info: { years_covered: '2000~2026' },
  };
}

function textRes(text) { return { ok: true, status: 200, text: async () => text, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) }; }
function jsonRes(obj) { return { ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj), blob: async () => ({ size: 0, type: '' }) }; }
function blobRes() { return { ok: true, status: 200, blob: async () => ({ size: 5000, type: 'image/jpeg' }), text: async () => '', json: async () => ({}) }; }
globalThis.__engineCalls = [];
globalThis.__analyzeCalls = [];

if (window.__PAGE_MODE === 'mini') {
  globalThis.fetch = function (url, opts) {
    url = String(url);
    if (url.indexOf('api/latest?cam=c2') === 0 || url.indexOf('api/latest?cam=c3') === 0) {
      const camLower = url.indexOf('cam=c3') >= 0 ? 'c3' : 'c2';
      const names = revFiles(camLower);
      return Promise.resolve(jsonRes({
        ok: true, camera: camLower.toUpperCase(), latest_key: names.join('|'),
        files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=' + camLower + '&name=' + n }))
      }));
    }
    if (url.indexOf('api/analyze') === 0) {
      const body = JSON.parse(opts.body);
      __analyzeCalls.push({ cam: body.camera, orig_size: body.orig_size, images: body.images.length });
      return Promise.resolve(jsonRes(makeResult(body.camera, false)));
    }
    if (url.indexOf('api/reports') === 0) return Promise.resolve(jsonRes({ reports: [] }));
    return Promise.resolve({ ok: false, status: 404, json: async () => ({}), text: async () => '', blob: async () => ({ size: 0, type: '' }) });
  };
} else {
  globalThis.SohoCometEngine = {
    modelInfo: () => ({ years_covered: '2000~2026', distinct_comets: 100 }),
    analyzeFrames(frames, cam, origSize, model) {
      __engineCalls.push({ cam: cam, origSize: origSize });
      return makeResult(cam, false);
    },
    parseReportsMarkdown: () => [],
    parseReportsHtml: () => [],
  };
  globalThis.fetch = function (url) {
    url = String(url);
    if (url.indexOf('comet_model.json') >= 0) return Promise.resolve(jsonRes({ learned_count: 4409 }));
    if (url.indexOf('soho.nascom.nasa.gov') >= 0) {
      if (url.charAt(url.length - 1) === '/') {
        const camLower = url.indexOf('/c2/') >= 0 ? 'c2' : 'c3';
        return Promise.resolve(textRes(revFiles(camLower).join(' ')));
      }
      if (url.slice(-4) === '.jpg') return Promise.resolve(blobRes());
    }
    return Promise.resolve({ ok: false, status: 404, text: async () => '', json: async () => ({}), blob: async () => ({ size: 0, type: '' }) });
  };
}
"""

AUDIO_PRELUDE = r"""
globalThis.__audio = { contexts: 0, resumes: 0, oscs: [], starts: 0, stops: 0, ramps: [], peakGains: [], lastCtx: null };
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
      setValueAtTime(v, t) {},
      exponentialRampToValueAtTime(v, t) { __audio.ramps.push(v); if (v > 0.0002) __audio.peakGains.push(v); }
    };
    return { gain: param, connect() {} };
  }
  createOscillator() {
    const freqEvents = [];
    const osc = {
      type: 'sine',
      frequency: { setValueAtTime(v, t) { freqEvents.push(v); } },
      connect() {},
      start(t) {
        __audio.starts++;
        __audio.oscs.push({ type: osc.type, freq: freqEvents[0], start: t });
      },
      stop() { __audio.stops++; }
    };
    return osc;
  }
}
globalThis.AudioContext = MockAudioContext;
"""

EPILOGUE_COMMON = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 30); i++) await Promise.resolve(); }
  async function waitLine(cam, needles, max) {
    for (let i = 0; i < (max || 800); i++) {
      const t = E['autoLine' + cam].textContent;
      if (needles.every((s) => t.indexOf(s) >= 0)) return t;
      await Promise.resolve();
    }
    return E['autoLine' + cam].textContent;
  }
"""

EPILOGUE_AUDIO = EPILOGUE_COMMON + r"""
  const A = __audio;

  // 0. default toggle ON + status line
  check('discovery toggle default ON', E.discoverySoundToggle.checked === true);
  check('chime status line shows 켜짐', E.chimeLine.textContent.indexOf('🔔 발견 알림음: 켜짐') >= 0, E.chimeLine.textContent);
  check('chime toggle has on class', E.chimeLine.classList.contains('on'));
  check('discovery banner starts hidden', E.discoveryBanner.hidden === true);
  // v15: 📸 new photo chime toggle + status line defaults
  check('new photo sound toggle default ON', E.newPhotoSoundToggle.checked === true);
  check('photo chime status line shows 켜짐 + 딩동', E.photoChimeLine.textContent.indexOf('📸 새 사진 알림음: 켜짐') >= 0 && E.photoChimeLine.textContent.indexOf('딩동') >= 0, E.photoChimeLine.textContent);
  check('photo chime toggle has on class', E.photoChimeLine.classList.contains('on'));

  // 1. test button: unlocks audio context and plays C5-E5-G5-C6 chime
  E.testChimeBtn.dispatch('click');
  await pump(5);
  check('test button creates AudioContext', A.contexts === 1);
  check('test button unlocks via resume()', A.resumes === 1 && A.lastCtx.state === 'running');
  check('test chime plays 8 oscillators (4 notes + 4 overtones)', A.oscs.length === 8, 'oscs=' + A.oscs.length);
  const freqs = A.oscs.map((o) => o.freq);
  check('chime notes are C5-E5-G5-C6', [523.25, 659.25, 783.99, 1046.50].every((f) => freqs.indexOf(f) >= 0), JSON.stringify(freqs));
  check('chime uses sine + triangle waves', A.oscs.some((o) => o.type === 'sine') && A.oscs.some((o) => o.type === 'triangle'));
  check('chime has exponential decay envelope to near-zero', A.ramps.filter((v) => v === 0.0001).length >= 4);
  check('chime volume is moderate (peak <= 0.2)', A.peakGains.length > 0 && Math.max.apply(null, A.peakGains) <= 0.2, JSON.stringify(A.peakGains));
  check('all chime oscillators started and stopped', A.starts === 8 && A.stops === 8, 'starts=' + A.starts + ' stops=' + A.stops);
  check('test button updates chime line', E.chimeLine.textContent.indexOf('소리 테스트') >= 0, E.chimeLine.textContent);

  // 1b. v15 🔊 새 사진 소리 test button: short 2-note G5 -> B5 soft sine ding-dong
  E.testPhotoChimeBtn.dispatch('click');
  await pump(5);
  check('new photo test button reuses unlocked AudioContext', A.contexts === 1, 'contexts=' + A.contexts);
  check('new photo test chime plays 2 oscillators (ding-dong)', A.oscs.length === 10, 'oscs=' + A.oscs.length);
  const nf = A.oscs.slice(8).map((o) => o.freq);
  check('new photo chime notes are G5 (783.99Hz) -> B5 (987.77Hz)', nf.length === 2 && nf[0] === 783.99 && nf[1] === 987.77, JSON.stringify(nf));
  check('new photo chime is pure sine (no triangle/overtones)', A.oscs.slice(8).every((o) => o.type === 'sine'), JSON.stringify(A.oscs.slice(8).map((o) => o.type)));
  check('new photo chime notes start ~0.14s apart (short ~0.35s ding-dong)', Math.abs((A.oscs[9].start - A.oscs[8].start) - 0.14) < 0.001, 'dt=' + (A.oscs[9].start - A.oscs[8].start));
  check('new photo chime is distinct from the discovery chime (no C5/E5/C6)', nf.indexOf(523.25) < 0 && nf.indexOf(659.25) < 0 && nf.indexOf(1046.5) < 0, JSON.stringify(nf));
  check('new photo chime volume is moderate (peak <= 0.2)', Math.max.apply(null, A.peakGains) <= 0.2, JSON.stringify(A.peakGains));
  check('all new photo chime oscillators started and stopped', A.starts === 10 && A.stops === 10, 'starts=' + A.starts + ' stops=' + A.stops);
  check('new photo test button updates photo chime line', E.photoChimeLine.textContent.indexOf('새 사진 소리 테스트') >= 0 && E.photoChimeLine.textContent.indexOf('딩동') >= 0, E.photoChimeLine.textContent);

  // 2. C2 auto ON == user gesture -> resume() unlock, then discovery rings once
  A.oscs.length = 0;
  A.lastCtx.state = 'suspended';
  const resumesBefore = A.resumes;
  setToggle('autoC2', true);
  check('C2 auto toggle ON unlocks audio via resume()', A.resumes === resumesBefore + 1);
  let line = await waitLine('C2', ['분석 완료']);
  check('C2 auto analysis finished', line.indexOf('분석 완료') >= 0, line);
  check('C2 70+ candidate rings chime exactly once', A.oscs.length === 8, 'oscs=' + A.oscs.length);
  check('C2 discovery status line shows alert', line.indexOf('🔔 혜성 의심 후보 발견!') >= 0 && line.indexOf('확실 후보 1개') >= 0, line);
  check('C2 discovery banner shown', E.discoveryBanner.hidden === false && E.discoveryBanner.textContent.indexOf('🔔 혜성 의심 후보 발견!') >= 0 && E.discoveryBanner.textContent.indexOf('C2') >= 0 && E.discoveryBanner.textContent.indexOf('91.1') >= 0, E.discoveryBanner.textContent);
  check('chime line notes discovery', E.chimeLine.textContent.indexOf('혜성 의심 후보 발견') >= 0, E.chimeLine.textContent);

  // 3. same 3 files skip -> no chime
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  line = await waitLine('C2', ['변화 없음']);
  check('same 3 files skip still works', line.indexOf('변화 없음') >= 0, line);
  check('same 3 files skip rings no chime (neither discovery nor new-photo)', A.oscs.length === 8, 'oscs=' + A.oscs.length);

  // 4. new files, no confirmed (>=70) candidate -> v15 rings ONLY the 2-note new-photo chime
  __nextScore = 65;
  __fileRev = 1;
  const bannerBeforeNewPhoto = E.discoveryBanner.textContent;
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  line = await waitLine('C2', ['확실 후보 0개']);
  check('new files analyzed without confirmed candidate', line.indexOf('분석 완료') >= 0 && line.indexOf('확실 후보 0개') >= 0, line);
  check('no confirmed candidate rings ONLY the 2-note new-photo chime (no discovery chime)', A.oscs.length === 10, 'oscs=' + A.oscs.length);
  const nf4 = A.oscs.slice(8).map((o) => o.freq);
  check('auto new-photo chime is G5 -> B5 (not C5-E5-G5-C6)', nf4.length === 2 && nf4[0] === 783.99 && nf4[1] === 987.77, JSON.stringify(nf4));
  check('auto new-photo chime is pure sine', A.oscs.slice(8).every((o) => o.type === 'sine'));
  check('new-photo arrival does NOT fire the discovery banner', E.discoveryBanner.textContent === bannerBeforeNewPhoto && E.discoveryBanner.textContent.indexOf('65') < 0, E.discoveryBanner.textContent);
  check('photo chime line reports new photo arrival for C2', E.photoChimeLine.textContent.indexOf('새 사진 도착') >= 0 && E.photoChimeLine.textContent.indexOf('C2') >= 0 && E.photoChimeLine.textContent.indexOf('1036') >= 0, E.photoChimeLine.textContent);

  // 5. sound OFF -> discovery still shown, but no chime
  setToggle('discoverySoundToggle', false);
  check('sound toggle OFF updates chime line', E.chimeLine.textContent.indexOf('꺼짐') >= 0 && !E.chimeLine.classList.contains('on'), E.chimeLine.textContent);
  __nextScore = 88;
  __fileRev = 2;
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  line = await waitLine('C2', ['분석 완료', '혜성 의심 후보 발견!']);
  check('sound OFF: 88-point candidate still shows alert banner/status', line.indexOf('🔔 혜성 의심 후보 발견!') >= 0 && E.discoveryBanner.textContent.indexOf('88') >= 0, line + ' / ' + E.discoveryBanner.textContent);
  check('sound OFF: discovery chime suppressed, confirmed candidate never falls back to new-photo chime', A.oscs.length === 10, 'oscs=' + A.oscs.length);

  // 6. sound toggle back ON unlocks audio again
  A.lastCtx.state = 'suspended';
  const resumesBefore2 = A.resumes;
  setToggle('discoverySoundToggle', true);
  check('sound toggle ON unlocks audio via resume()', A.resumes === resumesBefore2 + 1);
  check('sound toggle ON restores on state', E.chimeLine.classList.contains('on'));

  // 6b. v15 new-photo sound OFF -> new photo arrival rings nothing; ON again unlocks audio
  setToggle('newPhotoSoundToggle', false);
  check('new photo sound toggle OFF updates photo chime line', E.photoChimeLine.textContent.indexOf('꺼짐') >= 0 && !E.photoChimeLine.classList.contains('on'), E.photoChimeLine.textContent);
  __nextScore = 65;
  __fileRev = 0;
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  line = await waitLine('C2', ['확실 후보 0개']);
  check('new photo OFF: new files still analyzed without confirmed candidate', line.indexOf('분석 완료') >= 0 && line.indexOf('확실 후보 0개') >= 0, line);
  check('new photo OFF: new-photo chime suppressed', A.oscs.length === 10, 'oscs=' + A.oscs.length);
  check('new photo OFF: photo chime line still notes arrival while 꺼짐', E.photoChimeLine.textContent.indexOf('꺼짐') >= 0 && E.photoChimeLine.textContent.indexOf('새 사진 도착') >= 0, E.photoChimeLine.textContent);
  A.lastCtx.state = 'suspended';
  const resumesBefore4 = A.resumes;
  setToggle('newPhotoSoundToggle', true);
  check('new photo sound toggle ON unlocks audio via resume()', A.resumes === resumesBefore4 + 1 && A.lastCtx.state === 'running');
  check('new photo sound toggle ON restores on state', E.photoChimeLine.classList.contains('on') && E.photoChimeLine.textContent.indexOf('켜짐') >= 0, E.photoChimeLine.textContent);

  // 7. C3 auto ON with confirmed candidate rings chime once and names C3 in banner
  __nextScore = null; // C3 default mock score 88.8
  A.lastCtx.state = 'suspended';
  const resumesBefore3 = A.resumes;
  setToggle('autoC3', true);
  check('C3 auto toggle ON unlocks audio via resume()', A.resumes === resumesBefore3 + 1);
  line = await waitLine('C3', ['분석 완료', '혜성 의심 후보 발견!']);
  check('C3 auto analysis finished with discovery alert', line.indexOf('분석 완료') >= 0 && line.indexOf('🔔 혜성 의심 후보 발견!') >= 0, line);
  check('C3 70+ candidate rings discovery chime once (no new-photo overlap)', A.oscs.length === 18, 'oscs=' + A.oscs.length);
  const c3freqs = A.oscs.slice(10, 18).map((o) => o.freq);
  check('C3 confirmed run played the 4-note discovery chime (8 oscs incl. C5/E5/G5/C6)', c3freqs.indexOf(523.25) >= 0 && c3freqs.indexOf(659.25) >= 0 && c3freqs.indexOf(783.99) >= 0 && c3freqs.indexOf(1046.5) >= 0, JSON.stringify(c3freqs));
  check('C3 discovery banner names C3 and 88.8', E.discoveryBanner.textContent.indexOf('C3') >= 0 && E.discoveryBanner.textContent.indexOf('88.8') >= 0, E.discoveryBanner.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('discovery chime test failed');
})();
"""

EPILOGUE_NOAUDIO = EPILOGUE_COMMON + r"""
  check('no AudioContext: page loads with both toggles default ON', E.discoverySoundToggle.checked === true && E.newPhotoSoundToggle.checked === true);
  check('no AudioContext: playDiscoveryChime returns false safely', playDiscoveryChime() === false);
  check('no AudioContext: playNewPhotoChime returns false safely', playNewPhotoChime() === false);
  E.testChimeBtn.dispatch('click');
  E.testPhotoChimeBtn.dispatch('click');
  await pump(5);
  check('no AudioContext: discovery test button does not throw and explains', E.chimeLine.textContent.indexOf('재생할 수 없어요') >= 0, E.chimeLine.textContent);
  check('no AudioContext: new photo test button does not throw and explains', E.photoChimeLine.textContent.indexOf('재생할 수 없어요') >= 0, E.photoChimeLine.textContent);
  check('no AudioContext: discovery banner still hidden at start', E.discoveryBanner.hidden === true);
  setToggle('autoC2', true);
  const line = await waitLine('C2', ['분석 완료']);
  check('no AudioContext: auto analysis still completes', line.indexOf('분석 완료') >= 0, line);
  check('no AudioContext: discovery alert still shown in status + banner', line.indexOf('🔔 혜성 의심 후보 발견!') >= 0 && E.discoveryBanner.hidden === false && E.discoveryBanner.textContent.indexOf('혜성 의심 후보 발견!') >= 0, line + ' / ' + E.discoveryBanner.textContent);
  __nextScore = 65;
  __fileRev = 1;
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  const line2 = await waitLine('C2', ['확실 후보 0개']);
  check('no AudioContext: new-photo analysis completes safely', line2.indexOf('분석 완료') >= 0 && line2.indexOf('확실 후보 0개') >= 0, line2);
  check('no AudioContext: photo chime line notes new photo arrival', E.photoChimeLine.textContent.indexOf('새 사진 도착') >= 0 && E.photoChimeLine.textContent.indexOf('C2') >= 0, E.photoChimeLine.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('discovery chime no-audio test failed');
})();
"""


def run_once(html: str, with_audio: bool):
    page_mode = "mini" if "api/analyze" in html else "site"
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found in index.html")
    src = scripts[-1]
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{page_mode}';")
    ctx.eval(PRELUDE)
    if with_audio:
        ctx.eval(AUDIO_PRELUDE)
    ctx.eval(src)
    ctx.eval(EPILOGUE_AUDIO if with_audio else EPILOGUE_NOAUDIO)
    err = None
    for _ in range(400000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:
            err = str(e)
            break
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    return results, err


def main() -> int:
    html = PAGE.read_text(encoding="utf-8")
    all_results = []
    errors = []
    for with_audio in (True, False):
        results, err = run_once(html, with_audio)
        all_results.extend(results)
        if err:
            errors.append(err)
    for r in all_results:
        print(r)
    failed = [r for r in all_results if not r.startswith("PASS")]
    print(f"{len(all_results) - len(failed)}/{len(all_results)} checks passed")
    for e in errors:
        print("runtime error:", e, file=sys.stderr)
    return 1 if failed or not all_results or errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
