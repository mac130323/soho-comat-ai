"""Smoke test for the ☀️ 화면 안 꺼짐 (Screen Wake Lock) block embedded in index.html.

Extracts the wake-lock section from the page and runs it against a minimal DOM mock
in QuickJS, covering: switch ON, sentinel release while hidden + re-acquire on
visibilitychange, switch OFF (release), unsupported browser, and a refused request.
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
    toggle: (c, v) => (v === undefined ? (set.has(c) ? set.delete(c) : set.add(c)) : (v ? set.add(c) : set.delete(c))),
    _set: set,
  };
}
function makeEl(id) {
  const handlers = {};
  return {
    id, textContent: '', title: '', checked: false, classList: makeClassList(), handlers,
    addEventListener(type, fn) { (handlers[type] = handlers[type] || []).push(fn); },
    dispatch(type) { (handlers[type] || []).forEach((fn) => fn({ target: this })); },
  };
}
const els = { wakeLockToggle: makeEl('wakeLockToggle'), wakeLine: makeEl('wakeLine') };
globalThis.document = {
  visibilityState: 'visible',
  _handlers: {},
  getElementById: (id) => els[id] || null,
  addEventListener(type, fn) { (this._handlers[type] = this._handlers[type] || []).push(fn); },
  _fire(type) { (this._handlers[type] || []).forEach((fn) => fn()); },
};
globalThis.__els = els;

let sentinels = [];
let requestBehavior = 'ok';
const nav = { wakeLock: null };
Object.defineProperty(globalThis, 'navigator', { value: nav, configurable: true });
function setWakeLockMode(mode) {
  sentinels = [];
  if (mode === 'unsupported') { delete nav.wakeLock; return; }
  nav.wakeLock = {
    request(resource) {
      log.push('request:' + resource);
      if (requestBehavior === 'reject') return Promise.reject(new Error('NotAllowedError: denied'));
      const listeners = {};
      const s = {
        released: false,
        addEventListener(t, fn) { (listeners[t] = listeners[t] || []).push(fn); },
        async release() {
          if (s.released) return;
          s.released = true;
          log.push('released');
          (listeners.release || []).forEach((fn) => fn());
        },
        _drop() { // browser drops the lock on its own (e.g. tab hidden)
          s.released = true;
          log.push('dropped');
          (listeners.release || []).forEach((fn) => fn());
        },
      };
      sentinels.push(s);
      return Promise.resolve(s);
    },
  };
}
async function tick() { for (let i = 0; i < 5; i++) await Promise.resolve(); }
"""

EPILOGUE = r"""
(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const toggle = __els.wakeLockToggle, line = __els.wakeLine;

  // 1. initial
  check('initial off', line.textContent === '☀️ 화면 안 꺼짐: 꺼짐' && !toggle.checked, line.textContent);

  // 2. switch ON
  setWakeLockMode('ok');
  toggle.checked = true; toggle.dispatch('change'); await tick();
  check('ON requests screen wake lock', log.includes('request:screen'), JSON.stringify(log));
  check('ON status text', line.textContent === '☀️ 화면 꺼짐 방지 켜짐' && line.classList.contains('on'), line.textContent);
  check('ON keeps switch checked', toggle.checked === true);

  // 3. browser drops the lock when tab hidden, then tab becomes visible again
  const before = log.filter((x) => x === 'request:screen').length;
  document.visibilityState = 'hidden';
  sentinels[sentinels.length - 1]._drop();
  await tick();
  check('hidden drop shows paused text', line.textContent.includes('잠시 해제됨'), line.textContent);
  document.visibilityState = 'visible';
  document._fire('visibilitychange'); await tick();
  const after = log.filter((x) => x === 'request:screen').length;
  check('visibilitychange re-acquires wake lock', after === before + 1, before + ' -> ' + after);
  check('re-acquired status text', line.textContent === '☀️ 화면 꺼짐 방지 켜짐', line.textContent);

  // 4. switch OFF releases
  toggle.checked = false; toggle.dispatch('change'); await tick();
  check('OFF releases sentinel', sentinels[sentinels.length - 1].released === true, JSON.stringify(log.slice(-3)));
  check('OFF status text', line.textContent === '☀️ 화면 안 꺼짐: 꺼짐' && toggle.checked === false, line.textContent);

  // visibilitychange after OFF does not re-request
  const n0 = log.filter((x) => x === 'request:screen').length;
  document._fire('visibilitychange'); await tick();
  check('no request after OFF', log.filter((x) => x === 'request:screen').length === n0);

  // 5. unsupported browser
  setWakeLockMode('unsupported');
  toggle.checked = true; toggle.dispatch('change'); await tick();
  check('unsupported turns switch OFF', toggle.checked === false);
  check('unsupported message', line.textContent === '이 브라우저에서는 화면 켜짐 유지를 지원하지 않아요 (크롬 PWA 앱으로 열면 지원됩니다)', line.textContent);
  check('unsupported marks err', line.classList.contains('err') && !line.classList.contains('on'));

  // 6. request refused
  setWakeLockMode('ok'); requestBehavior = 'reject';
  toggle.checked = true; toggle.dispatch('change'); await tick();
  check('refused turns switch OFF', toggle.checked === false);
  check('refused message', line.textContent === '이 브라우저에서는 화면 켜짐 유지를 지원하지 않아요 (크롬 PWA 앱으로 열면 지원됩니다)', line.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.startsWith('FAIL'))) throw new Error('wake lock smoke test failed');
})();
"""


def main() -> int:
    html = PAGE.read_text(encoding="utf-8")
    m = re.search(r"(const WAKE_ON_MSG = .*?document\.addEventListener\('visibilitychange'.*?\n\s*renderWakeUI\('off'\);)", html, re.S)
    if not m:
        print("wake-lock block not found in index.html", file=sys.stderr)
        return 1
    block = m.group(1)
    ctx = Context()
    ctx.eval(PRELUDE)
    ctx.eval(block)
    ctx.eval(EPILOGUE)
    for _ in range(200):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:  # propagate assertion failures
            print(str(e), file=sys.stderr)
            break
    import json
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith('PASS')]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    return 1 if failed or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
