#!/usr/bin/env python3
"""v20 deterministic regression harness: SECCHI timeout / error-HTML / fallback fixes.

Covers the 2026-12-22 v19 real-use bug where `밀린 후보 검사` showed
`COR2-A · 확인 실패: SECCHI 연도 폴더에 날짜가 없습니다` and
`HI1-A · 확인 실패: SECCHI 연도 폴더에 날짜가 없습니다`:

  Static (PWA index.html, mini-app page, backend app.py, README):
    - SECCHI_DIR_SOURCES: r.jina.ai first with a long timeout (30s), short direct probe (3s),
      relays, and one jina retry (25s); DIR_SOURCES (NASA) left as-is
    - fetchDirText(url, opts) accepts a `validate` callback and skips rejected responses
    - shared helpers fetchSecchiDaysList / fetchSecchiDayNames used by BOTH
      fetchSecchiLatestNames and fetchSecchiBacklogNames
    - localStorage day cache key + 24h TTL, SECCHI_DELAY_MESSAGE, fallback notice
    - no obsolete 'SECCHI 연도 폴더에 날짜가 없습니다' error remains
    - mini-app page receives backend `notice`, v20 version strings
    - backend app.py: direct 2.5s probe + r.jina.ai mirror (5.5s) within an 8s budget (fits the
      mini-app 10s request limit), 24h DATA_DIR day cache fallback + notice

  PWA runtime (QuickJS mocked DOM/fetch/clock/localStorage):
    - proxy error HTML (>20 chars, no YYYYMMDD/ date) is rejected route by route; a valid
      allorigins listing is accepted (codetabs never called)
    - recorded timeouts: 30000 (jina), 3000 (direct), 7000 (allorigins)
    - all routes returning error HTML -> fetchSecchiLatestNames rejects with
      'SECCHI 서버 응답 지연(잠시 후 재시도)' (never '날짜가 없습니다'), trying all 5 routes
      with two distinct cache-busted jina URLs (retry)
    - r.jina.ai timeout -> relays invalid -> jina retry succeeds, day folder listing works
    - successful year listing saved to localStorage (24h cache key)
    - year folder timeout falls back to the saved localStorage day list, notice set, and
      within 60s the year folder is not hammered again
    - saved list older than 24h (TTL expired) is not used -> delay message
    - fetchSecchiBacklogNames and fetchSecchiLatestNames share the day cache
    - full backlog scan UI with COR2-A/HI1-A year-folder timeout: 6 windows analyzed,
      COR2-A/HI1-A rows show the fallback notice and no '날짜가 없습니다'

  Pickle mini-app page runtime:
    - fetchLatestInfo stores/clears the backend notice and surfaces the delay error message

  Mini-app backend (app.py, requests mocked, Flask test client):
    - no cache + SECCHI timeouts -> ok=False with 'SECCHI 서버 응답 지연(잠시 후 재시도)';
      direct 2.5s probe then cache-busted r.jina.ai mirror (5.5s, retry) within an 8s budget
    - direct error HTML rejected -> r.jina.ai mirror returns the valid listing
    - success caches the day list in DATA_DIR/secchi_days_cache.json and returns no notice
    - after a year timeout the 24h saved list is used and the response carries the fallback notice
    - a saved list older than 24h TTL is not used -> delay error
    - day folder timeouts or error HTML with year listing ok handled via mirror / delay error

Usage: python3 tests/v20_secchi_resilience_harness.py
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
README = ROOT / "README.md"

T0 = 1797831015000  # 2026-12-21 05:30:15 UTC = 14:30:15 KST


def _load_discovery_harness():
    spec = importlib.util.spec_from_file_location(
        "_discovery_history_12h_harness_for_v20",
        ROOT / "tests" / "discovery_history_12h_harness.py",
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


DH = _load_discovery_harness()
PRELUDE = DH.PRELUDE

CLOCK_PRELUDE = r"""
const __RealDate = Date;
class __MockDate extends __RealDate {
  constructor(...args) { if (args.length === 0) super(__now); else super(...args); }
  static now() { return __now; }
}
globalThis.Date = __MockDate;
"""

EXTRAS = r"""
globalThis.__fetchedUrls = [];
globalThis.__timeouts = [];
globalThis.__origFetch = globalThis.fetch;
globalThis.__fetchImpl = null;
globalThis.fetch = function (url, opts) {
  url = String(url);
  __fetchedUrls.push(url);
  try {
    if (typeof globalThis.__fetchImpl === 'function') {
      const r = globalThis.__fetchImpl(url, opts);
      if (r !== undefined && r !== null) return r;
    }
  } catch (e) { return Promise.reject(e); }
  return globalThis.__origFetch(url, opts);
};
globalThis.setTimeout = function (fn, ms) { __timeouts.push(ms); return 1; };
globalThis.clearTimeout = function () {};
globalThis.requestAnimationFrame = function (cb) { Promise.resolve().then(function () { cb(0); }); return 1; };
function __mkText(t) { return { ok: true, status: 200, text: async () => t, json: async () => ({}), blob: async () => ({ size: 0, type: '' }) }; }
function __mkJson(o) { return { ok: true, status: 200, json: async () => o, text: async () => JSON.stringify(o), blob: async () => ({ size: 0, type: '' }) }; }
function __mkBlob(type) { return { ok: true, status: 200, blob: async () => ({ size: 5000, type: type || 'image/jpeg' }), text: async () => '', json: async () => ({}) }; }
"""

EPILOGUE_PWA = r"""
(async () => {
  const results = [];
  globalThis.__results = results;
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const T0 = __now;
  const SEC = 'https://secchi.nrl.navy.mil/png/a';
  const htmlErr = '<html><head><title>502 Bad Gateway</title></head><body>upstream proxy error page from relay, please try again later</body></html>';
  const validCor2Year = '<html><body><a href="20261216/">20261216/</a>\n<a href="20261217/">20261217/</a>\n<a href="20261218/">20261218/</a></body></html>';
  const validHiYear = '<html><body><a href="20261216/">20261216/</a>\n<a href="20261217/">20261217/</a>\n<a href="20261218/">20261218/</a></body></html>';
  const cor2Names = ['20261218_230000_dbc2A.png', '20261218_231500_dbc2A.png', '20261218_233000_dbc2A.png'];
  const hiNames = ['20261218_220000_tbh1A.png', '20261218_224000_tbh1A.png', '20261218_232000_tbh1A.png'];

  // ---- 1. error HTML pages are skipped; valid relay listing is accepted ----
  __fetchedUrls.length = 0; __timeouts.length = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    if (url.indexOf('r.jina.ai') >= 0) return Promise.resolve(__mkText(htmlErr));
    if (url.indexOf('api.allorigins.win') >= 0) return Promise.resolve(__mkText(validCor2Year));
    if (url.indexOf('api.codetabs.com') >= 0) return Promise.resolve(__mkText(htmlErr));
    return Promise.resolve(__mkText(htmlErr)); // direct -> error HTML too
  };
  let got1 = null, err1 = null;
  try {
    got1 = await fetchDirText(SEC + '/cor2/2026/', { validate: secchiYearListingValidate, errorMessage: SECCHI_DELAY_MESSAGE });
  } catch (e) { err1 = e; }
  check('v20 fetchDirText skips jina/direct error HTML and accepts the valid allorigins listing',
    got1 !== null && got1.indexOf('20261218/') >= 0 && err1 === null,
    err1 ? err1.message : '');
  const urls1 = __fetchedUrls.filter((u) => u.indexOf('secchi.nrl.navy.mil') >= 0);
  check('SECCHI route order: jina -> direct -> allorigins accepted (codetabs not called)',
    urls1.length === 3
      && urls1[0].indexOf('r.jina.ai') >= 0
      && urls1[1].indexOf('r.jina.ai') < 0 && urls1[1].indexOf('allorigins') < 0 && urls1[1].indexOf('codetabs') < 0
      && urls1[2].indexOf('api.allorigins.win') >= 0,
    JSON.stringify(urls1.map((u) => u.slice(0, 56))));
  check('SECCHI timeouts: r.jina.ai 30s, direct short 3s, relay 7s',
    __timeouts[0] === 30000 && __timeouts[1] === 3000 && __timeouts[2] === 7000,
    JSON.stringify(__timeouts));

  // ---- 2. every route returns error HTML: accurate delay message, jina retried once ----
  __fetchedUrls.length = 0; __timeouts.length = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    return Promise.resolve(__mkText(htmlErr));
  };
  let got2 = null, err2 = null;
  try { got2 = await fetchSecchiLatestNames('COR2A'); } catch (e) { err2 = e; }
  check('all routes error HTML -> fetchSecchiLatestNames rejects with SECCHI 서버 응답 지연 (no 날짜가 없습니다)',
    got2 === null && err2 && err2.message === 'SECCHI 서버 응답 지연(잠시 후 재시도)'
      && String(err2.message).indexOf('날짜가 없습니다') < 0,
    err2 ? err2.message : String(got2));
  const yearUrls2 = __fetchedUrls.filter((u) => u.indexOf('secchi.nrl.navy.mil') >= 0);
  check('all 5 routes tried in order: jina, direct, allorigins, codetabs, jina retry with fresh _t',
    yearUrls2.length === 5
      && yearUrls2[0].indexOf('r.jina.ai') >= 0 && yearUrls2[4].indexOf('r.jina.ai') >= 0
      && yearUrls2[0] !== yearUrls2[4]
      && yearUrls2[1].indexOf('r.jina.ai') < 0 && yearUrls2[1].indexOf('allorigins') < 0 && yearUrls2[1].indexOf('codetabs') < 0
      && yearUrls2[2].indexOf('api.allorigins.win') >= 0 && yearUrls2[3].indexOf('api.codetabs.com') >= 0,
    yearUrls2.length + ' :: ' + JSON.stringify(yearUrls2.map((u) => u.slice(0, 44))));
  check('SECCHI timeouts recorded: 30000, 3000, 7000, 7000, 25000 (jina retry)',
    JSON.stringify(__timeouts) === JSON.stringify([30000, 3000, 7000, 7000, 25000]),
    JSON.stringify(__timeouts));

  // ---- 3. r.jina.ai timeout -> relays invalid -> jina retry succeeds -> day listing ----
  localStorage.removeItem(SECCHI_DAY_CACHE_KEY);
  delete __secchiDay.HI1A; delete __secchiNotice.HI1A;
  __fetchedUrls.length = 0; __timeouts.length = 0;
  let jinaYearCalls = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    if (url.indexOf('/1024/') >= 0) return Promise.resolve(__mkText(hiNames.join('\n')));
    if (url.indexOf('r.jina.ai') >= 0) {
      jinaYearCalls++;
      if (jinaYearCalls === 1) return Promise.reject(new Error('Aborted')); // simulated 30s timeout
      return Promise.resolve(__mkText(validHiYear));
    }
    if (url.indexOf('api.allorigins.win') >= 0 || url.indexOf('api.codetabs.com') >= 0) {
      return Promise.resolve(__mkText(htmlErr));
    }
    return Promise.reject(new Error('CORS blocked')); // direct
  };
  let hiPool = null, err3 = null;
  try { hiPool = await fetchSecchiLatestNames('HI1A'); } catch (e) { err3 = e; }
  check('r.jina.ai timeout -> relays invalid -> jina retry succeeds and day folder is read',
    err3 === null && Array.isArray(hiPool) && hiPool.indexOf('20261218_232000_tbh1A.png') >= 0 && jinaYearCalls === 2,
    err3 ? err3.message : ('n=' + (hiPool && hiPool.length) + ' jinaYear=' + jinaYearCalls));
  const jinaYearUrls3 = __fetchedUrls.filter((u) => u.indexOf('r.jina.ai') >= 0 && u.indexOf('/hi/2026/') >= 0 && u.indexOf('/1024/') < 0);
  check('jina retry URL has a fresh _t cache-buster and the 25s timeout',
    jinaYearUrls3.length === 2 && jinaYearUrls3[0] !== jinaYearUrls3[1]
      && __timeouts.indexOf(30000) >= 0 && __timeouts.indexOf(3000) >= 0 && __timeouts.indexOf(25000) >= 0
      && __timeouts.indexOf(30000) < __timeouts.indexOf(25000),
    JSON.stringify(__timeouts));

  let cacheObj = {};
  try { cacheObj = JSON.parse(localStorage.getItem(SECCHI_DAY_CACHE_KEY) || '{}'); } catch (e) {}
  check('successful year listing is saved to localStorage (24h cache key) for HI1A',
    cacheObj && cacheObj.HI1A && Array.isArray(cacheObj.HI1A.days)
      && cacheObj.HI1A.days.indexOf('20261218') >= 0
      && cacheObj.HI1A.yearsKey === String(new Date().getUTCFullYear())
      && Number(cacheObj.HI1A.at) === T0
      && secchiNoticeFor('HI1A') === '',
    JSON.stringify(cacheObj).slice(0, 240));

  // ---- 4. localStorage fallback on timeout + notice + 60s no re-hammer ----
  localStorage.removeItem(SECCHI_DAY_CACHE_KEY);
  delete __secchiDay.COR2A; delete __secchiNotice.COR2A;
  const savedAt = T0 - 3600 * 1000;
  localStorage.setItem(SECCHI_DAY_CACHE_KEY, JSON.stringify({
    COR2A: { days: ['20261216', '20261217', '20261218'], yearsKey: '2026', at: savedAt }
  }));
  __fetchedUrls.length = 0; __timeouts.length = 0;
  let cor2DayCalls = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    if (url.indexOf('/1024/') >= 0) { cor2DayCalls++; return Promise.resolve(__mkText(cor2Names.join('\n'))); }
    if (url.indexOf('r.jina.ai') >= 0) return Promise.reject(new Error('Aborted'));
    if (url.indexOf('api.allorigins.win') >= 0 || url.indexOf('api.codetabs.com') >= 0) {
      return Promise.resolve(__mkText(htmlErr));
    }
    return Promise.reject(new Error('CORS blocked'));
  };
  let cor2Pool = null, err4 = null;
  try { cor2Pool = await fetchSecchiLatestNames('COR2A'); } catch (e) { err4 = e; }
  check('year folder timeout falls back to the saved localStorage day list (COR2A)',
    err4 === null && Array.isArray(cor2Pool) && cor2Pool.indexOf('20261218_233000_dbc2A.png') >= 0 && cor2DayCalls >= 1,
    err4 ? err4.message : ('n=' + (cor2Pool && cor2Pool.length)));
  check('fallback notice says 저장된 날짜 목록 and secchiNoticeTail includes it',
    secchiNoticeFor('COR2A') === SECCHI_FALLBACK_NOTICE
      && SECCHI_FALLBACK_NOTICE.indexOf('저장된 날짜 목록') >= 0
      && secchiNoticeTail('COR2A').indexOf('저장된 날짜 목록') >= 0,
    secchiNoticeFor('COR2A'));
  const yearCallsBefore = __fetchedUrls.filter((u) => u.indexOf('secchi.nrl.navy.mil') >= 0 && u.indexOf('/1024/') < 0).length;
  await fetchSecchiLatestNames('COR2A');
  const yearCallsAfter = __fetchedUrls.filter((u) => u.indexOf('secchi.nrl.navy.mil') >= 0 && u.indexOf('/1024/') < 0).length;
  check('within 60s the fallback day list is reused without hammering the year folder again',
    yearCallsAfter === yearCallsBefore && secchiNoticeFor('COR2A') === SECCHI_FALLBACK_NOTICE,
    yearCallsBefore + ' -> ' + yearCallsAfter);

  // ---- 5. expired cache (>24h TTL) is not used -> accurate delay error ----
  localStorage.removeItem(SECCHI_DAY_CACHE_KEY);
  delete __secchiDay.COR2A; delete __secchiNotice.COR2A;
  localStorage.setItem(SECCHI_DAY_CACHE_KEY, JSON.stringify({
    COR2A: { days: ['20261216', '20261217', '20261218'], yearsKey: '2026', at: T0 - 25 * 3600 * 1000 }
  }));
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    return Promise.resolve(__mkText(htmlErr));
  };
  let got5 = null, err5 = null;
  try { got5 = await fetchSecchiLatestNames('COR2A'); } catch (e) { err5 = e; }
  check('saved day list older than 24h (TTL expired) is not used -> SECCHI 서버 응답 지연',
    got5 === null && err5 && err5.message === SECCHI_DELAY_MESSAGE,
    err5 ? err5.message : String(got5));

  // ---- 6. fetchSecchiBacklogNames and fetchSecchiLatestNames share the day list helper/cache ----
  localStorage.removeItem(SECCHI_DAY_CACHE_KEY);
  delete __secchiDay.HI1A; delete __secchiNotice.HI1A;
  __fetchedUrls.length = 0;
  let hiYearCalls = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('secchi.nrl.navy.mil') < 0) return undefined;
    if (url.indexOf('/1024/') >= 0) return Promise.resolve(__mkText(hiNames.join('\n')));
    hiYearCalls++;
    if (url.indexOf('r.jina.ai') >= 0) return Promise.resolve(__mkText(validHiYear));
    if (url.indexOf('api.allorigins.win') >= 0) return Promise.resolve(__mkText(htmlErr));
    return Promise.reject(new Error('blocked'));
  };
  let hiBacklog = null, err6 = null;
  try { hiBacklog = await fetchSecchiBacklogNames('HI1A', null); } catch (e) { err6 = e; }
  check('fetchSecchiBacklogNames uses the shared validated helper and writes the localStorage cache',
    err6 === null && Array.isArray(hiBacklog) && hiBacklog.indexOf('20261218_232000_tbh1A.png') >= 0 && hiYearCalls === 1,
    err6 ? err6.message : ('n=' + (hiBacklog && hiBacklog.length) + ' yearCalls=' + hiYearCalls));
  let hiLatest = null;
  try { hiLatest = await fetchSecchiLatestNames('HI1A'); } catch (e) { err6 = e; }
  check('fetchSecchiLatestNames reuses the shared day cache written by fetchSecchiBacklogNames',
    Array.isArray(hiLatest) && hiLatest.indexOf('20261218_232000_tbh1A.png') >= 0 && hiYearCalls === 1,
    'yearCalls=' + hiYearCalls + ' latest=' + (hiLatest && hiLatest.length));

  // ---- 7. full backlog scan UI: COR2-A/HI1-A fallback rows show notice, no '날짜가 없습니다' ----
  __storage = {};
  Object.keys(__secchiDay).forEach((k) => delete __secchiDay[k]);
  Object.keys(__secchiNotice).forEach((k) => delete __secchiNotice[k]);
  const savedAt2 = T0 - 2 * 3600 * 1000;
  localStorage.setItem(SECCHI_DAY_CACHE_KEY, JSON.stringify({
    COR2A: { days: ['20261216', '20261217', '20261218'], yearsKey: '2026', at: savedAt2 },
    HI1A: { days: ['20261216', '20261217', '20261218'], yearsKey: '2026', at: savedAt2 }
  }));
  const C2N = ['20261221_0450_c2_1024.jpg', '20261221_0502_c2_1024.jpg', '20261221_0514_c2_1024.jpg'];
  const C3N = ['20261221_0455_c3_1024.jpg', '20261221_0507_c3_1024.jpg', '20261221_0519_c3_1024.jpg'];
  const CC1N = ['20261221_0445_ccor1_1024by960.jpg', '20261221_0500_ccor1_1024by960.jpg', '20261221_0515_ccor1_1024by960.jpg'];
  const CC2N = ['20261221_0445_ccor2_1024by960.jpg', '20261221_0500_ccor2_1024by960.jpg', '20261221_0515_ccor2_1024by960.jpg'];
  __fetchImpl = function (url) {
    let du = url; try { du = decodeURIComponent(url); } catch (e) {}
    if (url.indexOf('comet_model.json') >= 0) return Promise.resolve(__mkJson({ learned_count: 4409 }));
    if (/\.(jpg|jpeg|png)(\?|$)/i.test(url)) {
      if (url.indexOf('.png') >= 0) return Promise.resolve(__mkBlob('image/png'));
      return Promise.resolve(__mkBlob('image/jpeg'));
    }
    if (du.indexOf('soho.nascom.nasa.gov') >= 0) {
      if (du.indexOf('/c2/') >= 0) return Promise.resolve(__mkText(du.indexOf('20261221') >= 0 ? C2N.join('\n') : ''));
      if (du.indexOf('/c3/') >= 0) return Promise.resolve(__mkText(du.indexOf('20261221') >= 0 ? C3N.join('\n') : ''));
      return Promise.resolve(__mkText(''));
    }
    if (url.indexOf('services.swpc.noaa.gov') >= 0) {
      if (url.indexOf('ccor1/jpegs.json') >= 0) return Promise.resolve(__mkJson(CC1N.map((n) => ({ url: '/products/ccor1/jpegs/' + n }))));
      if (url.indexOf('ccor2/jpegs.json') >= 0) return Promise.resolve(__mkJson(CC2N.map((n) => ({ url: '/products/ccor2/jpegs/' + n }))));
      return Promise.resolve(__mkBlob('image/jpeg'));
    }
    if (url.indexOf('secchi.nrl.navy.mil') >= 0) {
      if (url.indexOf('/1024/') >= 0) {
        if (url.indexOf('/cor2/') >= 0) return Promise.resolve(__mkText(cor2Names.join('\n')));
        return Promise.resolve(__mkText(hiNames.join('\n')));
      }
      if (url.indexOf('r.jina.ai') >= 0) return Promise.reject(new Error('Aborted'));
      if (url.indexOf('api.allorigins.win') >= 0 || url.indexOf('api.codetabs.com') >= 0) {
        return Promise.resolve(__mkText(htmlErr));
      }
      return Promise.reject(new Error('CORS blocked'));
    }
    return undefined;
  };
  const statusEl = document.getElementById('backlogStatus');
  let statusVal = statusEl.textContent || '';
  Object.defineProperty(statusEl, 'textContent', {
    configurable: true,
    get() { return statusVal; },
    set(v) { statusVal = String(v); }
  });
  E.backlogScanBtn.dispatch('click');
  let done7 = false;
  for (let i = 0; i < 400000; i++) {
    await Promise.resolve();
    if (statusVal.indexOf('밀린 후보 검사 완료') >= 0 || statusVal.indexOf('오류:') >= 0) { done7 = true; break; }
  }
  const corRow = E.backlogCamCOR2A.textContent;
  const hiRow = E.backlogCamHI1A.textContent;
  check('backlog scan runs all 6 cameras with the saved-day fallback and completes (6 windows analyzed)',
    done7 && statusVal.indexOf('밀린 후보 검사 완료') >= 0 && statusVal.indexOf('6개 구간 분석') >= 0,
    statusVal);
  check('COR2-A row shows the fallback notice and never "날짜가 없습니다"',
    corRow.indexOf('저장된 날짜 목록') >= 0 && corRow.indexOf('날짜가 없습니다') < 0 && corRow.indexOf('확인 실패') < 0,
    corRow);
  check('HI1-A row shows the fallback notice and never "날짜가 없습니다"',
    hiRow.indexOf('저장된 날짜 목록') >= 0 && hiRow.indexOf('날짜가 없습니다') < 0 && hiRow.indexOf('확인 실패') < 0,
    hiRow);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('PWA v20 unit failed');
})();
"""

EPILOGUE_MINI = r"""
(async () => {
  const results = [];
  globalThis.__results = results;
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  let calls = 0;
  __fetchImpl = function (url) {
    if (url.indexOf('api/latest?cam=cor2a') === 0) {
      calls++;
      if (calls === 1) {
        return Promise.resolve(__mkJson({
          ok: true, camera: 'COR2A', notice: 'SECCHI 서버 지연 · 저장된 날짜 목록으로 계속',
          cadence_status: 'ok', files: [], names: ['20261218_230000_dbc2A.png', '20261218_231500_dbc2A.png', '20261218_233000_dbc2A.png'], latest_key: 'x'
        }));
      }
      return Promise.resolve(__mkJson({
        ok: true, camera: 'COR2A', cadence_status: 'ok', files: [], names: ['20261218_230000_dbc2A.png', '20261218_231500_dbc2A.png', '20261218_233000_dbc2A.png'], latest_key: 'x'
      }));
    }
    if (url.indexOf('api/latest?cam=hi1a') === 0) {
      return Promise.resolve(__mkJson({ ok: false, camera: 'HI1A', error: 'SECCHI 서버 응답 지연(잠시 후 재시도)' }));
    }
    return undefined;
  };
  await fetchLatestInfo('COR2A', { backlog: true, sinceMs: null });
  check('mini-app fetchLatestInfo stores the backend fallback notice for COR2A',
    SECCHI_NOTICE.COR2A === 'SECCHI 서버 지연 · 저장된 날짜 목록으로 계속'
      && secchiNoticeTail('COR2A').indexOf('저장된 날짜 목록') >= 0,
    SECCHI_NOTICE.COR2A || '');
  await fetchLatestInfo('COR2A', { backlog: true, sinceMs: null });
  check('mini-app notice is cleared when a later response carries no notice', !SECCHI_NOTICE.COR2A, String(SECCHI_NOTICE.COR2A));
  let errM = null;
  try { await fetchLatestInfo('HI1A'); } catch (e) { errM = e; }
  check('mini-app surfaces the backend SECCHI delay error verbatim on ok:false',
    errM && errM.message === 'SECCHI 서버 응답 지연(잠시 후 재시도)', errM ? errM.message : '');
  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('mini v20 failed');
})();
"""


def inline_script(html: str) -> str:
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found")
    return scripts[-1]


def make_ctx(html: str, mode: str, storage: dict, now_ms: int) -> Context:
    ctx = Context()
    ctx.eval(f"globalThis.__PAGE_MODE = '{mode}';")
    ctx.eval(PRELUDE)
    ctx.eval("globalThis.__storage = " + json.dumps(storage) + ";")
    ctx.eval(f"globalThis.__now = {now_ms};")
    ctx.eval(CLOCK_PRELUDE)
    ctx.eval(EXTRAS)
    ctx.eval(inline_script(html))
    # settle the page's startup fetches (comet_model.json / reports) before the epilogue
    # so __timeouts / __fetchedUrls only record the calls the test itself makes
    for _ in range(200000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception:  # noqa: BLE001
            break
    return ctx


def run_epilogue(ctx: Context, epilogue: str):
    ep = epilogue.rstrip()
    catch_tail = "})().catch((e) => { globalThis.__results = (globalThis.__results || []).concat(['FAIL runtime exception :: ' + String((e && e.message) ? (e.message + ' :: ' + (e.stack || '')) : e)]); });"
    if ep.endswith("})();"):
        ep = ep[:-5] + catch_tail
    ctx.eval(ep)
    err = None
    for _ in range(900000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:  # noqa: BLE001
            err = str(e)
            break
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    return results, err


def run_backend_checks():
    results = []

    def check(name, cond, extra=""):
        results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    spec = importlib.util.spec_from_file_location("soho_mini_app_v20_harness", APP_PY)
    backend = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(backend)
    # v20 backend persists the SECCHI fallback day list in DATA_DIR; keep it in a temp dir here
    cache_path = os.path.join(tempfile.mkdtemp(prefix="soho_v20_harness_"), "secchi_days_cache.json")
    backend.SECCHI_CACHE_FILE = cache_path

    def read_cache_file():
        try:
            with open(cache_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def clear_cache_file():
        try:
            os.remove(cache_path)
        except OSError:
            pass

    now = datetime.now(timezone.utc)
    days = [(now - timedelta(days=k)).strftime("%Y%m%d") for k in range(8, -1, -1)]
    newest3 = days[-3:]
    html_err = '<html><head><title>502 Bad Gateway</title></head><body>upstream proxy error page from relay, try again later</body></html>'

    calls = []
    timeouts = []

    class TimeoutErr(Exception):
        pass

    mode = {"year": "ok", "day": "ok"}

    class Resp:
        def __init__(self, text="", status=200):
            self.text = text
            self.status_code = status

    def day_names_for(cam_code, d):
        if cam_code == "hi":
            return f"{d}_000000_tbh1A.png {d}_004000_tbh1A.png {d}_012000_tbh1A.png {d}_020000_tbh1A.png"
        return f"{d}_000000_dbc2A.png {d}_001500_dbc2A.png {d}_003000_dbc2A.png"

    def fake_get(url, **kw):
        calls.append(url)
        timeouts.append(kw.get("timeout"))
        u = url
        is_jina = u.startswith("https://r.jina.ai/")
        if is_jina:
            u = u[len("https://r.jina.ai/"):].split("?")[0]
        if re.search(r"/png/a/(cor2|hi)/(\d{4})/$", u):
            yr = re.search(r"/(\d{4})/$", u).group(1)
            if mode["year"] == "timeout":
                raise TimeoutErr("Read timed out")
            if mode["year"] == "html" and not is_jina:
                return Resp(html_err)  # direct returns a proxy error page; jina must rescue it
            ds = [d for d in days if d.startswith(yr)]
            return Resp("\n".join(f'<a href="{d}/">{d}/</a>' for d in ds))
        m = re.search(r"/png/a/(cor2|hi)/\d{4}/(\d{8})/1024/$", u)
        if m:
            if mode["day"] == "timeout":
                raise TimeoutErr("Read timed out")
            if mode["day"] == "html" and not is_jina:
                return Resp(html_err)
            return Resp(day_names_for(m.group(1), m.group(2)))
        return Resp("", status=404)

    orig_get = backend.requests.get
    backend.requests.get = fake_get
    try:
        backend._SECCHI_NOTICES.clear()
        clear_cache_file()
        client = backend.app.test_client()

        # 1) no cache + all SECCHI requests time out
        calls.clear(); timeouts.clear()
        mode["year"] = "timeout"; mode["day"] = "timeout"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: no cache + SECCHI timeout -> ok=False with SECCHI 서버 응답 지연(잠시 후 재시도)",
              data.get("ok") is False and data.get("error") == "SECCHI 서버 응답 지연(잠시 후 재시도)",
              str(data.get("error")))
        year_direct = [u for u in calls if not u.startswith("https://r.jina.ai/") and re.search(r"/hi/\d{4}/$", u)]
        year_jina = [u for u in calls if u.startswith("https://r.jina.ai/") and re.search(r"/hi/\d{4}/\?", u)]
        check("backend: year listing tries direct once, then r.jina.ai mirror (cache-busted) with retry",
              len(year_direct) == 1 and len(year_jina) >= 1 and len(set(year_jina)) == len(year_jina)
              and all("_t=" in u for u in year_jina),
              f"direct={len(year_direct)} jina={len(year_jina)}")
        check("backend: 2.5s direct probe + 5.5s jina timeout fit the mini-app 10s request limit (8s budget)",
              abs(getattr(backend, "SECCHI_DIRECT_TIMEOUT_SEC", 99) - 2.5) < 1e-6
              and getattr(backend, "SECCHI_TIMEOUT_SEC", 99) <= 6.0
              and getattr(backend, "SECCHI_REQUEST_BUDGET_SEC", 99) <= 8.5
              and all(t is not None and t <= 5.6 for t in timeouts)
              and timeouts[0] == 2.5,
              f"direct={getattr(backend, 'SECCHI_DIRECT_TIMEOUT_SEC', None)} jina={getattr(backend, 'SECCHI_TIMEOUT_SEC', None)} budget={getattr(backend, 'SECCHI_REQUEST_BUDGET_SEC', None)} calls={timeouts}")
        check("backend: failed SECCHI fetch writes no cache file", not read_cache_file(), str(read_cache_file())[:120])

        # 2) direct errors as HTML -> r.jina.ai mirror rescues; day list is cached in DATA_DIR
        clear_cache_file()
        backend._SECCHI_NOTICES.clear()
        calls.clear()
        mode["year"] = "html"; mode["day"] = "ok"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: direct error HTML rejected -> r.jina.ai mirror returns names (no notice)",
              data.get("ok") is True and len(data.get("names") or []) == 12 and "notice" not in data,
              f"ok={data.get('ok')} n={len(data.get('names') or [])} notice={data.get('notice')}")
        check("backend: direct error HTML really triggered the jina mirror route",
              any(u.startswith("https://r.jina.ai/") and "/hi/2026/?" in u for u in calls),
              str([x[:52] for x in calls][:4]))
        cache_file = read_cache_file()
        check("backend: day list cached in DATA_DIR secchi_days_cache.json after success",
              isinstance(cache_file.get("HI1A"), dict) and len(cache_file["HI1A"].get("days") or []) >= 3,
              str(cache_file.get("HI1A", {}).get("days"))[:140])

        # 3) success via direct has no notice and reads only the newest 3 day folders
        clear_cache_file()
        backend._SECCHI_NOTICES.clear()
        calls.clear()
        mode["year"] = "ok"; mode["day"] = "ok"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: successful HI1A backlog reads the newest 3 day folders and carries no notice",
              data.get("ok") is True and len(data.get("names") or []) == 12 and "notice" not in data
              and any(n.startswith(newest3[-1]) for n in (data.get("names") or [])),
              f"ok={data.get('ok')} n={len(data.get('names') or [])} notice={data.get('notice')}")
        day_calls = sorted({
            m.group(1)
            for x in calls
            if not x.startswith("https://r.jina.ai/")
            for m in [re.search(r"/hi/\d{4}/(\d{8})/1024/$", x)]
            if m
        })
        check("backend: HI1A day folder requests are exactly the newest 3 days",
              day_calls == newest3, f"{day_calls} vs {newest3}")

        # 4) a year timeout now uses the 24h file fallback cache + notice
        calls.clear()
        mode["year"] = "timeout"; mode["day"] = "ok"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: year timeout falls back to the saved day list file and returns the notice",
              data.get("ok") is True and data.get("notice") == "SECCHI 서버 지연 · 저장된 날짜 목록으로 계속"
              and len(data.get("names") or []) == 12,
              f"ok={data.get('ok')} notice={data.get('notice')} n={len(data.get('names') or [])}")
        check("backend: fallback still reads day folders after the year timeout",
              len([u for u in calls if re.search(r"/1024/$", u)]) >= 3,
              str([u.split("/png/a/")[-1] for u in calls][:8]))

        # 5) saved day list older than 24h TTL is not used -> delay error
        stale = read_cache_file()
        stale["HI1A"]["at"] = int(now.timestamp() * 1000) - 25 * 3600 * 1000
        with open(cache_path, "w", encoding="utf-8") as f:
            json.dump(stale, f)
        backend._SECCHI_NOTICES.clear()
        mode["year"] = "timeout"; mode["day"] = "ok"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: saved day list older than 24h TTL is not used -> SECCHI 서버 응답 지연 error",
              data.get("ok") is False and data.get("error") == "SECCHI 서버 응답 지연(잠시 후 재시도)",
              f"ok={data.get('ok')} err={data.get('error')}")

        # 6) day folder timeout with year listing ok -> delay message (not empty success)
        clear_cache_file()
        backend._SECCHI_NOTICES.clear()
        mode["year"] = "ok"; mode["day"] = "timeout"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: year listing ok but every day folder times out -> SECCHI 서버 응답 지연 error",
              data.get("ok") is False and data.get("error") == "SECCHI 서버 응답 지연(잠시 후 재시도)",
              f"ok={data.get('ok')} err={data.get('error')}")

        # 7) day folder direct error HTML -> jina mirror rescues the day listing
        clear_cache_file()
        backend._SECCHI_NOTICES.clear()
        mode["year"] = "ok"; mode["day"] = "html"
        r = client.get("/api/latest?cam=hi1a&backlog=1")
        data = r.get_json() or {}
        check("backend: day folder direct error HTML rejected -> jina mirror returns names",
              data.get("ok") is True and len(data.get("names") or []) == 12,
              f"ok={data.get('ok')} n={len(data.get('names') or [])}")
    finally:
        backend.requests.get = orig_get
        try:
            backend._SECCHI_NOTICES.clear()
        except Exception:
            pass
    return results


def main() -> int:
    pwa_html = PWA_PAGE.read_text(encoding="utf-8")
    mini_html = MINI_PAGE.read_text(encoding="utf-8")
    app_src = APP_PY.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")

    all_results = []
    errors = []

    def static_check(name, cond, extra=""):
        all_results.append(("PASS " if cond else "FAIL ") + name + (f" :: {extra}" if extra else ""))

    # ---------- static checks ----------
    sec_block = re.search(r"const SECCHI_DIR_SOURCES = \[(.*?)\];", pwa_html, re.S)
    sec_src = sec_block.group(1) if sec_block else ""
    jina_entries = re.findall(r"gate: 'jina'[^\n]*", sec_src)
    direct_m = re.search(r"\{ make: \(u\) => u, timeout: (\d+) \}", sec_src)
    static_check("PWA defines SECCHI_DIR_SOURCES with jina first (30s) + short direct probe (<= 4s)",
          bool(sec_block) and sec_src.strip().splitlines()[0].find("jinaLiveUrl") >= 0
          and "timeout: 30000" in sec_src and "X-No-Cache" in sec_src
          and direct_m is not None and int(direct_m.group(1)) <= 4000,
          sec_src.strip()[:120].replace("\n", " "))
    static_check("PWA SECCHI sources include one jina retry (25s) after the relays",
          len(jina_entries) >= 2 and "timeout: 25000" in sec_src, str(len(jina_entries)))
    static_check("PWA fetchDirText(url, opts) validates responses and skips rejected routes",
          "async function fetchDirText(url, opts)" in pwa_html
          and "if (validate && !validate(text)) continue;" in pwa_html
          and "queueJinaFetch" in pwa_html)
    static_check("PWA no longer throws SECCHI 연도 폴더에 날짜가 없습니다",
          "SECCHI 연도 폴더에 날짜가 없습니다" not in pwa_html and "SECCHI 연도 폴더에 날짜가 없습니다" not in mini_html)
    static_check("PWA defines SECCHI_DELAY_MESSAGE, fallback notice, localStorage day cache key + 24h TTL",
          "const SECCHI_DELAY_MESSAGE = 'SECCHI 서버 응답 지연(잠시 후 재시도)';" in pwa_html
          and "const SECCHI_FALLBACK_NOTICE = 'SECCHI 서버 지연 · 저장된 날짜 목록으로 계속';" in pwa_html
          and "const SECCHI_DAY_CACHE_KEY = 'soho_comet_secchi_days_v1';" in pwa_html
          and "const SECCHI_DAY_CACHE_TTL_MS = 24 * 60 * 60 * 1000;" in pwa_html)
    latest_fn = re.search(r"async function fetchSecchiLatestNames\((.*?)\n    \}", pwa_html, re.S)
    backlog_fn = re.search(r"async function fetchSecchiBacklogNames\((.*?)\n    \}", pwa_html, re.S)
    static_check("PWA both fetchSecchiLatestNames and fetchSecchiBacklogNames use fetchSecchiDaysList + fetchSecchiDayNames",
          bool(latest_fn) and bool(backlog_fn)
          and "fetchSecchiDaysList(" in latest_fn.group(1) and "fetchSecchiDayNames(" in latest_fn.group(1)
          and "fetchSecchiDaysList(" in backlog_fn.group(1) and "fetchSecchiDayNames(" in backlog_fn.group(1))
    static_check("PWA year-listing validate uses /\\d{8}(?=\\/)/ and day-listing validate rejects error pages",
          "return /\\d{8}(?=\\/)/.test(String(text || ''));" in pwa_html
          and "rxTest.test(String(t || '')) || /Index of/i.test(String(t || ''))" in pwa_html)
    static_check("PWA backlog scan and autoCheck surface the SECCHI fallback notice (secchiNoticeTail / secchiNoticeFor)",
          "secchiNoticeTail(cam)" in pwa_html and "secchiNoticeFor(cam)" in pwa_html
          and "entry.secchiNotice" in pwa_html)
    static_check("mini-app page v20: SECCHI_NOTICE + notice handling in fetchLatestInfo",
          "const APP_VERSION = 'v20';" in mini_html and "const SECCHI_NOTICE = {};" in mini_html
          and "if (data.notice) SECCHI_NOTICE[camKey] = String(data.notice);" in mini_html
          and "secchiNoticeTail(cam)" in mini_html)
    static_check("backend app.py v20: SECCHI delay message, 2.5s direct probe + 5.5s jina mirror (8s budget), validated listing, DATA_DIR day cache + notice",
          "SECCHI_DELAY_MESSAGE = \"SECCHI 서버 응답 지연(잠시 후 재시도)\"" in app_src
          and "SECCHI_DIRECT_TIMEOUT_SEC = 2.5" in app_src
          and "SECCHI_TIMEOUT_SEC = 5.5" in app_src
          and "SECCHI_REQUEST_BUDGET_SEC = 8.0" in app_src
          and 'SECCHI_CACHE_FILE = os.path.join(DATA_DIR, "secchi_days_cache.json")' in app_src
          and "def _secchi_get_listing(url, deadline=None, validate=None):" in app_src
          and '"https://r.jina.ai/" + url' in app_src
          and "X-No-Cache" in app_src
          and "def _secchi_read_days_cache():" in app_src and "SECCHI_FALLBACK_NOTICE" in app_src
          and "base[\"notice\"] = _SECCHI_NOTICES[camera]" in app_src)
    static_check("README documents v20 SECCHI resilience and current version badge v20",
          "v20" in readme and "SECCHI" in readme and "soho_comet_secchi_days_v1" in readme
          and "const APP_VERSION = 'v20';" in readme)

    # ---------- PWA runtime ----------
    try:
        ctx = make_ctx(pwa_html, "site", {}, T0)
        res_pwa, err_pwa = run_epilogue(ctx, EPILOGUE_PWA)
        all_results.extend(res_pwa)
        if err_pwa:
            errors.append("pwa: " + err_pwa)
    except Exception as e:  # noqa: BLE001
        errors.append("pwa exception: " + repr(e))

    # ---------- mini page runtime ----------
    try:
        ctx_m = make_ctx(mini_html, "mini", {}, T0)
        res_mini, err_mini = run_epilogue(ctx_m, EPILOGUE_MINI)
        all_results.extend(res_mini)
        if err_mini:
            errors.append("mini: " + err_mini)
    except Exception as e:  # noqa: BLE001
        errors.append("mini exception: " + repr(e))

    # ---------- backend runtime ----------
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
