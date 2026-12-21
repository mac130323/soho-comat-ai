#!/usr/bin/env python3
"""v15 deterministic test for the 📸 new-photo chime across ALL SIX auto cameras.

Runs the page's inline script in QuickJS with the six-camera auto-mode mocks
(auto_independent_harness / mini_app_auto_independent_harness preludes) plus a
Web Audio mock, and checks for both the GitHub Pages PWA and the Pickle mini-app page:

  - `newPhotoSoundToggle` default ON, `photoChimeLine` default 켜짐 + 딩동, on class
  - 🔊 새 사진 소리 test button unlocks AudioContext and plays 2 sine notes
    G5 (783.99Hz) -> B5 (987.77Hz) — distinct from the 8-oscillator discovery chime
  - a confirmed (>=70) auto result on COR2-A plays ONLY the 4-note discovery chime
    (8 oscs) and never fires the new-photo chime
  - same-3-files skip rings nothing (neither chime)
  - C2, C3, CCOR-1, CCOR-2, HI1-A each: when new photos are analyzed with NO confirmed
    candidate, the 2-note new-photo chime plays (G5 -> B5, pure sine), the discovery
    banner stays untouched, and `photoChimeLine` reports the arrival with the camera name
  - every auto-mode toggle ON calls unlockDiscoveryAudio() (AudioContext.resume)
  - new-photo sound toggle OFF/ON updates the status line and unlocks audio on ON

Usage: python3 tests/new_photo_chime_harness.py [path/to/index.html]
"""
import importlib.util
import json
import re
import sys
from pathlib import Path
from quickjs import Context

ROOT = Path(__file__).resolve().parent.parent
PAGE = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "index.html"


def load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "tests" / filename)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


AUDIO_OVERRIDE_SITE = r"""
globalThis.__forceScore = null;
(function () {
  const __orig = SohoCometEngine.analyzeFrames;
  SohoCometEngine.analyzeFrames = function (frames, cam, origSize, model, gapMin, gaps) {
    const r = __orig(frames, cam, origSize, model, gapMin, gaps);
    if (__forceScore !== null) {
      if (__forceScore >= 70) {
        r.candidates = [{
          score: __forceScore, cos_sun: 0.95, step_px: 10, speed_px_hr: 50, speed_plausibility: 1,
          pts_512: [[10, 10], [20, 20], [30, 30]], pts_orig: [[20, 20], [40, 40], [60, 60]],
          pts_1024: [[40, 40], [80, 80], [120, 120]],
          known_match: null, predicted_group: 'Kreutz-' + cam, group_similarity: 0.9,
          morphology: { comet_likeness: 0.8 }
        }];
      } else {
        r.candidates = [];
        r.weak_candidates = [{ score: __forceScore, speed_px_hr: 40, cos_sun: 0.8, predicted_group: 'weak-' + cam, pts_1024: [[1, 2], [3, 4], [5, 6]] }];
        r.weak_count = 1;
      }
    }
    return r;
  };
})();
"""

AUDIO_OVERRIDE_MINI = r"""
globalThis.__forceScore = null;
(function () {
  const __origMake = makeResult;
  globalThis.makeResult = function (cam, manual) {
    const r = __origMake(cam, manual);
    if (__forceScore !== null && !manual) {
      if (__forceScore >= 70) {
        r.candidates[0].score = __forceScore;
      } else {
        r.candidates = [];
        r.weak_candidates = [{ score: __forceScore, speed_px_hr: 40, cos_sun: 0.8, predicted_group: 'weak-' + cam, pts_1024: [[1, 2], [3, 4], [5, 6]] }];
        r.weak_count = 1;
      }
    }
    return r;
  };
})();
"""

