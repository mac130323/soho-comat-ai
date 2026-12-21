#!/usr/bin/env python3
"""Deterministic test for the expandable 약한 후보 (<70점) toggle in index.html.

Runs the page's inline script in QuickJS with a DOM / Canvas / fetch / Web Audio mock
and checks, for both the GitHub Pages PWA and the Pickle mini-app page:
  - weak candidates start collapsed and the toggle is a real <button> (aria-expanded=false,
    label "약한 후보 N개 보기 ▾", list hidden)
  - tapping it expands the weak list (label "약한 후보 N개 접기 ▴", aria-expanded=true, list
    visible, weak badge / score / speed / comet family / 1024 coords) and draws the weak
    candidates on that panel's blink canvas; tapping again collapses it
  - manual, C2 auto and C3 auto each own independent weak toggles
  - the expanded state is preserved per panel across auto-mode re-renders
  - discovery chime + discovery banner fire ONLY for confirmed >=70 candidates; weak-only
    auto analyses on new photos ring ONLY the v15 2-note new-photo chime (never the discovery
    chime or banner), and manual analysis never rings/chimes either
  - the .weak-toggle CSS keeps a 44px touch target
  - the weak payload keeps pts_512 (blink-compatible coords) and is capped at 10

Usage: python3 tests/weak_toggle_harness.py [path/to/index.html]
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
    attrs: {},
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
    setAttribute(k, v) { this.attrs[k] = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attrs, k) ? this.attrs[k] : null; },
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
      const render = (c) => `<${String(c.tagName).toLowerCase()} class="${c.className || ''}">${c._innerHTML || ''}${(c.children || []).map(render).join('')}</${String(c.tagName).toLowerCase()}>`;
      return this._innerHTML + this.children.map(render).join('');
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
els.discoveryBanner.hidden = true;
els.discoverySoundToggle.checked = true;
els.newPhotoSoundToggle.checked = true; // v15: <input id="newPhotoSoundToggle" ... checked>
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

function makeWeak(cam, score, i) {
  const dx = i * 3;
  return {
    score: score, speed_px_hr: 40 + i, cos_sun: 0.8 - i * 0.1,
    predicted_group: i === 0 ? 'Kreutz' : 'Marsden',
    morphology: { comet_likeness: 0.42 - i * 0.05 },
    pts_512: [[30 + dx, 40], [34 + dx, 44], [38 + dx, 48]],
    pts_orig: [[60 + dx * 2, 80], [68 + dx * 2, 88], [76 + dx * 2, 96]],
    pts_1024: [[60 + dx * 2, 80], [68 + dx * 2, 88], [76 + dx * 2, 96]],
  };
}
function makeResult(cam, manual) {
  const score = __nextScore !== null ? __nextScore : (cam === 'C2' ? 91.1 : 88.8);
  const conf = {
    score: score, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
    pts_512: [[10, 10], [20, 20], [30, 30]],
    pts_orig: [[20, 20], [40, 40], [60, 60]],
    pts_1024: [[40, 40], [80, 80], [120, 120]],
    known_match: null, predicted_group: cam === 'C2' ? 'Kreutz-C2' : 'Meyer-C3',
    group_similarity: 0.9, morphology: { comet_likeness: 0.8 },
  };
  const weak = score < 70
    ? [makeWeak(cam, score, 0), makeWeak(cam, 55.5, 1)]
    : [makeWeak(cam, 55.5, 0), makeWeak(cam, 51.2, 1)];
  return {
    ok: true,
    candidates: score >= 70 ? [conf] : [],
    bg_stars: [{ pts_512: [[1, 1], [2, 2], [3, 3]] }, { pts_512: [[4, 4], [5, 5], [6, 6]] }],
    weak_candidates: weak,
    weak_count: weak.length,
    rejected_speed_count: 3, candidate_cutoff: 70, reports_checked: 80,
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
      start(t) { __audio.starts++; __audio.oscs.push({ type: osc.type, freq: freqEvents[0], start: t }); },
      stop() { __audio.stops++; }
    };
    return osc;
  }
}
globalThis.AudioContext = MockAudioContext;
"""

