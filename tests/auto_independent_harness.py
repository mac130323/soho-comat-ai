#!/usr/bin/env python3
"""Deterministic logic test for the independent C2/C3 auto-mode result panels in index.html.

Runs the page's inline script in QuickJS with a minimal DOM / Canvas / fetch mock, switches
BOTH C2 and C3 auto modes ON, and checks that:
  - each camera keeps its own files, summary, candidates and mini blink view
  - C2's result is never overwritten by C3 (or vice versa)
  - the manual upload/analysis view is untouched by auto runs and vice versa
  - the same-3-files skip still works
  - the simultaneous-ON warning banner is driven by both switches
"""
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

const ids = ['linkC2','linkC3','analyzeBtn','viewerPanel','resultPanel','blinkCanvas','framePill','frameSelect','playToggle','candList','statusSummary','reportsCheckedTxt','recentReportsList','learnedBadge','learnedDetail','camGroup','slot0','slot1','slot2','multiInput','autoWarning','autoC2','autoC3','wakeLockToggle','autoLineC2','autoLineC3','wakeLine','autoPanelC2','autoPanelC3','autoViewerC2','autoViewerC3','autoCanvasC2','autoCanvasC3','autoFramePillC2','autoFramePillC3','autoFrameSelectC2','autoFrameSelectC3','autoPlayC2','autoPlayC3','autoFilesC2','autoFilesC3','autoBadgeC2','autoBadgeC3','autoSummaryC2','autoSummaryC3','autoMetaC2','autoMetaC3','autoCandListC2','autoCandListC3','refreshReportsBtn'];
const els = {};
function reg(id, tag) { const e = makeEl(tag || 'div', id); els[id] = e; return e; }
ids.forEach((id) => {
  if (id === 'blinkCanvas' || id === 'autoCanvasC2' || id === 'autoCanvasC3') reg(id, 'canvas');
  else reg(id, 'div');
});
['frameSelect', 'autoFrameSelectC2', 'autoFrameSelectC3'].forEach((id) => {
  for (let f = 0; f < 3; f++) {
    const b = makeEl('button');
    b.className = 'seg-btn' + (f === 0 ? ' active' : '');
    b.dataset.f = String(f);
    els[id].appendChild(b);
  }
});
['C2', 'C3'].forEach((cam) => {
  const b = makeEl('button');
  b.className = 'seg-btn' + (cam === 'C2' ? ' active' : '');
  b.dataset.cam = cam;
  els.camGroup.appendChild(b);
});
els.autoWarning.hidden = true;
els.autoViewerC2.hidden = true;
els.autoViewerC3.hidden = true;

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

function textRes(text) { return { ok: true, status: 200, text: async () => text, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) }; }
function jsonRes(obj) { return { ok: true, status: 200, json: async () => obj, text: async () => JSON.stringify(obj), blob: async () => ({ size: 0, type: '' }) }; }
function blobRes() { return { ok: true, status: 200, blob: async () => ({ size: 5000, type: 'image/jpeg' }), text: async () => '', json: async () => ({}) }; }
globalThis.fetch = function (url) {
  url = String(url);
  if (url.endsWith('comet_model.json')) return Promise.resolve(jsonRes({ learned_count: 4409 }));
  if (url.indexOf('soho.nascom.nasa.gov') >= 0) {
    if (url.endsWith('/')) {
      if (url.indexOf('/c2/') >= 0) return Promise.resolve(textRes('20261221_1000_c2_1024.jpg 20261221_1012_c2_1024.jpg 20261221_1024_c2_1024.jpg'));
      if (url.indexOf('/c3/') >= 0) return Promise.resolve(textRes('20261221_1006_c3_1024.jpg 20261221_1018_c3_1024.jpg 20261221_1030_c3_1024.jpg'));
    }
    if (url.endsWith('.jpg')) return Promise.resolve(blobRes());
  }
  return Promise.resolve({ ok: false, status: 404, text: async () => '', json: async () => ({}), blob: async () => ({ size: 0, type: '' }) });
};