EPILOGUE = r"""(async () => {
  const results = [];
  const check = (name, cond, extra) => results.push((cond ? 'PASS ' : 'FAIL ') + name + (extra ? ' :: ' + extra : ''));
  const E = __els;
  const A = __audio;
  const setToggle = (id, val) => { E[id].checked = val; E[id].dispatch('change'); };
  async function pump(n) { for (let i = 0; i < (n || 5); i++) await Promise.resolve(); }
  async function waitLine(cam, needles, max) {
    for (let i = 0; i < (max || 800); i++) {
      const t = E['autoLine' + cam].textContent;
      if (needles.every((s) => t.indexOf(s) >= 0)) return t;
      await Promise.resolve();
    }
    return E['autoLine' + cam].textContent;
  }

  // 0. defaults
  check('v15 new-photo sound toggle default ON', E.newPhotoSoundToggle.checked === true);
  check('v15 photo chime line default 켜짐 + 딩동', E.photoChimeLine.textContent.indexOf('📸 새 사진 알림음: 켜짐') >= 0 && E.photoChimeLine.textContent.indexOf('딩동') >= 0, E.photoChimeLine.textContent);
  check('v15 photo chime line has on class', E.photoChimeLine.classList.contains('on'));

  // 1. 🔊 새 사진 소리 test button: unlocks audio + 2-note G5 -> B5 soft sine
  E.testPhotoChimeBtn.dispatch('click');
  await pump(5);
  check('new photo test button unlocks AudioContext via resume()', A.resumes === 1 && A.lastCtx.state === 'running', 'resumes=' + A.resumes);
  check('new photo test chime plays 2 sine oscillators G5 -> B5', A.oscs.length === 2 && A.oscs[0].freq === 783.99 && A.oscs[1].freq === 987.77 && A.oscs.every((o) => o.type === 'sine'), JSON.stringify(A.oscs.map((o) => [o.type, o.freq])));
  check('new photo test button updates photo chime line', E.photoChimeLine.textContent.indexOf('새 사진 소리 테스트') >= 0 && E.photoChimeLine.textContent.indexOf('딩동') >= 0, E.photoChimeLine.textContent);

  // 2. Confirmed >=70 candidate (COR2-A): ONLY the 8-osc discovery chime, never the new-photo chime
  A.oscs.length = 0;
  __forceScore = 90;
  setToggle('autoCOR2A', true);
  let line = await waitLine('COR2A', ['분석 완료']);
  check('COR2A confirmed auto analysis finished', line.indexOf('분석 완료') >= 0 && line.indexOf('혜성 의심 후보 발견!') >= 0, line);
  check('confirmed candidate plays ONLY the 4-note discovery chime (8 oscs)', A.oscs.length === 8 && A.oscs.some((o) => o.freq === 523.25) && A.oscs.some((o) => o.freq === 1046.5), 'oscs=' + A.oscs.length);
  check('confirmed candidate does NOT trigger the new-photo chime line', E.photoChimeLine.textContent.indexOf('새 사진 도착') < 0, E.photoChimeLine.textContent);
  check('COR2A discovery banner shown', E.discoveryBanner.hidden === false && E.discoveryBanner.textContent.indexOf('COR2A') >= 0 && E.discoveryBanner.textContent.indexOf('90') >= 0, E.discoveryBanner.textContent);

  // 3. Same 3 files skip on COR2-A -> no chime at all (neither discovery nor new-photo)
  setToggle('autoCOR2A', false);
  setToggle('autoCOR2A', true);
  line = await waitLine('COR2A', ['변화 없음']);
  check('COR2A same 3 files skip works', line.indexOf('변화 없음') >= 0, line);
  check('same-3-files skip rings no chime (still 8 oscs)', A.oscs.length === 8, 'oscs=' + A.oscs.length);
  setToggle('autoCOR2A', false);

  // 4. The other five cameras: new photos analyzed with NO confirmed candidate -> G5->B5 new-photo chime each time
  const NO_CONFIRM_CAMS = ['C2', 'C3', 'CCOR1', 'CCOR2', 'HI1A'];
  const bannerBeforeNew = E.discoveryBanner.textContent;
  __forceScore = 55;
  for (let k = 0; k < NO_CONFIRM_CAMS.length; k++) {
    const cam = NO_CONFIRM_CAMS[k];
    const oscBefore = A.oscs.length;
    A.lastCtx.state = 'suspended';
    const resumesBefore = A.resumes;
    setToggle('auto' + cam, true);
    check(cam + ' auto toggle ON unlocks audio via resume()', A.resumes === resumesBefore + 1, 'resumes ' + resumesBefore + ' -> ' + A.resumes);
    line = await waitLine(cam, ['확실 후보 0개']);
    check(cam + ' new photos analyzed without confirmed candidate', line.indexOf('분석 완료') >= 0 && line.indexOf('확실 후보 0개') >= 0 && line.indexOf('혜성 의심 후보 발견!') < 0, line);
    const added = A.oscs.slice(oscBefore);
    check(cam + ' new-photo chime plays 2 sine notes G5 -> B5', added.length === 2 && added[0].freq === 783.99 && added[1].freq === 987.77 && added.every((o) => o.type === 'sine'), JSON.stringify(added.map((o) => [o.type, o.freq])));
    check(cam + ' new-photo chime never overlaps the discovery chime', A.oscs.length === oscBefore + 2, 'oscs=' + A.oscs.length);
    check(cam + ' photo chime line reports arrival with camera name', E.photoChimeLine.textContent.indexOf('새 사진 도착') >= 0 && E.photoChimeLine.textContent.indexOf(cam) >= 0, E.photoChimeLine.textContent);
    check(cam + ' arrival keeps the discovery banner unchanged', E.discoveryBanner.textContent === bannerBeforeNew, E.discoveryBanner.textContent);
    // same files again -> skip, no chime
    setToggle('auto' + cam, false);
    setToggle('auto' + cam, true);
    line = await waitLine(cam, ['변화 없음']);
    check(cam + ' same 3 files skip rings no chime', line.indexOf('변화 없음') >= 0 && A.oscs.length === oscBefore + 2, line + ' / oscs=' + A.oscs.length);
    setToggle('auto' + cam, false);
  }

  // 5. New-photo sound toggle OFF/ON: status line + audio unlock on ON
  A.lastCtx.state = 'suspended';
  const resumesOff = A.resumes;
  setToggle('newPhotoSoundToggle', false);
  check('new photo toggle OFF updates line, does not resume audio', E.photoChimeLine.textContent.indexOf('꺼짐') >= 0 && !E.photoChimeLine.classList.contains('on') && A.resumes === resumesOff, E.photoChimeLine.textContent);
  setToggle('newPhotoSoundToggle', true);
  check('new photo toggle ON unlocks audio via resume()', A.resumes === resumesOff + 1 && E.photoChimeLine.classList.contains('on') && E.photoChimeLine.textContent.indexOf('켜짐') >= 0, E.photoChimeLine.textContent);

  globalThis.__results = results;
  if (results.some((r) => r.indexOf('FAIL') === 0)) throw new Error('new photo chime test failed');
})();"""


