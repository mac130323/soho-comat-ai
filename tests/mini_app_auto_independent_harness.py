#!/usr/bin/env python3
"""Same independent C2/C3 auto-panel logic test, run against the Pickle mini-app page.

The mini-app page loads images through its backend endpoints instead of NASA relays, so this
harness mocks api/latest, api/latest_image (via the Image mock) and api/analyze.
Usage: python3 tests/mini_app_auto_independent_harness.py [path/to/mini-app/index.html]
"""
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_PAGE = ROOT.parents[1] / "mini-apps" / "soho-comet-ai" / "index.html"
PAGE = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PAGE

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

const ids = ['linkC2','linkC3','analyzeBtn','viewerPanel','resultPanel','blinkCanvas','framePill','frameSelect','playToggle','candList','statusSummary','reportsCheckedTxt','recentReportsList','learnedBadge','camGroup','slot0','slot1','slot2','multiInput','autoWarning','autoC2','autoC3','wakeLockToggle','autoLineC2','autoLineC3','wakeLine','autoPanelC2','autoPanelC3','autoViewerC2','autoViewerC3','autoCanvasC2','autoCanvasC3','autoFramePillC2','autoFramePillC3','autoFrameSelectC2','autoFrameSelectC3','autoPlayC2','autoPlayC3','autoFilesC2','autoFilesC3','autoBadgeC2','autoBadgeC3','autoSummaryC2','autoSummaryC3','autoMetaC2','autoMetaC3','autoCandListC2','autoCandListC3','refreshReportsBtn','autoCCOR1','autoCCOR2','autoCOR2A','autoHI1A','autoLineCCOR1','autoLineCCOR2','autoLineCOR2A','autoLineHI1A','linkCCOR1','linkCCOR2','linkCOR2A','linkHI1A','autoPanelCCOR1','autoViewerCCOR1','autoCanvasCCOR1','autoFramePillCCOR1','autoFrameSelectCCOR1','autoPlayCCOR1','autoFilesCCOR1','autoBadgeCCOR1','autoSummaryCCOR1','autoMetaCCOR1','autoCandListCCOR1','autoPanelCCOR2','autoViewerCCOR2','autoCanvasCCOR2','autoFramePillCCOR2','autoFrameSelectCCOR2','autoPlayCCOR2','autoFilesCCOR2','autoBadgeCCOR2','autoSummaryCCOR2','autoMetaCCOR2','autoCandListCCOR2','autoPanelCOR2A','autoViewerCOR2A','autoCanvasCOR2A','autoFramePillCOR2A','autoFrameSelectCOR2A','autoPlayCOR2A','autoFilesCOR2A','autoBadgeCOR2A','autoSummaryCOR2A','autoMetaCOR2A','autoCandListCOR2A','autoPanelHI1A','autoViewerHI1A','autoCanvasHI1A','autoFramePillHI1A','autoFrameSelectHI1A','autoPlayHI1A','autoFilesHI1A','autoBadgeHI1A','autoSummaryHI1A','autoMetaHI1A','autoCandListHI1A'];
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
globalThis.Image = class {
  constructor() { this.width = 512; this.height = 512; this.onload = null; this.onerror = null; }
  set src(v) { this._src = v; Promise.resolve().then(() => { if (this.onload) this.onload(); }); }
  get src() { return this._src; }
};
Object.defineProperty(globalThis, 'navigator', { value: {}, configurable: true });