globalThis.__engineCalls = [];
globalThis.__manualNext = false;
globalThis.SohoCometEngine = {
  modelInfo: () => ({ years_covered: '2000~2026', distinct_comets: 100 }),
  analyzeFrames(frames, cam, origSize, model) {
    __engineCalls.push({ cam: cam, origSize: origSize, manual: __manualNext });
    const manual = __manualNext;
    __manualNext = false;
    const score = manual ? 77.7 : (cam === 'C2' ? 91.1 : 88.8);
    const grp = manual ? 'MANUAL-ONLY' : (cam === 'C2' ? 'Kreutz-C2' : 'Meyer-C3');
    return {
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
      learned_count: 4409, model_info: { years_covered: '2000~2026' },
    };
  },
  parseReportsMarkdown: () => [],
  parseReportsHtml: () => [],
};
"""

EPILOGUE = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 30); i++) await Promise.resolve(); }

  // 0. initial state
  check('initial warning hidden', E.autoWarning.hidden === true);
  check('initial both panels placeholder', E.autoCandListC2.innerHTML === '' && E.autoCandListC3.innerHTML === '');
  check('initial manual panels hidden (no show class)', !E.viewerPanel.classList.contains('show') && !E.resultPanel.classList.contains('show'));

  // 1. switch BOTH C2 and C3 auto ON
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

  // 2. independent files + times in each panel
  const f2 = E.autoFilesC2.innerHTML;
  const f3 = E.autoFilesC3.innerHTML;
  check('C2 panel lists C2 latest 3 files/times', f2.indexOf('20261221_1024_c2_1024.jpg') >= 0 && f2.indexOf('10:24 UTC') >= 0 && f2.indexOf('10:24 KST'.replace('10:24', '19:24')) >= 0, f2);
  check('C3 panel lists C3 latest 3 files/times', f3.indexOf('20261221_1030_c3_1024.jpg') >= 0 && f3.indexOf('10:30 UTC') >= 0 && f3.indexOf('19:30 KST') >= 0, f3);
  check('C2 files do not contain C3 files and vice versa', f2.indexOf('_c3_') < 0 && f3.indexOf('_c2_') < 0);

  // 3. independent candidate results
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
  check('coordinate box labels each camera independently', c2.indexOf('[C2 1024×1024') >= 0 && c2.indexOf('[C3 ') < 0 && c3.indexOf('[C3 1024×1024') >= 0 && c3.indexOf('[C2 ') < 0);
  check('meta line per panel', E.autoMetaC2.textContent.indexOf('80건 대조') >= 0 && E.autoMetaC3.textContent.indexOf('80건 대조') >= 0);

  // 4. independent mini blink comparators (own canvas got drawn + own frame pill)
  check('C2 mini blink viewer visible and drawn', E.autoViewerC2.hidden === false && E.autoCanvasC2._ctxCalls.drawImage > 0 && E.autoFramePillC2.textContent === 'Frame 1 / 3');
  check('C3 mini blink viewer visible and drawn', E.autoViewerC3.hidden === false && E.autoCanvasC3._ctxCalls.drawImage > 0 && E.autoFramePillC3.textContent === 'Frame 1 / 3');
  check('badges show live for both', E.autoBadgeC2.classList.contains('live') && E.autoBadgeC3.classList.contains('live'));

  // 5. manual panels never touched by auto runs
  check('manual panels stay hidden after both auto runs', !E.viewerPanel.classList.contains('show') && !E.resultPanel.classList.contains('show') && E.candList.innerHTML === '');
  check('manual slots were not filled by auto runs', !E.slot0.classList.contains('filled') && !E.slot1.classList.contains('filled') && !E.slot2.classList.contains('filled'));
  const autoCalls = JSON.stringify(__engineCalls);
  check('engine was called once for C2 and once for C3 with own cam', __engineCalls.length === 2 && __engineCalls[0].cam === 'C2' && __engineCalls[1].cam === 'C3', autoCalls);

  // 6. same-3-files skip: off -> on again, no re-analysis, panels intact
  setToggle('autoC2', false);
  setToggle('autoC2', true);
  for (let i = 0; i < 200; i++) {
    if (E.autoLineC2.textContent.indexOf('변화 없음') >= 0) break;
    await Promise.resolve();
  }
  check('same 3 files skips re-analysis', E.autoLineC2.textContent.indexOf('변화 없음') >= 0 && __engineCalls.length === 2, E.autoLineC2.textContent);
  check('C2 panel keeps its result after skip', E.autoCandListC2.innerHTML === c2 && E.autoFilesC2.innerHTML === f2);
  check('C3 panel untouched by C2 recheck', E.autoCandListC3.innerHTML === c3 && E.autoFilesC3.innerHTML === f3);

  // 7. manual upload + analysis paints ONLY the manual panels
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

  // 8. warning goes away when one switch is OFF
  setToggle('autoC3', false);
  check('warning hides when only one is ON', E.autoWarning.hidden === true);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('auto independent smoke test failed');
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
        except Exception as e:  # assertion failure inside the async test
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