def run_once(html: str, with_audio: bool = True):
    page_mode = "mini" if "api/analyze" in html else "site"
    scripts = re.findall(r"<script>(.*?)</script>", html, re.S)
    if not scripts:
        raise RuntimeError("inline script not found in index.html")
    src = scripts[-1]

    disc = load_module("discovery_chime_harness", "discovery_chime_harness.py")
    if page_mode == "mini":
        base = load_module("mini_app_auto_independent_harness", "mini_app_auto_independent_harness.py")
    else:
        base = load_module("auto_independent_harness", "auto_independent_harness.py")

    ctx = Context()
    ctx.eval(base.PRELUDE)
    ctx.eval(disc.AUDIO_PRELUDE)
    ctx.eval(AUDIO_OVERRIDE_MINI if page_mode == "mini" else AUDIO_OVERRIDE_SITE)
    ctx.eval(src)
    ctx.eval(EPILOGUE)
    err = None
    for _ in range(500000):
        try:
            if not ctx.execute_pending_job():
                break
        except Exception as e:  # noqa: BLE001
            err = str(e)
            break
    results = json.loads(ctx.eval("JSON.stringify(globalThis.__results || [])"))
    return results, err


def main() -> int:
    html = PAGE.read_text(encoding="utf-8")
    try:
        results, err = run_once(html)
    except Exception as e:  # noqa: BLE001
        print("eval error:", e, file=sys.stderr)
        return 1
    for r in results:
        print(r)
    failed = [r for r in results if not r.startswith("PASS")]
    print(f"{len(results) - len(failed)}/{len(results)} checks passed")
    if err:
        print("runtime error:", err, file=sys.stderr)
    return 1 if failed or not results or err else 0


if __name__ == "__main__":
    raise SystemExit(main())