function jsonRes(obj) { return { ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj) }; }
globalThis.__analyzeCalls = [];
globalThis.__manualNext = false;
function makeResult(cam, manual) {
  const scoreMap = { C2: 91.1, C3: 88.8, CCOR1: 92.2, CCOR2: 87.7, COR2A: 85.5, HI1A: 84.4 };
  const grpMap = { C2: 'Kreutz-C2', C3: 'Meyer-C3', CCOR1: 'Kreutz-CCOR1', CCOR2: 'Kreutz-CCOR2', COR2A: 'Kreutz-COR2A', HI1A: 'Kreutz-HI1A' };
  const score = manual ? 77.7 : (scoreMap[cam] || 80.0);
  const grp = manual ? 'MANUAL-ONLY' : (grpMap[cam] || 'Group-x');
  return {
    ok: true,
    camera: cam,
    candidates: [{
      score: score, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
      pts_512: [[10, 10], [20, 20], [30, 30]],
      pts_orig: [[20, 20], [40, 40], [60, 60]],
      pts_1024: [[40, 40], [80, 80], [120, 120]],
      known_match: null, predicted_group: grp, group_similarity: 0.9,
      morphology: { comet_likeness: 0.8 },
    }],
    bg_stars: [{ pts_512: [[1, 1], [2, 2], [3, 3]] }, { pts_512: [[4, 4], [5, 5], [6, 6]] }],
    weak_candidates: [{ score: 55.5, speed_px_hr: 40, cos_sun: 0.8, predicted_group: 'weak-' + cam, pts_1024: [[1, 2], [3, 4], [5, 6]] }],
    weak_count: 1, rejected_speed_count: 3, candidate_cutoff: 70, reports_checked: 80,
    known_reports_for_camera: (cam === 'C2' || cam === 'C3') ? 40 : 0,
    learned_count: 4409, model_info: { years_covered: '2000~2026' },
  };
}
globalThis.fetch = function (url, opts) {
  url = String(url);
  if (url.indexOf('api/latest?cam=c2') === 0) {
    const names = ['20261221_1000_c2_1024.jpg', '20261221_1012_c2_1024.jpg', '20261221_1024_c2_1024.jpg'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'C2', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=c2&name=' + n })) }));
  }
  if (url.indexOf('api/latest?cam=c3') === 0) {
    const names = ['20261221_1006_c3_1024.jpg', '20261221_1018_c3_1024.jpg', '20261221_1030_c3_1024.jpg'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'C3', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=c3&name=' + n })) }));
  }
  if (url.indexOf('api/latest?cam=ccor1') === 0) {
    const names = ['20261221_0230_ccor1_1024by960.jpg', '20261221_0245_ccor1_1024by960.jpg', '20261221_0300_ccor1_1024by960.jpg'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'CCOR1', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=ccor1&name=' + n, orig_w: 1204, orig_h: 1205 })) }));
  }
  if (url.indexOf('api/latest?cam=ccor2') === 0) {
    const names = ['20261221_0215_ccor2_1024by960.jpg', '20261221_0230_ccor2_1024by960.jpg', '20261221_0245_ccor2_1024by960.jpg'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'CCOR2', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=ccor2&name=' + n, orig_w: 1204, orig_h: 1205 })) }));
  }
  if (url.indexOf('api/latest?cam=cor2a') === 0) {
    const names = ['20261218_232330_dbc2A.png', '20261218_233830_dbc2A.png', '20261218_235330_dbc2A.png'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'COR2A', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=cor2a&name=' + n, orig_w: 1024, orig_h: 1024 })) }));
  }
  if (url.indexOf('api/latest?cam=hi1a') === 0) {
    const names = ['20261218_220831_tbh1A.png', '20261218_224831_tbh1A.png', '20261218_232831_tbh1A.png'];
    return Promise.resolve(jsonRes({ ok: true, camera: 'HI1A', latest_key: names.join('|'), files: names.map((n) => ({ name: n, image: 'api/latest_image?cam=hi1a&name=' + n, orig_w: 1024, orig_h: 1024 })) }));
  }
  if (url.indexOf('api/latest_image') === 0) return Promise.resolve({ ok: true, status: 200, json: async () => ({}), text: async () => '' });
  if (url.indexOf('api/analyze') === 0) {
    const body = JSON.parse(opts.body);
    const manual = __manualNext;
    __manualNext = false;
    __analyzeCalls.push({ cam: body.camera, orig_size: body.orig_size, gap_min: body.gap_min, manual: manual, images: body.images.length });
    return Promise.resolve(jsonRes(makeResult(body.camera, manual)));
  }
  if (url.indexOf('api/reports') === 0) return Promise.resolve(jsonRes({ reports: [] }));
  return Promise.resolve({ ok: false, status: 404, json: async () => ({}), text: async () => '' });
};
"""

EPILOGUE = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 30); i++) await Promise.resolve(); }

  check('initial warning hidden', E.autoWarning.hidden === true);
  check('initial both panels placeholder', E.autoCandListC2.innerHTML === '' && E.autoCandListC3.innerHTML === '');
  // v15: 📸 new-photo chime toggle/status defaults + functions exist
  check('v15 new-photo sound toggle default ON (mini)', E.newPhotoSoundToggle.checked === true);
  check('v15 photo chime status line shows 켜짐 (mini)', E.photoChimeLine.textContent.indexOf('📸 새 사진 알림음: 켜짐') >= 0 && E.photoChimeLine.textContent.indexOf('딩동') >= 0, E.photoChimeLine.textContent);
  check('v15 new-photo chime functions exist (mini)', typeof playNewPhotoChime === 'function' && typeof announceNewPhoto === 'function' && typeof unlockDiscoveryAudio === 'function');

  setToggle('autoC2', true);
  setToggle('autoC3', true);
  check('simultaneous ON shows warning banner', E.autoWarning.hidden === false);
  for (let i = 0; i < 400; i++) {
    const d2 = E.autoLineC2.textContent.indexOf('분석 완료') >= 0;
    const d3 = E.autoLineC3.textContent.indexOf('분석 완료') >= 0;
    if (d2 && d3) break;
    await Promise.resolve();
  }
  const line2 = E.autoLineC2.textContent;
  const line3 = E.autoLineC3.textContent;
  check('C2 auto finished', line2.indexOf('분석 완료') >= 0, line2);
  check('C3 auto finished', line3.indexOf('분석 완료') >= 0, line3);

  const f2 = E.autoFilesC2.innerHTML;
  const f3 = E.autoFilesC3.innerHTML;
  check('C2 panel lists C2 latest 3 files/times', f2.indexOf('20261221_1024_c2_1024.jpg') >= 0 && f2.indexOf('10:24 UTC') >= 0 && f2.indexOf('19:24 KST') >= 0, f2);
  check('C3 panel lists C3 latest 3 files/times', f3.indexOf('20261221_1030_c3_1024.jpg') >= 0 && f3.indexOf('10:30 UTC') >= 0 && f3.indexOf('19:30 KST') >= 0, f3);
  check('C2 files do not contain C3 files and vice versa', f2.indexOf('_c3_') < 0 && f3.indexOf('_c2_') < 0);

  const c2 = E.autoCandListC2.innerHTML;
  const c3 = E.autoCandListC3.innerHTML;
  check('C2 panel shows only its own candidate (91.1)', c2.indexOf('91.1') >= 0 && c2.indexOf('88.8') < 0 && c2.indexOf('Kreutz-C2') >= 0, c2.slice(0, 160));
  check('C3 panel shows only its own candidate (88.8)', c3.indexOf('88.8') >= 0 && c3.indexOf('91.1') < 0 && c3.indexOf('Meyer-C3') >= 0, c3.slice(0, 160));
  check('C2 panel summary independent (70점+ / 배경별 / weak)',
    E.autoSummaryC2.textContent.indexOf('확실 후보 1개 (70점+)') >= 0 &&
    E.autoSummaryC2.textContent.indexOf('배경별 2개') >= 0 &&
    E.autoSummaryC2.textContent.indexOf('약한 후보 1개 숨김') >= 0, E.autoSummaryC2.textContent);
  check('C3 panel summary independent (70점+ / 배경별 / weak)',
    E.autoSummaryC3.textContent.indexOf('확실 후보 1개 (70점+)') >= 0 &&
    E.autoSummaryC3.textContent.indexOf('배경별 2개') >= 0 &&
    E.autoSummaryC3.textContent.indexOf('약한 후보 1개 숨김') >= 0, E.autoSummaryC3.textContent);
  check('weak candidates are in a toggle box per panel', c2.indexOf('weak-toggle') >= 0 && c3.indexOf('weak-toggle') >= 0 && c2.indexOf('55.5') >= 0 && c3.indexOf('55.5') >= 0);
  check('coordinate box labels each camera independently (512 api image)', c2.indexOf('[C2 512×512') >= 0 && c2.indexOf('[C3 ') < 0 && c3.indexOf('[C3 512×512') >= 0 && c3.indexOf('[C2 ') < 0);

  check('C2 mini blink viewer visible and drawn', E.autoViewerC2.hidden === false && E.autoCanvasC2._ctxCalls.drawImage > 0 && E.autoFramePillC2.textContent === 'Frame 1 / 3');
  check('C3 mini blink viewer visible and drawn', E.autoViewerC3.hidden === false && E.autoCanvasC3._ctxCalls.drawImage > 0 && E.autoFramePillC3.textContent === 'Frame 1 / 3');
  check('badges show live for both', E.autoBadgeC2.classList.contains('live') && E.autoBadgeC3.classList.contains('live'));
  check('manual panels stay hidden after both auto runs', !E.viewerPanel.classList.contains('show') && !E.resultPanel.classList.contains('show') && E.candList.innerHTML === '');
  check('manual slots were not filled by auto runs', !E.slot0.classList.contains('filled') && !E.slot1.classList.contains('filled') && !E.slot2.classList.contains('filled'));
  check('api/analyze called once per camera', __analyzeCalls.length === 2 && __analyzeCalls[0].cam === 'C2' && __analyzeCalls[1].cam === 'C3', JSON.stringify(__analyzeCalls));

  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 200; i++) {
    if (E.autoLineC2.textContent.indexOf('변화 없음') >= 0) break;
    await Promise.resolve();
  }
  check('same 3 files skips re-analysis', E.autoLineC2.textContent.indexOf('변화 없음') >= 0 && __analyzeCalls.length === 2, E.autoLineC2.textContent);
  check('C2 panel keeps its result after skip', E.autoCandListC2.innerHTML === c2 && E.autoFilesC2.innerHTML === f2);
  check('C3 panel untouched by C2 recheck', E.autoCandListC3.innerHTML === c3 && E.autoFilesC3.innerHTML === f3);

  const fake = { width: 1024, height: 1024 };
  applyLoadedImage(fake, 0, 'manual_f0.png');
  applyLoadedImage(fake, 1, 'manual_f1.png');
  applyLoadedImage(fake, 2, 'manual_f2.png');
  check('manual slots filled + analyze button enabled', E.slot0.classList.contains('filled') && E.analyzeBtn.disabled === false);
  __manualNext = true;
  await runAnalysis();
  await pump(10);
  const mlist = E.candList.innerHTML;
  check('manual result rendered in manual result panel only', E.viewerPanel.classList.contains('show') && E.resultPanel.classList.contains('show') && mlist.indexOf('77.7') >= 0 && mlist.indexOf('MANUAL-ONLY') >= 0 && mlist.indexOf('[C2 1024×1024') >= 0, mlist.slice(0, 160));
  check('manual analysis did not overwrite C2 auto panel', E.autoCandListC2.innerHTML === c2 && E.autoFilesC2.innerHTML === f2 && E.autoSummaryC2.textContent.indexOf('확실 후보 1개 (70점+)') >= 0);
  check('manual analysis did not overwrite C3 auto panel', E.autoCandListC3.innerHTML === c3 && E.autoFilesC3.innerHTML === f3 && E.autoSummaryC3.textContent.indexOf('확실 후보 1개 (70점+)') >= 0);

  setToggle('autoC3', false);
  check('warning hides when only one is ON', E.autoWarning.hidden === true);

  // v13: CCOR-1 / CCOR-2 / STEREO-A COR2 / HI1 through the mini-app backend
  check('camera selector offers 6 cameras', E.camGroup.querySelectorAll('.seg-btn').length === 6, String(E.camGroup.querySelectorAll('.seg-btn').length));
  setToggle('autoCCOR1', true);
  for (let i = 0; i < 400; i++) { if (E.autoLineCCOR1.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('CCOR1 auto finished (mini)', E.autoLineCCOR1.textContent.indexOf('분석 완료') >= 0, E.autoLineCCOR1.textContent);
  check('CCOR1 panel lists its backend files + score 92.2', E.autoFilesCCOR1.innerHTML.indexOf('20261221_0300_ccor1_1024by960.jpg') >= 0 && E.autoCandListCCOR1.innerHTML.indexOf('92.2') >= 0 && E.autoCandListCCOR1.innerHTML.indexOf('87.7') < 0);
  check('CCOR1 coordinates use backend orig 1204x1205', E.autoCandListCCOR1.innerHTML.indexOf('[CCOR1 1204×1205') >= 0, E.autoCandListCCOR1.innerHTML.slice(0, 160));
  const acall1 = __analyzeCalls.filter((c) => c.cam === 'CCOR1')[0];
  check('CCOR1 analyze call sends orig_size 1204 + gap_min 15', !!acall1 && acall1.orig_size === 1204 && acall1.gap_min === 15, JSON.stringify(acall1));
  setToggle('autoCCOR2', true);
  for (let i = 0; i < 400; i++) { if (E.autoLineCCOR2.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('CCOR2 panel lists its backend files + score 87.7', E.autoFilesCCOR2.innerHTML.indexOf('20261221_0245_ccor2_1024by960.jpg') >= 0 && E.autoCandListCCOR2.innerHTML.indexOf('87.7') >= 0);
  check('2+ cameras ON shows the warning banner (v13)', E.autoWarning.hidden === false);
  setToggle('autoCOR2A', true);
  for (let i = 0; i < 400; i++) { if (E.autoLineCOR2A.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('COR2A auto finished (mini)', E.autoLineCOR2A.textContent.indexOf('분석 완료') >= 0 && E.autoFilesCOR2A.innerHTML.indexOf('20261218_235330_dbc2A.png') >= 0 && E.autoCandListCOR2A.innerHTML.indexOf('85.5') >= 0, E.autoLineCOR2A.textContent);
  const acall2 = __analyzeCalls.filter((c) => c.cam === 'COR2A')[0];
  check('COR2A analyze call sends orig_size 1024 + gap_min 15', !!acall2 && acall2.orig_size === 1024 && acall2.gap_min === 15, JSON.stringify(acall2));
  setToggle('autoHI1A', true);
  for (let i = 0; i < 400; i++) { if (E.autoLineHI1A.textContent.indexOf('분석 완료') >= 0) break; await Promise.resolve(); }
  check('HI1A auto finished (mini)', E.autoLineHI1A.textContent.indexOf('분석 완료') >= 0 && E.autoFilesHI1A.innerHTML.indexOf('20261218_232831_tbh1A.png') >= 0 && E.autoCandListHI1A.innerHTML.indexOf('84.4') >= 0, E.autoLineHI1A.textContent);
  const acall3 = __analyzeCalls.filter((c) => c.cam === 'HI1A')[0];
  check('HI1A analyze call sends orig_size 1024 + gap_min 40', !!acall3 && acall3.orig_size === 1024 && acall3.gap_min === 40, JSON.stringify(acall3));
  // v15: every camera here had a confirmed >=70 candidate -> discovery chime branch only,
  // so the new-photo chime line must never have been triggered.
  check('v15 confirmed auto runs (all 6 cameras, mini) never fire the new-photo chime line', E.photoChimeLine.textContent.indexOf('새 사진 도착') < 0, E.photoChimeLine.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('mini-app auto independent smoke test failed');
})();
"""


def main() -> int:
    html = PAGE.read_text(encoding="utf-8")
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        print("inline script not found in index.html", file=sys.stderr)
        return 1
    src = scripts[-1]
    ctx = Context()
    try:
        ctx.eval(PRELUDE)
        ctx.eval(src)
        ctx.eval(EPILOGUE)
    except Exception as e:
        print("eval error:", e, file=sys.stderr)
        return 1
    err = None
    for _ in range(200000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:
            err = str(e)
            break
    import json
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if err:
        print("runtime error:", err, file=sys.stderr)
    return 1 if failed or not results or err else 0


if __name__ == "__main__":
    raise SystemExit(main())