EPILOGUE = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const A = __audio;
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
  function walk(node, fn) {
    if (!node) return;
    fn(node);
    (node.children || []).forEach((c) => walk(c, fn));
  }
  function findByClass(root, cls) {
    const found = [];
    walk(root, (n) => {
      const parts = String(n.className || '').split(/\s+/);
      if (parts.indexOf(cls) >= 0) found.push(n);
    });
    return found;
  }
  function weakParts(root) {
    return {
      btn: findByClass(root, 'weak-toggle')[0] || null,
      list: findByClass(root, 'weak-list')[0] || null,
      box: findByClass(root, 'weak-box')[0] || null,
    };
  }
  const has = (s, sub) => s.indexOf(sub) >= 0;

  // 0. clean start: no weak toggle anywhere, banner hidden
  check('initial: no weak toggles before analysis', findByClass(E.candList, 'weak-toggle').length === 0 && findByClass(E.autoCandListC2, 'weak-toggle').length === 0 && findByClass(E.autoCandListC3, 'weak-toggle').length === 0);
  check('initial: discovery banner hidden', E.discoveryBanner.hidden === true);

  // 1. MANUAL VIEW: expand / collapse weak toggle
  const fake = { width: 1024, height: 1024 };
  applyLoadedImage(fake, 0, 'manual_f0.png');
  applyLoadedImage(fake, 1, 'manual_f1.png');
  applyLoadedImage(fake, 2, 'manual_f2.png');
  await runAnalysis();
  await pump(10);
  check('manual: confirmed + weak box rendered', has(E.candList.innerHTML, '91.1') && findByClass(E.candList, 'weak-toggle').length === 1);
  let m = weakParts(E.candList);
  check('manual: weak toggle is a collapsed <button> with aria-expanded=false', m.btn && m.btn.tagName === 'BUTTON' && m.list && m.list.hidden === true && m.btn.getAttribute('aria-expanded') === 'false');
  check('manual: collapsed label is "약한 후보 2개 보기 ▾"', m.btn && m.btn.textContent === '약한 후보 2개 보기 ▾', m.btn && m.btn.textContent);
  check('manual: weak list has score/family/speed/coords/weak badge',
    has(m.list.innerHTML, '55.5') && has(m.list.innerHTML, '51.2') && has(m.list.innerHTML, 'Kreutz') &&
    has(m.list.innerHTML, '약한 후보') && has(m.list.innerHTML, '속도') && has(m.list.innerHTML, '(60,80)') && has(m.list.innerHTML, '형태 유사도'),
    m.list.innerHTML.slice(0, 200));
  check('manual: weak candidates do NOT chime or show banner', A.oscs.length === 0 && E.discoveryBanner.hidden === true);
  const mArcsBefore = E.blinkCanvas._ctxCalls.arc;
  m.btn.dispatch('click');
  check('manual: tap expands (list visible, 접기 ▴, aria-expanded=true, open class)',
    m.list.hidden === false && m.btn.getAttribute('aria-expanded') === 'true' && m.btn.textContent === '약한 후보 2개 접기 ▴' && m.btn.classList.contains('open') && m.box.classList.contains('open'),
    m.btn.textContent);
  check('manual: expanded weak candidates drawn on blink canvas', E.blinkCanvas._ctxCalls.arc >= mArcsBefore + 2, 'arcs ' + mArcsBefore + ' -> ' + E.blinkCanvas._ctxCalls.arc);
  m.btn.dispatch('click');
  check('manual: second tap collapses again', m.list.hidden === true && m.btn.getAttribute('aria-expanded') === 'false' && m.btn.textContent === '약한 후보 2개 보기 ▾');

  // 2. C2 AUTO VIEW: independent toggle + chime/banner for confirmed >=70 only
  setToggle('autoC2', true);
  let line = await waitLine('C2', ['분석 완료']);
  check('C2 auto finished with confirmed discovery', has(line, '분석 완료') && has(line, '혜성 의심 후보 발견!') && has(line, '확실 후보 1개'), line);
  check('C2 confirmed >=70 rings chime exactly once', A.oscs.length === 8, 'oscs=' + A.oscs.length);
  const bannerAfterC2 = E.discoveryBanner.textContent;
  check('C2 discovery banner names confirmed count and score only (not weak)',
    E.discoveryBanner.hidden === false && has(bannerAfterC2, '확실 후보 1개') && has(bannerAfterC2, '91.1') && !has(bannerAfterC2, '55.5') && !has(bannerAfterC2, '51.2'), bannerAfterC2);
  let c2 = weakParts(E.autoCandListC2);
  check('C2 auto: weak toggle present, collapsed, label 보기 ▾', c2.btn && c2.list && c2.btn.textContent === '약한 후보 2개 보기 ▾' && c2.list.hidden === true && c2.btn.getAttribute('aria-expanded') === 'false');
  check('C2 auto: C3 panel still has no weak toggle', findByClass(E.autoCandListC3, 'weak-toggle').length === 0);
  const c2ArcsBefore = E.autoCanvasC2._ctxCalls.arc;
  c2.btn.dispatch('click');
  check('C2 auto: tap expands its own weak list (접기 ▴)', c2.list.hidden === false && c2.btn.textContent === '약한 후보 2개 접기 ▴' && c2.btn.getAttribute('aria-expanded') === 'true');
  check('C2 auto: expanded weak candidates drawn on C2 mini blink canvas', E.autoCanvasC2._ctxCalls.arc >= c2ArcsBefore + 2, 'arcs ' + c2ArcsBefore + ' -> ' + E.autoCanvasC2._ctxCalls.arc);
  check('C2 expand leaves manual weak toggle collapsed', m.list.hidden === true && m.btn.textContent === '약한 후보 2개 보기 ▾');

  // 3. C3 AUTO VIEW: own toggle, confirmed discovery chimes once
  setToggle('autoC3', true);
  line = await waitLine('C3', ['분석 완료']);
  check('C3 auto finished with confirmed discovery', has(line, '분석 완료') && has(line, '혜성 의심 후보 발견!') && has(line, '확실 후보 1개'), line);
  check('C3 confirmed >=70 rings chime exactly once more', A.oscs.length === 16, 'oscs=' + A.oscs.length);
  check('C3 discovery banner names C3 and 88.8', has(E.discoveryBanner.textContent, 'C3') && has(E.discoveryBanner.textContent, '88.8'), E.discoveryBanner.textContent);
  const c3 = weakParts(E.autoCandListC3);
  check('C3 auto: weak toggle present and collapsed by default', c3.btn && c3.list && c3.btn.textContent === '약한 후보 2개 보기 ▾' && c3.list.hidden === true && c3.btn.getAttribute('aria-expanded') === 'false');
  c3.btn.dispatch('click');
  check('C3 auto: tap expands independently from C2', c3.list.hidden === false && c3.btn.textContent === '약한 후보 2개 접기 ▴' && c2.list.hidden === false && c3.box !== c2.box);
  c3.btn.dispatch('click');
  c2.btn.dispatch('click');
  check('C3 and C2 auto: both collapse back', c3.list.hidden === true && c2.list.hidden === true && c3.btn.textContent === '약한 후보 2개 보기 ▾' && c2.btn.textContent === '약한 후보 2개 보기 ▾');

  // 4. WEAK-ONLY auto result (<70): v15 rings ONLY the 2-note new-photo chime, no discovery chime, no new banner
  setToggle('autoC2', false);
  setToggle('autoC3', false);
  const oscBeforeWeak = A.oscs.length; // 16
  const bannerBeforeWeak = E.discoveryBanner.textContent;
  __nextScore = 64.2;
  __fileRev = 1;
  setToggle('autoC2', true);
  line = await waitLine('C2', ['확실 후보 0개']);
  check('C2 weak-only auto result shows 0 confirmed, no discovery alert', has(line, '분석 완료') && has(line, '확실 후보 0개') && !has(line, '혜성 의심 후보 발견!'), line);
  check('C2 weak-only result rings ONLY the 2-note new-photo chime (no discovery chime)', A.oscs.length === oscBeforeWeak + 2, 'oscs=' + A.oscs.length);
  const weakPhotoFreqs = A.oscs.slice(oscBeforeWeak).map((o) => o.freq);
  check('C2 weak-only new-photo chime is G5 -> B5 (2 oscillators)', weakPhotoFreqs.length === 2 && weakPhotoFreqs[0] === 783.99 && weakPhotoFreqs[1] === 987.77, JSON.stringify(weakPhotoFreqs));
  check('C2 weak-only result does NOT fire a new discovery banner', E.discoveryBanner.textContent === bannerBeforeWeak && !has(E.discoveryBanner.textContent, '64.2'), E.discoveryBanner.textContent);
  const c2w = weakParts(E.autoCandListC2);
  check('C2 weak-only panel shows 미발견 + collapsed weak toggle', has(E.autoCandListC2.innerHTML, '미발견') && c2w.btn && c2w.list && c2w.btn.textContent === '약한 후보 2개 보기 ▾' && c2w.list.hidden === true);
  c2w.btn.dispatch('click');
  check('C2 weak-only list expands with the 64.2 weak candidate', c2w.list.hidden === false && has(c2w.list.innerHTML, '64.2') && has(c2w.list.innerHTML, '약한 후보') && c2w.btn.textContent === '약한 후보 2개 접기 ▴');

  // 5. Expanded state preserved across an auto-mode re-render of the same panel
  __nextScore = 91.1;
  __fileRev = 2;
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  line = await waitLine('C2', ['분석 완료']);
  check('C2 new confirmed files ring chime once more (discovery chime only, +8)', A.oscs.length === oscBeforeWeak + 10, 'oscs=' + A.oscs.length);
  const c2r = weakParts(E.autoCandListC2);
  check('C2 expanded weak state preserved across auto re-render', c2r.btn && c2r.list && c2r.list.hidden === false && c2r.btn.textContent === '약한 후보 2개 접기 ▴' && c2r.btn.getAttribute('aria-expanded') === 'true');

  // 6. C3 weak-only too
  setToggle('autoC3', true);
  __nextScore = 61.3;
  __fileRev = 1;
  setToggle('autoC3', false);
  setToggle('autoC3', true);
  line = await waitLine('C3', ['확실 후보 0개']);
  check('C3 weak-only result rings only the 2-note new-photo chime (no discovery chime or new banner)', has(line, '확실 후보 0개') && !has(line, '혜성 의심 후보 발견!') && A.oscs.length === oscBeforeWeak + 12 && A.oscs[oscBeforeWeak + 11].freq === 987.77 && E.discoveryBanner.textContent.indexOf('61.3') < 0, line + ' / ' + E.discoveryBanner.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('weak toggle test failed');
})();
"""


def run_once(html: str):
    page_mode = "mini" if "api/analyze" in html else "site"
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found in index.html")
    src = scripts[-1]
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{page_mode}';")
    ctx.eval(PRELUDE)
    ctx.eval(src)
    ctx.eval(EPILOGUE)
    err = None
    for _ in range(500000):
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
    results, err = run_once(html)

    # static checks: 44px touch target for the toggle + weak payload includes pts_512 & cap 10
    css_ok = re.search(r"\.weak-toggle\s*\{[^}]*\bmin-height:\s*44px", html) is not None
    results.append(("PASS " if css_ok else "FAIL ") + ".weak-toggle CSS has min-height: 44px touch target")

    engine_path = ROOT / "engine.js"
    cap_ok = True
    if PAGE.resolve() == (ROOT / "index.html").resolve():
        eng = engine_path.read_text(encoding="utf-8")
        cap_ok = re.search(r"MAX_WEAK\s*=\s*10\b", eng) is not None and "pts_512: wc.pts_512" in eng
        results.append(("PASS " if cap_ok else "FAIL ") + "engine.js returns up to 10 weak candidates with pts_512")
        try:
            fix = json.loads((ROOT / "tests" / "fixtures" / "C2_python_result.json").read_text(encoding="utf-8"))
            weak_fix = fix.get("weak_candidates") or []
            fix_ok = len(weak_fix) <= 10 and all("pts_512" in w and len(w["pts_512"]) == 3 for w in weak_fix)
            results.append(("PASS " if fix_ok else "FAIL ") + "backend fixture weak_candidates carry 512 blink coords")
            cap_ok = cap_ok and fix_ok
        except Exception as e:
            results.append("FAIL backend fixture weak_candidates check :: " + str(e))
            cap_ok = False

    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if err:
        print("runtime error:", err, file=sys.stderr)
    return 1 if failed or not results or err else 0


if __name__ == "__main__":
    raise SystemExit(main())
