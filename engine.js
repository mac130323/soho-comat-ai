/*
 * SOHO 혜성 AI 탐색기 — 브라우저 분석 엔진
 *
 * Python 백엔드(app.py)의 탐지/점수 로직을 브라우저 JavaScript로 1:1 포팅한 엔진입니다.
 *   512x512 리사이즈 입력 → 3프레임 시간 중앙값 배경 차감 → 링 평균 제거(sharp map)
 *   → 로컬 피크 추출 → 3프레임 등속 직선 궤적 매칭 → 2000~2026년 4,409건 학습 모델로
 *   속도 하드컷 / 혜성군 유사도 / 형태(morph_model) / 배경 별 드리프트(+X) / 기등록 80건 대조.
 *
 * 외부 의존성 없음. DOM을 사용하지 않으므로 브라우저와 테스트(Node/QuickJS) 모두에서 동작합니다.
 */
(function (root, factory) {
  var engine = factory();
  if (typeof module === 'object' && module.exports) module.exports = engine;
  if (root) root.SohoCometEngine = engine;
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
  'use strict';

  // ---- Detection / scoring settings (512x512 analysis space) ----
  var PEAK_MIN_THR = 6.0;        // minimum sharp-peak threshold
  var PEAK_PCTL_K = 0.6;         // adaptive floor: 0.6 * (99.9th percentile of |sharp|)
  var MAX_PEAKS = { C2: 110, C3: 160 };   // peaks kept per frame (C3 has more point sources)
  var MAX_TRACKS = 400;          // tracks scored in detail
  var MIN_STEP_RATIO = 0.35;     // allow accelerating / uneven frame spacing
  var MAX_STEP_RATIO = 2.8;
  var ASSUMED_FRAME_GAP_MIN = 12.0;
  var CANDIDATE_MIN_SCORE = 70.0;   // confident candidates only; weaker tracks are hidden
  var WEAK_MIN_SCORE = 50.0;
  var MAX_CANDIDATES = 5;
  var MAX_WEAK = 10;              // top weak (<70) candidates returned for the expandable list
  var HARD_LO_FACTOR = 0.70;     // hard speed bound = factor * p0.5 of the 2000-2026 learned distribution
  var HARD_HI_FACTOR = 1.35;     // hard speed bound = factor * p99.5

  // ---- v16: dynamic background star drift (Common-motion Star Drift) for CCOR1/CCOR2/COR2A/HI1A ----
  // Cameras whose profile has star_angle_deg == 0 do not follow the LASCO +X rule. For those we
  // estimate the dominant 3-frame star motion vector from a weak-peak matching pass and classify
  // tracks that follow it (or the CCOR1 apparent horizontal star flow) as background stars.
  var STAR_WEAK_PCTL_K = 0.30;   // weak-peak pass threshold = max(PEAK_MIN_THR, 0.30 * p99.9)
  var STAR_WEAK_MAX_PEAKS = 400; // peaks kept per frame in the weak-peak pass
  var STAR_VEC_ANGLE_TOL = 15.0; // deg: members of one common-motion vector
  var STAR_VEC_SPEED_LO = 0.6;   // ±40% speed agreement (lower)
  var STAR_VEC_SPEED_HI = 1.6;   // ±40% speed agreement (upper)
  var STAR_VEC_STEP_TOL = 2.5;   // px: or |step - step| <= 2.5
  var STAR_VEC_MIN_SUPPORT = 3;  // at least 3 tracks share direction & speed
  var STAR_VEC_MAX_PERP = 1.0;   // straightness for star-flow seed tracks
  var STAR_VEC_MIN_COS = 0.97;
  var STAR_HORIZ_DY_MAX = 1.5;   // px per step: CCOR1 apparent horizontal star flow |dy| <= 1.5
  var STAR_HORIZ_SPEED_LO = 3.0; // px/h (1024-equivalent)
  var STAR_HORIZ_SPEED_HI = 14.0;
  var STAR_HORIZ_ANGLE_TOL = 20.0;       // deg: horizontal flow vs cluster vector
  var STAR_HORIZ_SPEED_RATIO_LO = 0.5;
  var STAR_HORIZ_SPEED_RATIO_HI = 1.8;
  var STAR_DRIFT_SCORE_MULT = 0.30;

  // ---- v18: FOV border / info-bar masking, compact-core validation, time-normalized star flow ----
  // FOV border: a peak whose r=10 px disk contains >= 15% dead black pixels (val <= 4) sits on
  // the black dead border of the field of view and is dropped from peak extraction.
  // CCOR1/CCOR2 (GOES-19 CCOR-1 / SOLAR-1 CCOR-2 JPEGs): bottom info bar + bottom FOV edge
  // guard zone (y >= floor(512 * 0.85) = 435) is excluded; their valid FOV also contains
  // zero-luma shadows (occulter pylon, dark streamer gaps), so the raw val<=4 neighbourhood
  // rule is NOT applied to CCOR1/CCOR2. All other cameras use the rule.
  var FOV_BORDER_RADIUS = 10;
  var FOV_BORDER_BLACK_VAL = 4.0;
  var FOV_BORDER_BLACK_FRAC = 0.15;
  var CCOR1_BOTTOM_BAR_FRAC = 0.85;
  var CCOR1_CAMERAS = { CCOR1: true, CCOR2: true };
  // Compact point-core validation (v18): per frame on the sharp (high-pass) map at the peak:
  //   local_snr_i = (3x3 max - median(ring 5..9 px)) / max(std(ring 5..9 px), 1.0)
  //   conc_i      = sum_pos(sharp, r <= 3 px) / sum_pos(sharp, r <= 9 px)
  // Pass = all 3 frames compact (min local_snr >= 3.0) AND mean conc >= 0.15.
  // Tracks that fail cannot be promoted to confident (>= 70): score capped at 69.0.
  var COMPACT_SNR_FLOOR = 1.0;
  var COMPACT_SNR_MIN = 3.0;
  var COMPACT_CONC_MIN = 0.15;
  var COMPACT_SCORE_CAP = 69.0;

  var FOV_DISK_OFFSETS = [];
  (function () {
    var r = FOV_BORDER_RADIUS;
    for (var dy = -r; dy <= r; dy++) for (var dx = -r; dx <= r; dx++) {
      if (dx * dx + dy * dy <= r * r) FOV_DISK_OFFSETS.push([dy, dx]);
    }
  })();
  var COMPACT_CORE_OFFSETS = [];
  for (var cdy = -1; cdy <= 1; cdy++) for (var cdx = -1; cdx <= 1; cdx++) COMPACT_CORE_OFFSETS.push([cdy, cdx]);
  var COMPACT_RING_OFFSETS = [];
  for (var rdy = -9; rdy <= 9; rdy++) for (var rdx = -9; rdx <= 9; rdx++) {
    var rr2 = rdx * rdx + rdy * rdy;
    if (rr2 >= 25 && rr2 <= 81) COMPACT_RING_OFFSETS.push([rdy, rdx]);
  }
  var COMPACT_CONC_NUM_OFFSETS = [];
  for (var ndy = -3; ndy <= 3; ndy++) for (var ndx = -3; ndx <= 3; ndx++) {
    if (ndx * ndx + ndy * ndy <= 9) COMPACT_CONC_NUM_OFFSETS.push([ndy, ndx]);
  }
  var COMPACT_CONC_OUT_OFFSETS = [];
  for (var ody = -9; ody <= 9; ody++) for (var odx = -9; odx <= 9; odx++) {
    if (odx * odx + ody * ody <= 81) COMPACT_CONC_OUT_OFFSETS.push([ody, odx]);
  }


  // ---- v14: normal consecutive-3 cadence (anti time-jump) ----
  // Nominal frame spacing per camera (minutes). A consecutive pair must fall within
  // [0.5 * nominal, 2.0 * nominal]; jumps outside that window are satellite data gaps.
  var NOMINAL_GAP_MIN = { C2: 12.0, C3: 12.0, CCOR1: 15.0, CCOR2: 15.0, COR2A: 15.0, HI1A: 40.0 };
  var CADENCE_GAP_FACTOR_LO = 0.5;
  var CADENCE_GAP_FACTOR_HI = 2.0;
  var CADENCE_RATIO_MAX = 2.0;   // max(gap12,gap23)/min(gap12,gap23) above this = non-uniform
  var CADENCE_PENALTY = 0.75;    // score multiplier when the frame cadence is non-uniform
  var CADENCE_WARNING = '⚠️ 비정상 시간 점프(프레임 간격 불균일) — 확실 후보 승격 점수 감점';
  var WAITING_MESSAGE = '⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중';

  // Fallbacks if the learned model is missing (values learned from 2000-2026 Sungrazer data, 1024-px/hr).
  // Geometry values are in the 512x512 analysis space; model.cameras overrides them when present.
  //   cx/cy      : Sun centre (for cos_sun / r_start)
  //   mask_cx/cy : centre of the annulus mask (same as Sun centre except HI1-A, Sun is off-frame)
  //   qcx/qcy    : quadrant origin (image centre)
  //   gap_min    : nominal frame gap (minutes) used for the px/h conversion
  var CAM_FALLBACK = {
    C2: { inner: 90.0, outer: 360.0, cx: 256.0, cy: 256.0, mask_cx: 256.0, mask_cy: 256.0, qcx: 256.0, qcy: 256.0,
          gap_min: 12.0, max_peaks: 110, min_cos_turn: 0.95, max_perp: 1.6,
          speed_lo: 24.8, speed_hi: 147.6, star_speed: [5.0, 34.0], star_angle_deg: 12.5,
          text_boxes: [[0, 489, 256, 512]] },
    C3: { inner: 46.0, outer: 270.0, cx: 256.0, cy: 256.0, mask_cx: 256.0, mask_cy: 256.0, qcx: 256.0, qcy: 256.0,
          gap_min: 12.0, max_peaks: 160, min_cos_turn: 0.90, max_perp: 1.3,
          speed_lo: 3.5, speed_hi: 26.7, star_speed: [1.5, 14.0], star_angle_deg: 12.5,
          text_boxes: [[0, 489, 256, 512]] },
    CCOR1: { inner: 36.5, outer: 226.0, cx: 253.7, cy: 254.4, mask_cx: 253.7, mask_cy: 254.4, qcx: 253.7, qcy: 254.4,
             gap_min: 15.0, max_peaks: 130, min_cos_turn: 0.93, max_perp: 1.5,
             speed_lo: 0.95, speed_hi: 25.3, star_speed: [0.0, 2.0], star_angle_deg: 0.0,
             text_boxes: [[0, 0, 110, 24], [395, 0, 512, 44], [0, 484, 150, 512], [440, 480, 512, 512]] },
    CCOR2: { inner: 37.4, outer: 206.0, cx: 253.2, cy: 257.0, mask_cx: 253.2, mask_cy: 257.0, qcx: 253.2, qcy: 257.0,
             gap_min: 15.0, max_peaks: 130, min_cos_turn: 0.93, max_perp: 1.5,
             speed_lo: 1.25, speed_hi: 24.2, star_speed: [0.0, 2.0], star_angle_deg: 0.0,
             text_boxes: [[0, 0, 110, 24], [395, 0, 512, 44], [0, 484, 150, 512], [440, 480, 512, 512]] },
    COR2A: { inner: 40.0, outer: 252.0, cx: 253.8, cy: 256.4, mask_cx: 253.8, mask_cy: 256.4, qcx: 253.8, qcy: 256.4,
             gap_min: 15.0, max_peaks: 130, min_cos_turn: 0.92, max_perp: 1.5,
             speed_lo: 8.4, speed_hi: 56.0, star_speed: [0.0, 3.0], star_angle_deg: 0.0,
             text_boxes: [[0, 476, 215, 512], [345, 476, 512, 512]] },
    HI1A: { inner: 0.0, outer: 400.0, cx: 614.0, cy: 256.0, mask_cx: 256.0, mask_cy: 256.0, qcx: 256.0, qcy: 256.0,
            gap_min: 40.0, max_peaks: 150, min_cos_turn: 0.88, max_perp: 1.8,
            speed_lo: 3.4, speed_hi: 22.5, star_speed: [1.0, 6.0], star_angle_deg: 0.0,
            text_boxes: [[0, 476, 250, 512], [345, 476, 512, 512]] }
  };

  var CAM_ALIASES = {
    C2: 'C2', C3: 'C3', CCOR1: 'CCOR1', CCOR2: 'CCOR2', COR2A: 'COR2A', COR2: 'COR2A', HI1A: 'HI1A', HI1: 'HI1A',
    H1A: 'HI1A', H1: 'HI1A', LASCOC2: 'C2', LASCOSC3: 'C3', CCOR: 'CCOR1', COR2B: 'COR2B', HI1B: 'HI1B'
  };
  var CAM_PROFILE_KEYS = ['inner', 'outer', 'cx', 'cy', 'mask_cx', 'mask_cy', 'qcx', 'qcy', 'gap_min', 'max_peaks',
    'min_cos_turn', 'max_perp', 'star_angle_deg', 'speed_lo', 'speed_hi', 'star_speed', 'text_boxes'];

  // Map Sungrazer / UI camera spellings (CCOR-1, COR2-A, HI1-A, ...) to a canonical camera key.
  function normalizeCamera(cam) {
    var s = String(cam === undefined || cam === null ? 'C2' : cam).replace(/[^0-9A-Za-z]/g, '').toUpperCase();
    if (Object.prototype.hasOwnProperty.call(CAM_ALIASES, s)) return CAM_ALIASES[s];
    if (s.indexOf('CCOR') === 0) return s.slice(-1) === '1' ? 'CCOR1' : 'CCOR2';
    if (s.indexOf('COR2') === 0) return (s.slice(-1) === 'A' || s === 'COR2') ? 'COR2A' : 'COR2B';
    if (s.indexOf('HI1') === 0 || s === 'H1A') return s.slice(-1) === 'B' ? 'HI1B' : 'HI1A';
    return 'C2';
  }

  var W = 512, H = 512, NPIX = W * H;

  // ------------------------------------------------------------------------
  // v14: frame timestamp / normal consecutive-3 cadence helpers
  // ------------------------------------------------------------------------

  // File names: SOHO 20261221_0036_c2_1024.jpg, SWPC 20261221_0030_ccor1_1024by960.jpg,
  // SECCHI 20261218_220831_dbc2A.png -> UTC epoch milliseconds, or null.
  function parseFrameTime(name) {
    var m = /^(\d{4})(\d{2})(\d{2})_(\d{2})(\d{2})(\d{2})?/.exec(String(name === undefined || name === null ? '' : name));
    if (!m) return null;
    return Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], m[6] ? +m[6] : 0);
  }

  function fmtHHMMUTC(ms) {
    var d = new Date(ms);
    var p = function (n) { return String(n).padStart(2, '0'); };
    return p(d.getUTCHours()) + ':' + p(d.getUTCMinutes());
  }

  function nominalGapMin(camera) {
    var cam = normalizeCamera(camera);
    return Object.prototype.hasOwnProperty.call(NOMINAL_GAP_MIN, cam) ? NOMINAL_GAP_MIN[cam] : ASSUMED_FRAME_GAP_MIN;
  }

  /**
   * Pick the most recent NORMAL consecutive 3 frames from a chronological file-name list.
   * Two adjacent gaps must each fall in [0.5, 2.0] * nominal gap for the camera
   * (C2/C3 6-24 min, CCOR1/CCOR2/COR2A 7.5-30 min, HI1A 20-80 min).
   * If the newest frames sit after a data gap, the previous normal triple is kept
   * (status 'gap_jump'); if the whole list has no normal triple, status 'waiting'.
   * Returns { ok, status, camera, files, indices, nominal_gap_min, allowed_gap_min, gaps_min,
   *           latest, latest_time, skipped_count, message }.
   */
  function pickConsecutive3(names, camera) {
    var cam = normalizeCamera(camera);
    var nominal = nominalGapMin(cam);
    var lo = nominal * CADENCE_GAP_FACTOR_LO;
    var hi = nominal * CADENCE_GAP_FACTOR_HI;
    var list = [];
    var src = names || [];
    for (var k = 0; k < src.length; k++) {
      var t = parseFrameTime(src[k]);
      if (t !== null) list.push({ name: String(src[k]), t: t });
    }
    list.sort(function (a, b) { return a.t - b.t; });
    var uniq = [];
    for (k = 0; k < list.length; k++) {
      if (!uniq.length || list[k].t !== uniq[uniq.length - 1].t) uniq.push(list[k]);
    }
    var res = {
      ok: false, status: 'waiting', camera: cam, files: [], indices: null,
      nominal_gap_min: nominal, allowed_gap_min: [lo, hi], gaps_min: null,
      latest: uniq.length ? uniq[uniq.length - 1].name : null,
      latest_time: uniq.length ? fmtHHMMUTC(uniq[uniq.length - 1].t) : null,
      skipped_count: 0, message: WAITING_MESSAGE
    };
    for (var i = uniq.length - 3; i >= 0; i--) {
      var g1 = (uniq[i + 1].t - uniq[i].t) / 60000.0;
      var g2 = (uniq[i + 2].t - uniq[i + 1].t) / 60000.0;
      if (g1 >= lo && g1 <= hi && g2 >= lo && g2 <= hi) {
        res.ok = true;
        res.files = [uniq[i].name, uniq[i + 1].name, uniq[i + 2].name];
        res.indices = [i, i + 1, i + 2];
        res.gaps_min = [pyRound(g1, 2), pyRound(g2, 2)];
        res.skipped_count = uniq.length - (i + 3);
        if (i + 2 === uniq.length - 1) {
          res.status = 'ok';
          res.message = '';
        } else {
          res.status = 'gap_jump';
          res.message = '⏳ 위성 수신 갭 감지 (최신 ' + res.latest_time + ' · 연속 3장 대기 중, 직전 연속 3장 유지)';
        }
        return res;
      }
    }
    return res;
  }

  // Adjacent gaps (minutes) of a chosen 3-file triple -> [gap12, gap23], or [null, null].
  function frameGapsMin(names) {
    var arr = names || [];
    if (arr.length !== 3) return [null, null];
    var t0 = parseFrameTime(arr[0]), t1 = parseFrameTime(arr[1]), t2 = parseFrameTime(arr[2]);
    if (t0 === null || t1 === null || t2 === null) return [null, null];
    return [pyRound((t1 - t0) / 60000.0, 2), pyRound((t2 - t1) / 60000.0, 2)];
  }

  /**
   * v14 cadence guard for manual/general analysis: a frame gap above 2x the camera's nominal
   * gap, or gap12/gap23 ratio above 2.0, marks the run as a time jump (is_uniform_cadence=false)
   * and discounts candidate scores so noise cannot be promoted to a confident (70+) candidate.
   */
  function evaluateCadence(gapMin, camera, gap12, gap23) {
    var nominal = nominalGapMin(camera);
    function toNum(v) {
      if (v === undefined || v === null || v === '') return null;
      var x = parseFloat(v);
      return isFinite(x) ? x : null;
    }
    var eff = toNum(gapMin);
    var g12 = toNum(gap12);
    var g23 = toNum(gap23);
    var ratioRaw = null;
    if (g12 !== null && g23 !== null && g12 > 0 && g23 > 0) {
      ratioRaw = Math.max(g12, g23) / Math.min(g12, g23);
    }
    var nonuniform = false;
    if (eff !== null && eff > CADENCE_GAP_FACTOR_HI * nominal) nonuniform = true;
    if (ratioRaw !== null && ratioRaw > CADENCE_RATIO_MAX) nonuniform = true;
    return {
      is_uniform: !nonuniform,
      nominal: nominal,
      penalty: nonuniform ? CADENCE_PENALTY : 1.0,
      warning: nonuniform ? CADENCE_WARNING : '',
      gap12: g12, gap23: g23,
      ratio: ratioRaw === null ? null : pyRound(ratioRaw, 2)
    };
  }

  // ------------------------------------------------------------------------
  // Small numeric helpers (match Python/numpy semantics)
  // ------------------------------------------------------------------------

  // Python-style round(x, nd): round the exact binary double to the nearest nd-decimal value
  // (toFixed rounds by the exact double value, matching Python's round for non-tie values;
  //  Python's ties-to-even case practically never happens for the scaled values used here).
  function pyRound(x, nd) {
    nd = nd || 0;
    if (!isFinite(x)) return x;
    return Number(x.toFixed(nd));
  }
  function clamp(x, lo, hi) { return x < lo ? lo : (x > hi ? hi : x); }
  function medianOf(arr) {
    if (!arr.length) return 0;
    var s = Array.prototype.slice.call(arr).sort(function (a, b) { return a - b; });
    var n = s.length;
    if (n % 2) return s[(n - 1) / 2];
    return 0.5 * (s[n / 2 - 1] + s[n / 2]);
  }
  // numpy.percentile(..., method="linear") on an ascending sorted array
  function percentileLinear(sorted, q) {
    var n = sorted.length;
    if (!n) return NaN;
    var pos = (q / 100) * (n - 1);
    var lo = Math.floor(pos), hi = Math.ceil(pos);
    if (lo === hi) return sorted[lo];
    return sorted[lo] + (sorted[hi] - sorted[lo]) * (pos - lo);
  }

  // ------------------------------------------------------------------------
  // Learned-model helpers
  // ------------------------------------------------------------------------

  function modelInfo(model) {
    if (!model) return { learned_count: 0, groups: [], trained: false };
    var meta = model.meta || {};
    var ps = model.patch_stats || {};
    var mm = ps.morph_model || {};
    return {
      learned_count: parseInt(model.learned_count || 0, 10),
      groups: model.groups || [],
      distinct_comets: (meta.distinct_comets !== undefined) ? meta.distinct_comets : parseInt(model.learned_count || 0, 10),
      years_covered: meta.years_covered || '',
      by_camera: meta.by_camera || {},
      by_camera_total: meta.learned_by_camera_total || meta.by_camera || {},
      camera_years: meta.camera_years || {},
      cameras_supported: meta.cameras_supported || Object.keys(CAM_FALLBACK),
      stereo_confirmations: meta.stereo_confirmations || {},
      learned_count_total: (meta.learned_count_total !== undefined) ? meta.learned_count_total : parseInt(model.learned_count || 0, 10),
      by_group: meta.by_group || {},
      reports_scanned: meta.reports_scanned || 0,
      xy_files_downloaded: meta.xy_files_downloaded || 0,
      patch_comets: meta.patch_comets || 0,
      patch_frames: meta.patch_frames || 0,
      cosmic_ray_patches: meta.cosmic_ray_patches || 0,
      star_patches: meta.star_patches || 0,
      endorsed_comets: meta.endorsed_comets || 0,
      morph_auc: (mm.loro_auc !== undefined) ? mm.loro_auc : null,
      morph_auc_cam: mm.cam_auc || {},
      generated_at: meta.generated_at || '',
      trained: true
    };
  }

  function camCfg(camera, model, gapMin) {
    var fb = CAM_FALLBACK[camera] || CAM_FALLBACK.C2;
    var cfg = {};
    for (var k in fb) {
      if (!Object.prototype.hasOwnProperty.call(fb, k)) continue;
      var v = fb[k];
      if (Array.isArray(v)) {
        cfg[k] = v.map(function (x) { return Array.isArray(x) ? x.slice() : x; });
      } else {
        cfg[k] = v;
      }
    }
    var prof = (((model || {}).cameras || {})[camera]) || {};
    for (var i = 0; i < CAM_PROFILE_KEYS.length; i++) {
      var pk = CAM_PROFILE_KEYS[i];
      if (Object.prototype.hasOwnProperty.call(prof, pk)) {
        var pv = prof[pk];
        if (Array.isArray(pv)) {
          cfg[pk] = pv.map(function (x) { return Array.isArray(x) ? x.slice() : x; });
        } else {
          cfg[pk] = pv;
        }
      }
    }
    var floatKeys = ['cx', 'cy', 'mask_cx', 'mask_cy', 'qcx', 'qcy', 'inner', 'outer', 'gap_min', 'min_cos_turn',
      'max_perp', 'star_angle_deg', 'speed_lo', 'speed_hi'];
    for (i = 0; i < floatKeys.length; i++) cfg[floatKeys[i]] = parseFloat(cfg[floatKeys[i]]);
    cfg.max_peaks = parseInt(cfg.max_peaks, 10);
    var ov = (((model || {}).overall_stats || {})[camera] || {}).speed_px_hr || null;
    if (ov) {
      try {
        cfg.speed_lo = pyRound(HARD_LO_FACTOR * parseFloat(ov['p0.5']), 2);
        cfg.speed_hi = pyRound(HARD_HI_FACTOR * parseFloat(ov['p99.5']), 2);
      } catch (e) { /* keep fallback */ }
    }
    var sd = ((model || {}).star_drift || {})[camera] || {};
    if (sd.speed_px_hr_range) {
      cfg.star_speed = [parseFloat(sd.speed_px_hr_range[0]), parseFloat(sd.speed_px_hr_range[1])];
    }
    if (gapMin !== undefined && gapMin !== null && gapMin !== '') {
      var g = parseFloat(gapMin);
      if (isFinite(g) && g >= 1.0) cfg.gap_min = pyRound(g, 3);
    }
    // step bounds in 512 analysis space: speed_hr = step_512 * 2 * (60 / gap)
    var conv = 2.0 * (60.0 / cfg.gap_min);
    cfg.min_step = Math.max(0.15, cfg.speed_lo / conv);
    cfg.max_step = cfg.speed_hi / conv;
    return cfg;
  }

  function smooth3(a) {
    var out = new Float32Array(NPIX);
    for (var y = 0; y < H; y++) {
      var ym = (y > 0 ? y - 1 : 0) * W;
      var y0 = y * W;
      var yp = (y < H - 1 ? y + 1 : H - 1) * W;
      for (var x = 0; x < W; x++) {
        var xm = x > 0 ? x - 1 : 0;
        var xp = x < W - 1 ? x + 1 : W - 1;
        out[y0 + x] = (
          a[ym + xm] + 2 * a[ym + x] + a[ym + xp] +
          2 * a[y0 + xm] + 4 * a[y0 + x] + 2 * a[y0 + xp] +
          a[yp + xm] + 2 * a[yp + x] + a[yp + xp]
        ) / 16.0;
      }
    }
    return out;
  }

  // Precompute 21x21 patch geometry (half = 10)
  var PATCH_HALF = 10, PATCH_SIDE = 2 * PATCH_HALF + 1, PATCH_N = PATCH_SIDE * PATCH_SIDE;
  var P_DX = new Float64Array(PATCH_N), P_DY = new Float64Array(PATCH_N), P_RR = new Float64Array(PATCH_N);
  var P_M2 = new Uint8Array(PATCH_N);       // rr <= 2
  var P_RING = new Uint8Array(PATCH_N);     // 7 <= rr <= 10
  var P_RING1 = new Uint8Array(PATCH_N);    // 0.9 <= rr <= 1.5
  var P_R4 = new Uint8Array(PATCH_N);       // rr <= 4
  var P_R5 = new Uint8Array(PATCH_N);       // rr <= 5
  var P_WING = new Uint8Array(PATCH_N);     // 2 < rr <= 5
  var P_OUTER = new Uint8Array(PATCH_N);    // 5 < rr <= 10
  var P_RING_IDX = [], P_RING1_IDX = [], P_R4_IDX = [], P_R5_IDX = [];
  (function initPatchGeometry() {
    var k = 0;
    for (var dy = -PATCH_HALF; dy <= PATCH_HALF; dy++) {
      for (var dx = -PATCH_HALF; dx <= PATCH_HALF; dx++, k++) {
        var rr = Math.sqrt(dx * dx + dy * dy);
        P_DX[k] = dx; P_DY[k] = dy; P_RR[k] = rr;
        if (rr <= 2) P_M2[k] = 1;
        if (rr >= 7 && rr <= 10) { P_RING[k] = 1; P_RING_IDX.push(k); }
        if (rr >= 0.9 && rr <= 1.5) { P_RING1[k] = 1; P_RING1_IDX.push(k); }
        if (rr <= 4) { P_R4[k] = 1; P_R4_IDX.push(k); }
        if (rr <= 5) { P_R5[k] = 1; P_R5_IDX.push(k); }
        if (rr > 2 && rr <= 5) P_WING[k] = 1;
        if (rr > 5 && rr <= 10) P_OUTER[k] = 1;
      }
    }
  })();

  /**
   * 21x21 patch features around a candidate point (512 analysis space).
   * Used both on the raw grayscale frame (imgs) and on the sharp/diff map (sharp_maps).
   * Learned from 140 real comet patches vs 1,710 cosmic-ray + 875 star patches (2000-2026).
   */
  function patchFeats2(arr, x, y) {
    var half = PATCH_HALF;
    var cx = pyRound(x, 0), cy = pyRound(y, 0);
    if (cx < half || cy < half || cx >= W - half || cy >= H - half) return null;
    var res = new Float64Array(PATCH_N);
    var ringVals = new Array(P_RING_IDX.length);
    var k = 0, ri = 0;
    for (var dy = -half; dy <= half; dy++) {
      var row = (cy + dy) * W + cx;
      for (var dx = -half; dx <= half; dx++, k++) {
        var v = arr[row + dx];
        res[k] = v;
        if (P_RING[k]) ringVals[ri++] = v;
      }
    }
    var bg = medianOf(ringVals);
    var dev = new Array(ringVals.length);
    for (var i = 0; i < ringVals.length; i++) dev[i] = Math.abs(ringVals[i] - bg);
    var noise = Math.max(1.4826 * medianOf(dev), 0.5);
    for (k = 0; k < PATCH_N; k++) res[k] = res[k] - bg;

    // peak within rr <= 2
    var peak = -Infinity, iy = 0, ix = 0;
    for (k = 0; k < PATCH_N; k++) {
      if (P_M2[k] && res[k] > peak) { peak = res[k]; iy = Math.floor(k / PATCH_SIDE); ix = k % PATCH_SIDE; }
    }
    if (!(peak > 0)) return null;

    var t035 = Math.max(0.35 * peak, noise);
    var t050 = Math.max(0.5 * peak, noise);
    var area035 = 0, area050 = 0;
    var core2 = 0, wing = 0, outer = 0;
    var wsum = 0, wsumx = 0, wsumy = 0;
    for (k = 0; k < PATCH_N; k++) {
      var r = res[k];
      if (r >= t035) area035++;
      if (r >= t050) area050++;
      var w = r - noise; if (w < 0) w = 0;
      if (P_M2[k]) core2 += w;
      if (P_WING[k]) wing += w;
      if (P_OUTER[k]) outer += w;
      if (P_R5[k]) {
        wsum += w; wsumx += w * P_DX[k]; wsumy += w * P_DY[k];
      }
    }
    var outer_core = outer / Math.max(core2, 1e-3);
    var wing_core = wing / Math.max(core2, 1e-3);
    var elong = 1.0, sig_maj = 0.0, sig_min = 0.0;
    var tot = wsum;
    if (tot > 1e-6) {
      var mx = wsumx / tot, my = wsumy / tot;
      var sxx = 0, syy = 0, sxy = 0;
      for (j = 0; j < P_R5_IDX.length; j++) {
        var idx5 = P_R5_IDX[j];
        var w5 = res[idx5] - noise; if (w5 < 0) w5 = 0;
        var ddx5 = P_DX[idx5] - mx, ddy5 = P_DY[idx5] - my;
        sxx += w5 * ddx5 * ddx5; syy += w5 * ddy5 * ddy5; sxy += w5 * ddx5 * ddy5;
      }
      sxx /= tot; syy /= tot; sxy /= tot;
      var tr = sxx + syy;
      var det = sxx * syy - sxy * sxy;
      var disc = Math.sqrt(Math.max(tr * tr / 4 - det, 0.0));
      sig_maj = Math.sqrt(Math.max(tr / 2 + disc, 0.0));
      sig_min = Math.sqrt(Math.max(tr / 2 - disc, 1e-6));
      elong = sig_maj / Math.max(sig_min, 0.1);
    }
    var nb = [];
    var nbrs = [[-1, 0], [1, 0], [0, -1], [0, 1]];
    for (var q = 0; q < 4; q++) {
      var ny = iy + nbrs[q][0], nx2 = ix + nbrs[q][1];
      if (ny >= 0 && ny < PATCH_SIDE && nx2 >= 0 && nx2 < PATCH_SIDE) {
        nb.push(Math.max(res[ny * PATCH_SIDE + nx2], 0.0));
      }
    }
    var neighbor = 0.0;
    if (nb.length) {
      var ns = 0; for (var j = 0; j < nb.length; j++) ns += nb[j];
      neighbor = (ns / nb.length) / Math.max(peak, 1e-3);
    }
    var ring1Sum = 0, ring1Pos = 0;
    for (j = 0; j < P_RING1_IDX.length; j++) {
      var rv = res[P_RING1_IDX[j]];
      if (rv > 0) ring1Sum += rv;
      ring1Pos++;
    }
    var ring1_ratio = ring1Pos ? (ring1Sum / ring1Pos) / Math.max(peak, 1e-3) : 0.0;
    var pos_flux = 0;
    for (j = 0; j < P_R4_IDX.length; j++) {
      var pv = res[P_R4_IDX[j]];
      if (pv > 0) pos_flux += pv;
    }
    var peak_frac = peak / Math.max(pos_flux, 1e-3);

    return {
      snr: pyRound(peak / noise, 2),
      'area_0.35': area035,
      'area_0.5': area050,
      outer_core: pyRound(outer_core, 3),
      wing_core: pyRound(wing_core, 3),
      elong: pyRound(elong, 2),
      sig_maj: pyRound(sig_maj, 4),
      sig_min: pyRound(sig_min, 4),
      neighbor: pyRound(neighbor, 2),
      ring1: pyRound(ring1_ratio, 2),
      peak_frac: pyRound(peak_frac, 4)
    };
  }

  function morphVector(f_raw, f_sharp) {
    return [
      0.5 * (Math.log(f_raw['area_0.35'] + 1.0) + Math.log(f_sharp['area_0.35'] + 1.0)),
      0.5 * (Math.log(f_raw['area_0.5'] + 1.0) + Math.log(f_sharp['area_0.5'] + 1.0)),
      Math.log(f_sharp.sig_maj + 0.01),
      f_sharp.elong,
      0.5 * (f_raw.peak_frac + f_sharp.peak_frac),
      Math.log(Math.min(f_sharp.outer_core, 100.0) + 1.0)
    ];
  }

  function morphLogit(vec, mm) {
    var mean = mm.mean || [], std = mm.std || [], w = mm.weights || [];
    var b = parseFloat(mm.bias || 0.0);
    if (w.length !== vec.length || mean.length !== vec.length || std.length !== vec.length) return 0.0;
    var z = b;
    for (var i = 0; i < w.length; i++) z += w[i] * (vec[i] - mean[i]) / (std[i] + 1e-6);
    return Math.max(-30.0, Math.min(30.0, z));
  }

  // Balanced logistic model learned on real comet patches vs cosmic-ray/star patches.
  function morphCometLikeness(pairs, mm) {
    if (!pairs || !pairs.length || !mm || !mm.weights || !mm.weights.length) return 0.5;
    var s = 0.0, used = 0;
    for (var i = 0; i < pairs.length; i++) {
      var z = morphLogit(morphVector(pairs[i][0], pairs[i][1]), mm);
      s += 1.0 / (1.0 + Math.exp(-z));
      used++;
    }
    return used ? s / used : 0.5;
  }

  // Plausibility of a 1024-px/hr speed against the 2000-2026 learned distribution.
  // Returns [plausibility 0..1, hard_ok]. Outside [0.70*p0.5, 1.35*p99.5] the candidate is rejected.
  function speedPlausibility(camera, speed_hr, model) {
    var ov = (((model || {}).overall_stats || {})[camera] || {}).speed_px_hr;
    if (!ov) {
      var fb = CAM_FALLBACK[camera] || CAM_FALLBACK.C2;
      if (speed_hr < fb.speed_lo || speed_hr > fb.speed_hi) return [0.0, false];
      return [1.0, true];
    }
    var hard_lo = HARD_LO_FACTOR * parseFloat(ov['p0.5']);
    var hard_hi = HARD_HI_FACTOR * parseFloat(ov['p99.5']);
    if (speed_hr < hard_lo || speed_hr > hard_hi) return [0.0, false];
    var p5 = parseFloat(ov['p5']), p95 = parseFloat(ov['p95']);
    if (p5 <= speed_hr && speed_hr <= p95) return [1.0, true];
    if (speed_hr < p5) {
      var f = (speed_hr - parseFloat(ov['p0.5'])) / Math.max(p5 - parseFloat(ov['p0.5']), 1e-6);
      return [Math.max(0.25, Math.min(1.0, 0.25 + 0.75 * f)), true];
    }
    var f2 = (parseFloat(ov['p99.5']) - speed_hr) / Math.max(parseFloat(ov['p99.5']) - p95, 1e-6);
    return [Math.max(0.25, Math.min(1.0, 0.25 + 0.75 * f2)), true];
  }

  // Compare a candidate track with learned per-group (2000-2026) trajectory/speed statistics.
  // mixture_similarity weights each group by its real share of the population (Kreutz ~80%, ...).
  function groupSimilarities(camera, cos_sun, speed_hr, r_start, quadrant, model) {
    var gstats = ((model || {}).group_stats || {})[camera] || {};
    var sims = {};
    var total_n = 0;
    var keys = Object.keys(gstats);
    for (var gi = 0; gi < keys.length; gi++) {
      var g = keys[gi], st = gstats[g];
      if (g === 'Unknown') continue;
      var z_cos = (cos_sun - st.cos_sun.median) / Math.max(st.cos_sun.sigma, 0.08);
      var z_r = (r_start - st.r_start.median) / Math.max(st.r_start.sigma, 60.0);
      var z_sp = (Math.log(Math.max(speed_hr, 0.5)) - st.log_speed_px_hr.median) / Math.max(st.log_speed_px_hr.sigma, 0.30);
      var qfrac = parseFloat((st.quadrants || {})[quadrant] || 0.0);
      var sim = Math.exp(-0.5 * (z_cos * z_cos + 0.25 * z_r * z_r + 0.25 * z_sp * z_sp));
      sim *= (0.75 + 0.5 * qfrac);
      var spw = st.speed_px_hr;
      if (spw) {
        if (speed_hr < (spw['p0.5'] !== undefined ? parseFloat(spw['p0.5']) : 0.0) * 0.8 ||
            speed_hr > (spw['p99.5'] !== undefined ? parseFloat(spw['p99.5']) : 1e9) * 1.3) {
          sim *= 0.25;
        }
      }
      sims[g] = pyRound(Math.max(0.0, Math.min(1.0, sim)), 3);
      total_n += parseInt(st.n || 0, 10);
    }
    var simKeys = Object.keys(sims);
    if (!simKeys.length) return ['Unknown', 0.0, {}, 0.0];
    var pg = simKeys[0];
    for (var i = 1; i < simKeys.length; i++) if (sims[simKeys[i]] > sims[pg]) pg = simKeys[i];
    var mix = 0.0;
    if (total_n > 0) {
      for (i = 0; i < simKeys.length; i++) {
        var gg = simKeys[i];
        var n_g = parseInt(gstats[gg].n || 0, 10);
        mix += (n_g / total_n) * sims[gg];
      }
    }
    return [pg, sims[pg], sims, pyRound(Math.max(0.0, Math.min(1.0, mix)), 3)];
  }

  function segPointDist(px, py, ax, ay, bx, by) {
    var vx = bx - ax, vy = by - ay;
    var L2 = vx * vx + vy * vy;
    if (L2 < 1e-9) return Math.hypot(px - ax, py - ay);
    var t = Math.max(0.0, Math.min(1.0, ((px - ax) * vx + (py - ay) * vy) / L2));
    return Math.hypot(px - (ax + t * vx), py - (ay + t * vy));
  }

  // Cross-check a candidate against recent normalized 2026 reports (1024 UL polylines).
  // The image carries no usable date, so the match uses track geometry only.
  function knownMatch(cand, model, camera, orig_size) {
    var comets = (model || {}).comets || [];
    var pts = cand.pts_512 || [];
    if (pts.length < 2 || !comets.length) return null;
    var k = 1024.0 / 512.0;
    var c1024 = [];
    for (var i = 0; i < pts.length; i++) c1024.push([pts[i][0] * k, pts[i][1] * k]);
    var cdx = c1024[c1024.length - 1][0] - c1024[0][0];
    var cdy = c1024[c1024.length - 1][1] - c1024[0][1];
    var clen = Math.hypot(cdx, cdy) + 1e-6;
    var cspeed = parseFloat(cand.speed_px_hr || 0.0) || 0.0;
    var ccos = parseFloat(cand.cos_sun || 0.0) || 0.0;
    var best = null, best_d = 1e9;
    for (var ci = 0; ci < comets.length; ci++) {
      var cm = comets[ci];
      if (cm.camera && cm.camera !== camera) continue;
      var rp = cm.pts || [];
      if (rp.length < 2) continue;
      var rdx = rp[rp.length - 1][0] - rp[0][0];
      var rdy = rp[rp.length - 1][1] - rp[0][1];
      var rlen = Math.hypot(rdx, rdy) + 1e-6;
      var dir_cos = (cdx * rdx + cdy * rdy) / (clen * rlen);
      if (dir_cos < 0.92) continue;
      if (Math.abs(parseFloat(cm.cos_sun || 0.0) - ccos) > 0.15) continue;
      var rs = parseFloat(cm.speed_px_hr || 0.0) || 0.0;
      if (rs > 0 && cspeed > 0 && !(0.65 <= cspeed / rs && cspeed / rs <= 1.5)) continue;
      var d = 1e9;
      for (var pi = 0; pi < c1024.length; pi++) {
        var p = c1024[pi];
        for (var ai = 0; ai < rp.length - 1; ai++) {
          var a = rp[ai], b = rp[ai + 1];
          var dd = segPointDist(p[0], p[1], a[0], a[1], b[0], b[1]);
          if (dd < d) d = dd;
        }
      }
      if (d < best_d) { best_d = d; best = cm; }
    }
    if (best !== null && best_d < 40.0) {
      return {
        title: best.id || '',
        contributor: best.contributor || '',
        date: best.date || '',
        group: best.group || '',
        distance_px: pyRound(best_d, 1)
      };
    }
    return null;
  }

  // ------------------------------------------------------------------------
  // v16: dynamic background star drift helpers (mirror app.py)
  // ------------------------------------------------------------------------

  function angDiffDeg(a, b) {
    return Math.abs((((a - b + 180.0) % 360.0 + 360.0) % 360.0) - 180.0);
  }

  // All 3-frame peak chains from the weak peak sets (same geometric rules as raw_tracks).
  // Returns [x0, y0, x1, y1, x2, y2, s1, l2, perp, cosang] in P0 -> P1 -> P2 ascending order.
  function matchWeakTracks(P0, P1, P2, min_step, max_step, min_cos_turn, max_perp) {
    var out = [];
    if (!(P0.xs.length && P1.xs.length && P2.xs.length)) return out;
    for (var i0 = 0; i0 < P0.xs.length; i0++) {
      var x0 = P0.xs[i0], y0 = P0.ys[i0];
      for (var j1 = 0; j1 < P1.xs.length; j1++) {
        var dx1 = P1.xs[j1] - x0, dy1 = P1.ys[j1] - y0;
        var s1 = Math.hypot(dx1, dy1);
        if (!(s1 >= min_step && s1 <= max_step)) continue;
        var ux = dx1 / s1, uy = dy1 / s1;
        var x1 = P1.xs[j1], y1 = P1.ys[j1];
        for (var k2 = 0; k2 < P2.xs.length; k2++) {
          var w2x = P2.xs[k2] - x1, w2y = P2.ys[k2] - y1;
          var l2 = Math.hypot(w2x, w2y);
          if (!(l2 >= MIN_STEP_RATIO * s1 && l2 <= MAX_STEP_RATIO * s1 && l2 <= max_step)) continue;
          var cosang = (w2x * ux + w2y * uy) / (l2 + 1e-6);
          var perp = Math.abs(w2x * uy - w2y * ux);
          if (!(cosang >= min_cos_turn && perp <= max_perp)) continue;
          out.push([x0, y0, x1, y1, P2.xs[k2], P2.ys[k2], s1, l2, perp, cosang]);
        }
      }
    }
    return out;
  }

  // Dominant common-motion vector among straight, constant-speed weak 3-frame tracks.
  // v18: time-normalized velocity vectors — the two frame segments may have different gaps
  // (gap12 vs gap23, e.g. COR2-A 15+30 min): each segment is converted to a 1024-px/hr
  // velocity vector (vx, vy) before testing constant speed / straight motion. With uniform
  // gaps (gap12 == gap23 == gap_min) the numbers are identical to v16.
  // Returns [internal {angle, speed, step} | null, public star_flow object].
  function estimateStarFlow(weak_tracks, gap_min, gap12, gap23) {
    var publicNone = { found: false, support: 0, angle_deg: null, speed_px_hr: null, dx_px: null, dy_px: null, step_px: null, vx_px_hr: null, vy_px_hr: null };
    var g12 = (gap12 !== undefined && gap12 !== null && parseFloat(gap12) > 0) ? parseFloat(gap12) : parseFloat(gap_min);
    var g23 = (gap23 !== undefined && gap23 !== null && parseFloat(gap23) > 0) ? parseFloat(gap23) : parseFloat(gap_min);
    var uniform_gap = Math.abs(g12 - g23) <= 1e-9;
    var g_ref = 0.5 * (g12 + g23);
    var speed_step_tol = STAR_VEC_STEP_TOL * 2.0 * (60.0 / g_ref);
    var elig = [];
    for (var i = 0; i < weak_tracks.length; i++) {
      var t = weak_tracks[i];
      var x0 = t[0], y0 = t[1], x1 = t[2], y1 = t[3], x2 = t[4], y2 = t[5], s1 = t[6], l2 = t[7], perp = t[8], cosang = t[9];
      if (perp > STAR_VEC_MAX_PERP || cosang < STAR_VEC_MIN_COS) continue;
      var spd1 = 2.0 * s1 * (60.0 / g12);
      var spd2 = 2.0 * l2 * (60.0 / g23);
      var smax = Math.max(spd1, spd2), smin = Math.min(spd1, spd2);
      if (smax <= 1e-9) continue;
      if (smin / smax < STAR_VEC_SPEED_LO) continue;
      if (Math.abs(spd1 - spd2) > speed_step_tol) continue;
      var vx1 = (x1 - x0) * 2.0 * (60.0 / g12), vy1 = (y1 - y0) * 2.0 * (60.0 / g12);
      var vx2 = (x2 - x1) * 2.0 * (60.0 / g23), vy2 = (y2 - y1) * 2.0 * (60.0 / g23);
      var vx = 0.5 * (vx1 + vx2), vy = 0.5 * (vy1 + vy2);
      var dx = x2 - x0, dy = y2 - y0;
      var ang, speed_hr;
      if (uniform_gap) {
        ang = Math.atan2(dy, dx) * 180.0 / Math.PI;
        speed_hr = (s1 + l2) * (60.0 / gap_min);
      } else {
        ang = Math.atan2(vy, vx) * 180.0 / Math.PI;
        speed_hr = Math.hypot(vx, vy);
      }
      var step_avg = (s1 + l2) / 2.0;
      elig.push([vx, vy, ang, speed_hr, step_avg, dx, dy]);
    }
    var best = null;
    for (i = 0; i < elig.length; i++) {
      var seed = elig[i];
      var members = [];
      for (var j = 0; j < elig.length; j++) {
        var tt = elig[j];
        if (angDiffDeg(tt[2], seed[2]) > STAR_VEC_ANGLE_TOL) continue;
        var ratio = seed[3] > 1e-9 ? tt[3] / seed[3] : 0.0;
        if ((STAR_VEC_SPEED_LO <= ratio && ratio <= STAR_VEC_SPEED_HI) || Math.abs(tt[4] - seed[4]) <= STAR_VEC_STEP_TOL) {
          members.push(tt);
        }
      }
      if (members.length >= STAR_VEC_MIN_SUPPORT && (best === null || members.length > best.length)) best = members;
    }
    if (best === null) return [null, publicNone];
    var n = best.length, sxdx = 0, sxdy = 0, sspd = 0, sstep = 0, svx = 0, svy = 0;
    for (i = 0; i < n; i++) { sxdx += best[i][5]; sxdy += best[i][6]; svx += best[i][0]; svy += best[i][1]; sspd += best[i][3]; sstep += best[i][4]; }
    var mdx = sxdx / n, mdy = sxdy / n;
    var mvx = svx / n, mvy = svy / n;
    var mang = uniform_gap ? Math.atan2(mdy, mdx) * 180.0 / Math.PI : Math.atan2(mvy, mvx) * 180.0 / Math.PI;
    var mspd = sspd / n, mstep = sstep / n;
    return [{ angle: mang, speed: mspd, step: mstep },
      { found: true, support: n, angle_deg: pyRound(mang, 1), speed_px_hr: pyRound(mspd, 1),
        dx_px: pyRound(mdx, 1), dy_px: pyRound(mdy, 1), step_px: pyRound(mstep, 1),
        vx_px_hr: pyRound(mvx, 1), vy_px_hr: pyRound(mvy, 1) }];
  }

  // v16 star classification for cameras with star_angle_deg == 0.
  function isDynamicStar(x0, y0, x1, y1, x2, y2, s1, l2, angle_deg, speed_hr, star_flow) {
    var common = false;
    if (star_flow !== null) {
      if (angDiffDeg(angle_deg, star_flow.angle) <= STAR_VEC_ANGLE_TOL) {
        var ratio = star_flow.speed > 1e-9 ? speed_hr / star_flow.speed : 0.0;
        if ((STAR_VEC_SPEED_LO <= ratio && ratio <= STAR_VEC_SPEED_HI) ||
            Math.abs((s1 + l2) / 2.0 - star_flow.step) <= STAR_VEC_STEP_TOL) common = true;
      }
    }
    var dx1 = x1 - x0, dy1 = y1 - y0, dx2 = x2 - x1, dy2 = y2 - y1;
    var horiz = (dx1 > 0 && dx2 > 0 && Math.abs(dy1) <= STAR_HORIZ_DY_MAX && Math.abs(dy2) <= STAR_HORIZ_DY_MAX &&
                 STAR_HORIZ_SPEED_LO <= speed_hr && speed_hr <= STAR_HORIZ_SPEED_HI);
    if (horiz && star_flow !== null) {
      var ratio2 = star_flow.speed > 1e-9 ? speed_hr / star_flow.speed : 0.0;
      if (!(angDiffDeg(angle_deg, star_flow.angle) <= STAR_HORIZ_ANGLE_TOL &&
            STAR_HORIZ_SPEED_RATIO_LO <= ratio2 && ratio2 <= STAR_HORIZ_SPEED_RATIO_HI)) horiz = false;
    }
    return !!(common || horiz);
  }

  // ------------------------------------------------------------------------
  // v18: FOV border / info-bar masking + compact point-core validation helpers
  // ------------------------------------------------------------------------

  // True when a peak sits on the dead/border black frame of the FOV.
  // CCOR1/CCOR2: bottom info bar + bottom FOV edge guard (y >= floor(512 * 0.85) = 435).
  // Every other camera: a peak whose r=10 px disk has >= 15% dead black pixels (val <= 4).
  function fovBorderPeak(img, x, y, camera) {
    if (CCOR1_CAMERAS[camera]) return y >= Math.floor(H * CCOR1_BOTTOM_BAR_FRAC);
    var black = 0, total = 0;
    for (var k = 0; k < FOV_DISK_OFFSETS.length; k++) {
      var yy = y + FOV_DISK_OFFSETS[k][0], xx = x + FOV_DISK_OFFSETS[k][1];
      if (yy >= 0 && yy < H && xx >= 0 && xx < W) {
        total++;
        if (img[yy * W + xx] <= FOV_BORDER_BLACK_VAL) black++;
      }
    }
    return total > 0 && (black / total) >= FOV_BORDER_BLACK_FRAC;
  }

  // Compact point-core profile of a 3-frame track on the sharp (high-pass) maps.
  // Returns [snr_min, snr_avg, conc_avg, ok].
  function compactCoreMetrics(sharp_maps, pts) {
    var snrs = [], concs = [];
    for (var i = 0; i < pts.length; i++) {
      var arr = sharp_maps[i];
      var x = Math.round(pts[i][0]), y = Math.round(pts[i][1]);
      if (x < 9 || y < 9 || x >= W - 9 || y >= H - 9) return [0.0, 0.0, 0.0, false];
      var core = -1e30;
      for (var k = 0; k < COMPACT_CORE_OFFSETS.length; k++) {
        var v = arr[(y + COMPACT_CORE_OFFSETS[k][0]) * W + (x + COMPACT_CORE_OFFSETS[k][1])];
        if (v > core) core = v;
      }
      var ring = new Array(COMPACT_RING_OFFSETS.length);
      for (k = 0; k < COMPACT_RING_OFFSETS.length; k++) {
        ring[k] = arr[(y + COMPACT_RING_OFFSETS[k][0]) * W + (x + COMPACT_RING_OFFSETS[k][1])];
      }
      ring.sort(function (a, b) { return a - b; });
      var n = ring.length;
      var med = (n % 2) ? ring[(n - 1) / 2] : 0.5 * (ring[n / 2 - 1] + ring[n / 2]);
      var ss = 0.0;
      for (k = 0; k < n; k++) { var d = ring[k] - med; ss += d * d; }
      var std = Math.sqrt(ss / n);
      var snr = (core - med) / Math.max(std, COMPACT_SNR_FLOOR);
      var num = 0.0, den = 0.0;
      for (k = 0; k < COMPACT_CONC_NUM_OFFSETS.length; k++) {
        var vn = arr[(y + COMPACT_CONC_NUM_OFFSETS[k][0]) * W + (x + COMPACT_CONC_NUM_OFFSETS[k][1])];
        if (vn > 0) num += vn;
      }
      for (k = 0; k < COMPACT_CONC_OUT_OFFSETS.length; k++) {
        var vd = arr[(y + COMPACT_CONC_OUT_OFFSETS[k][0]) * W + (x + COMPACT_CONC_OUT_OFFSETS[k][1])];
        if (vd > 0) den += vd;
      }
      var conc = num / Math.max(den, 1e-6);
      snrs.push(snr);
      concs.push(conc);
    }
    var smin = snrs[0], ssum = 0, csum = 0;
    for (i = 0; i < snrs.length; i++) { if (snrs[i] < smin) smin = snrs[i]; ssum += snrs[i]; csum += concs[i]; }
    var ok = !!(smin >= COMPACT_SNR_MIN && (csum / concs.length) >= COMPACT_CONC_MIN);
    return [smin, ssum / snrs.length, csum / concs.length, ok];
  }

  // ------------------------------------------------------------------------
  // Main analysis pipeline
  // ------------------------------------------------------------------------

  /**
   * @param {Array<Float32Array|number[]>} frames  three 512x512 grayscale frames (0..255)
   * @param {string} camera  "C2" | "C3" | "CCOR1" | "CCOR2" | "COR2A" | "HI1A" (aliases accepted)
   * @param {number} orig_size  original image size (512 or 1024 or the frame width, e.g. 1204)
   * @param {object} model  parsed comet_model.json (or null)
   * @param {number} [gap_min]  actual frame gap in minutes from the file timestamps (overrides the camera's nominal gap)
   * @param {Array<number>} [gaps_min]  optional [gap12, gap23] of the 3 frames for the v14 cadence guard
   * @returns {object} same shape as the Python /api/analyze JSON response
   */
  function analyzeFrames(frames, camera, orig_size, model, gap_min, gaps_min) {
    if (!frames || frames.length !== 3) throw new Error('사진을 정확히 3장 올려주세요.');
    camera = normalizeCamera(camera);
    orig_size = parseInt(orig_size || 1024, 10) || 1024;

    var cfg = camCfg(camera, model, gap_min);
    var cadence = evaluateCadence(gap_min, camera,
      (gaps_min && gaps_min.length === 2) ? gaps_min[0] : null,
      (gaps_min && gaps_min.length === 2) ? gaps_min[1] : null);
    var cadence_penalty = cadence.penalty;
    var mm = ((model || {}).patch_stats || {}).morph_model || {};
    var learned = model ? parseInt(model.learned_count || 0, 10) : 0;

    var imgs = [];
    for (var f = 0; f < 3; f++) {
      if (!frames[f] || frames[f].length !== NPIX) throw new Error('이미지는 512×512 그레이스케일이어야 합니다.');
      imgs.push(frames[f]);
    }

    var h = H, w = W;
    var cx = cfg.cx, cy = cfg.cy;               // Sun centre (cos_sun / r_start)
    var mcx = cfg.mask_cx, mcy = cfg.mask_cy;   // annulus mask centre
    var qcx = cfg.qcx, qcy = cfg.qcy;           // quadrant origin

    // Temporal median background of the 3 frames (median of 3 = sum - min - max)
    var bg = new Float32Array(NPIX);
    (function () {
      var a = imgs[0], b = imgs[1], c = imgs[2];
      for (var i = 0; i < NPIX; i++) {
        var va = a[i], vb = b[i], vc = c[i];
        var mn = va < vb ? (va < vc ? va : vc) : (vb < vc ? vb : vc);
        var mx = va > vb ? (va > vc ? va : vc) : (vb > vc ? vb : vc);
        bg[i] = va + vb + vc - mn - mx;
      }
    })();

    // Coronagraph occulter & field-of-view mask (512x512 scale) + per-camera text/logo boxes
    var inner_r = cfg.inner, outer_r = cfg.outer;
    var mask = new Uint8Array(NPIX);
    var dist = new Float32Array(NPIX);
    for (var y = 0; y < h; y++) {
      var dy = y - mcy;
      var yBase = y * w;
      for (var x = 0; x < w; x++) {
        var dx = x - mcx;
        var d = Math.sqrt(dx * dx + dy * dy);
        dist[yBase + x] = d;
        mask[yBase + x] = (d > inner_r && d < outer_r) ? 1 : 0;
      }
    }
    var boxes = cfg.text_boxes || [];
    for (var bi = 0; bi < boxes.length; bi++) {
      var bx0 = boxes[bi][0], by0 = boxes[bi][1], bx1 = boxes[bi][2], by1 = boxes[bi][3];
      for (var byy = by0; byy < by1; byy++) {
        if (byy < 0 || byy >= h) continue;
        for (var bxx = Math.max(0, bx0); bxx < Math.min(w, bx1); bxx++) mask[byy * w + bxx] = 0;
      }
    }

    // Sharp maps: diff = (img - bg) * mask; sharp = diff - 0.6 * local_avg(offsets 0,3,6)
    var sharp_maps = [];
    for (var idx = 0; idx < 3; idx++) {
      var img = imgs[idx];
      var diff = new Float32Array(NPIX);
      for (var i = 0; i < NPIX; i++) diff[i] = mask[i] ? (img[i] - bg[i]) : 0;
      // edge-padded diff lookup (pad 3)
      var diff3 = new Float32Array((w + 6) * (h + 6));
      for (var py = 0; py < h + 6; py++) {
        var sy = py - 3; sy = sy < 0 ? 0 : (sy > h - 1 ? h - 1 : sy);
        for (var px = 0; px < w + 6; px++) {
          var sx = px - 3; sx = sx < 0 ? 0 : (sx > w - 1 ? w - 1 : sx);
          diff3[py * (w + 6) + px] = diff[sy * w + sx];
        }
      }
      var sharp = new Float32Array(NPIX);
      for (var yy = 0; yy < h; yy++) {
        for (var xx = 0; xx < w; xx++) {
          var s = 0.0;
          for (var oy = 0; oy <= 6; oy += 3) {
            var base = (yy + oy) * (w + 6) + xx;
            s += diff3[base] + diff3[base + 3] + diff3[base + 6];
          }
          var local_avg = s / 9.0;
          sharp[yy * w + xx] = diff[yy * w + xx] - local_avg * 0.6;
        }
      }
      sharp_maps.push(sharp);
    }

    // Peak extraction per frame
    var peaks_per_frame = [];
    var thresholds = [];
    var dynamic_star = !(cfg.star_angle_deg > 0);
    var weak_peaks_per_frame = [];
    var max_peaks = cfg.max_peaks;
    var border_removed = 0;
    for (idx = 0; idx < 3; idx++) {
      var sharpIdx = sharp_maps[idx];
      var sm = smooth3(sharpIdx);

      // 99.9th percentile of |sharp| over mask (sharp is non-negative inside? use values as-is like Python)
      var svArr = new Float32Array(NPIX);
      var nSv = 0;
      for (i = 0; i < NPIX; i++) if (mask[i]) svArr[nSv++] = sharpIdx[i];
      var sv = svArr.subarray(0, nSv);
      sv.sort(); // numeric ascending for typed arrays
      var p999 = nSv ? percentileLinear(sv, 99.9) : PEAK_MIN_THR;
      var thr = Math.max(PEAK_MIN_THR, PEAK_PCTL_K * p999);
      thresholds.push(pyRound(thr, 1));

      // 5x5 local max of sm (constant -1e9 padding)
      var smPad = new Float32Array((w + 4) * (h + 4));
      smPad.fill(-1e9);
      for (yy = 0; yy < h; yy++) {
        for (xx = 0; xx < w; xx++) smPad[(yy + 2) * (w + 4) + (xx + 2)] = sm[yy * w + xx];
      }
      var xsList = [], ysList = [], valsList = [];
      for (yy = 0; yy < h; yy++) {
        for (xx = 0; xx < w; xx++) {
          var v0 = sharpIdx[yy * w + xx];
          if (!(v0 > thr)) continue;
          var lm = -Infinity;
          for (var ky = 0; ky < 5; ky++) {
            var rowOff = (yy + ky) * (w + 4) + xx;
            for (var kx = 0; kx < 5; kx++) {
              var mv = smPad[rowOff + kx];
              if (mv > lm) lm = mv;
            }
          }
          if (sm[yy * w + xx] >= lm - 1e-6) {
            if (fovBorderPeak(imgs[idx], xx, yy, camera)) { border_removed++; continue; }
            xsList.push(xx); ysList.push(yy); valsList.push(v0);
          }
        }
      }
      if (xsList.length > max_peaks) {
        // emulate np.argsort(vals)[-max_peaks:] (ascending stable order of the kept tail)
        var order = new Array(xsList.length);
        for (i = 0; i < order.length; i++) order[i] = i;
        order.sort(function (a, b) {
          var d0 = valsList[a] - valsList[b];
          return d0 !== 0 ? d0 : a - b;
        });
        var keep = order.slice(order.length - max_peaks);
        var kxs = new Array(max_peaks), kys = new Array(max_peaks), kvs = new Array(max_peaks);
        for (i = 0; i < max_peaks; i++) {
          kxs[i] = xsList[keep[i]]; kys[i] = ysList[keep[i]]; kvs[i] = valsList[keep[i]];
        }
        peaks_per_frame.push({ xs: kxs, ys: kys, vals: kvs });
      } else {
        peaks_per_frame.push({ xs: xsList, ys: ysList, vals: valsList });
      }
      // v16: weak-peak pass (star-flow search only) for dynamic-star cameras
      if (dynamic_star) {
        var thrW = Math.max(PEAK_MIN_THR, STAR_WEAK_PCTL_K * p999);
        var wxs = [], wys = [], wvals = [];
        for (yy = 0; yy < h; yy++) {
          for (xx = 0; xx < w; xx++) {
            var v0w = sharpIdx[yy * w + xx];
            if (!(v0w > thrW)) continue;
            var lmw = -Infinity;
            for (var kyw = 0; kyw < 5; kyw++) {
              var rowOffw = (yy + kyw) * (w + 4) + xx;
              for (var kxw = 0; kxw < 5; kxw++) {
                var mvw = smPad[rowOffw + kxw];
                if (mvw > lmw) lmw = mvw;
              }
            }
            if (sm[yy * w + xx] >= lmw - 1e-6) {
              if (fovBorderPeak(imgs[idx], xx, yy, camera)) { border_removed++; continue; }
              wxs.push(xx); wys.push(yy); wvals.push(v0w);
            }
          }
        }
        if (wxs.length > STAR_WEAK_MAX_PEAKS) {
          var worder = new Array(wxs.length);
          for (i = 0; i < worder.length; i++) worder[i] = i;
          worder.sort(function (a, b) {
            var dw = wvals[a] - wvals[b];
            return dw !== 0 ? dw : a - b;
          });
          var wkeep = worder.slice(worder.length - STAR_WEAK_MAX_PEAKS);
          var wkxs = new Array(STAR_WEAK_MAX_PEAKS), wkys = new Array(STAR_WEAK_MAX_PEAKS), wkvs = new Array(STAR_WEAK_MAX_PEAKS);
          for (i = 0; i < STAR_WEAK_MAX_PEAKS; i++) {
            wkxs[i] = wxs[wkeep[i]]; wkys[i] = wys[wkeep[i]]; wkvs[i] = wvals[wkeep[i]];
          }
          weak_peaks_per_frame.push({ xs: wkxs, ys: wkys, vals: wkvs });
        } else {
          weak_peaks_per_frame.push({ xs: wxs, ys: wys, vals: wvals });
        }
      }
    }

    var MIN_STEP = cfg.min_step, MAX_STEP = cfg.max_step;
    var MIN_COS_TURN = cfg.min_cos_turn, MAX_PERP = cfg.max_perp;

    var P0 = peaks_per_frame[0], P1 = peaks_per_frame[1], P2 = peaks_per_frame[2];
    var raw_tracks = [];
    if (P0.xs.length && P1.xs.length && P2.xs.length) {
      for (var i0 = 0; i0 < P0.xs.length; i0++) {
        var x0v = P0.xs[i0], y0v = P0.ys[i0], v0v = P0.vals[i0];
        for (var j1 = 0; j1 < P1.xs.length; j1++) {
          var ddx = P1.xs[j1] - x0v, ddy = P1.ys[j1] - y0v;
          var s1 = Math.hypot(ddx, ddy);
          if (!(s1 >= MIN_STEP && s1 <= MAX_STEP)) continue;
          var ux = ddx / s1, uy = ddy / s1;
          var x1v = P1.xs[j1], y1v = P1.ys[j1], v1v = P1.vals[j1];
          for (var k2 = 0; k2 < P2.xs.length; k2++) {
            var w2x = P2.xs[k2] - x1v, w2y = P2.ys[k2] - y1v;
            var l2 = Math.hypot(w2x, w2y);
            if (!(l2 >= MIN_STEP_RATIO * s1 && l2 <= MAX_STEP_RATIO * s1 && l2 <= MAX_STEP)) continue;
            var cosang = (w2x * ux + w2y * uy) / (l2 + 1e-6);
            if (!(cosang >= MIN_COS_TURN)) continue;
            var perp = Math.abs(w2x * uy - w2y * ux);
            if (!(perp <= MAX_PERP)) continue;
            raw_tracks.push([
              x0v, y0v, v0v,
              x1v, y1v, v1v,
              P2.xs[k2], P2.ys[k2], P2.vals[k2],
              perp, cosang, s1, l2
            ]);
          }
        }
      }
    }

    var scale = orig_size / 512.0;
    var candidates = [];
    var bg_stars = [];
    var rejected_speed = 0;

    // v16: dominant background-star motion vector from the weak-peak 3-frame matches
    var star_flow_public = { found: false, support: 0, angle_deg: null, speed_px_hr: null, dx_px: null, dy_px: null, step_px: null, vx_px_hr: null, vy_px_hr: null };
    var star_flow = null;
    if (dynamic_star && weak_peaks_per_frame.length === 3) {
      var weak_tracks = matchWeakTracks(weak_peaks_per_frame[0], weak_peaks_per_frame[1], weak_peaks_per_frame[2],
        MIN_STEP, MAX_STEP, MIN_COS_TURN, MAX_PERP);
      var star_est = estimateStarFlow(weak_tracks, cfg.gap_min, cadence.gap12, cadence.gap23);
      star_flow = star_est[0];
      star_flow_public = star_est[1];
    }

    function quickScore(t) {
      var v0 = t[2], v1 = t[5], v2 = t[8], perp = t[9], cosang = t[10];
      var mxv = Math.max(v0, v1, v2), mnv = Math.min(v0, v1, v2);
      var br = mnv / (mxv + 1e-6);
      var stg = Math.min(1.0, Math.log10(mxv + 1) / 2.3);
      var fit = Math.max(0.0, 1.0 - perp / MAX_PERP) * Math.max(0.0, Math.min(1.0, (cosang - MIN_COS_TURN) / 0.05));
      return fit * 0.5 + br * 0.2 + stg * 0.3;
    }
    if (raw_tracks.length > MAX_TRACKS) {
      raw_tracks.sort(function (a, b) { return quickScore(b) - quickScore(a); });
      raw_tracks = raw_tracks.slice(0, MAX_TRACKS);
    }

    for (var ti = 0; ti < raw_tracks.length; ti++) {
      var t = raw_tracks[ti];
      var x0 = t[0], y0 = t[1], v0 = t[2], x1 = t[3], y1 = t[4], v1 = t[5];
      var x2 = t[6], y2 = t[7], v2 = t[8], perp = t[9], cosang = t[10], s1 = t[11], l2 = t[12];
      var tdx = x2 - x0, tdy = y2 - y0;
      var rx = cx - x0, ry = cy - y0;
      var r_norm = Math.hypot(rx, ry) + 1e-6;
      var total = Math.hypot(tdx, tdy) + 1e-6;
      var cos_sun = (tdx * rx + tdy * ry) / (total * r_norm);

      var step_avg = (s1 + l2) / 2.0;
      var step_2x = step_avg * 2.0;
      var speed_hr = step_2x * (60.0 / cfg.gap_min);
      var r_start_2x = r_norm * 2.0;
      var quadrant = (y0 < qcy ? 'N' : 'S') + (x0 < qcx ? 'W' : 'E');

      var sp = speedPlausibility(camera, speed_hr, model);
      var speed_plaus = sp[0], speed_ok = sp[1];
      if (!speed_ok) { rejected_speed++; continue; }

      // background star drift: stars move +X (right) nearly horizontally in LASCO
      var angle_deg = Math.atan2(tdy, tdx) * 180.0 / Math.PI;
      var is_star_drift;
      if (cfg.star_angle_deg > 0) {
        is_star_drift = !!(tdx > 0 && Math.abs(angle_deg) <= cfg.star_angle_deg);
      } else {
        // v16: dynamic common-motion star vector + CCOR1 apparent horizontal star flow
        is_star_drift = isDynamicStar(x0, y0, x1, y1, x2, y2, s1, l2, angle_deg, speed_hr, star_flow);
      }

      var mxv = Math.max(v0, v1, v2), mnv = Math.min(v0, v1, v2);
      var b_ratio = mnv / (mxv + 1e-6);
      var strength = Math.min(1.0, Math.log10(mxv + 1.0) / 2.3);

      // morphology: 21x21 patch profile on each frame (raw + sharp map), learned vs CR/star
      var pairs = [];
      var coords = [[x0, y0], [x1, y1], [x2, y2]];
      for (var pi = 0; pi < 3; pi++) {
        var f_raw = patchFeats2(imgs[pi], coords[pi][0], coords[pi][1]);
        var f_sharp = patchFeats2(sharp_maps[pi], coords[pi][0], coords[pi][1]);
        if (f_raw && f_sharp) pairs.push([f_raw, f_sharp]);
      }
      var morph_p = morphCometLikeness(pairs, mm);
      var avg;
      if (pairs.length) {
        var n = pairs.length, ssnr = 0, sarea = 0, soc = 0, sel = 0, snb = 0;
        for (var pp = 0; pp < n; pp++) {
          ssnr += pairs[pp][0].snr; sarea += pairs[pp][0]['area_0.35'];
          soc += pairs[pp][0].outer_core; sel += pairs[pp][0].elong; snb += pairs[pp][0].neighbor;
        }
        avg = {
          comet_likeness: pyRound(morph_p, 3),
          snr: pyRound(ssnr / n, 2),
          'area_0.35': pyRound(sarea / n, 1),
          outer_core: pyRound(soc / n, 3),
          elong: pyRound(sel / n, 2),
          neighbor: pyRound(snb / n, 2)
        };
      } else {
        avg = { comet_likeness: pyRound(morph_p, 3), snr: 0, 'area_0.35': 0, outer_core: 0, elong: 0, neighbor: 0 };
      }

      var gs = groupSimilarities(camera, cos_sun, speed_hr, r_start_2x, quadrant, model);
      var predicted_group = gs[0], grp_sim = gs[1], grp_scores = gs[2], mix_sim = gs[3];

      var fit = Math.max(0.0, 1.0 - perp / MAX_PERP) * Math.max(0.0, Math.min(1.0, (cosang - MIN_COS_TURN) / 0.05));
      var f_snr = avg.snr || 0.0;
      var quality = Math.max(0.0, Math.min(1.0, Math.log10(Math.max(f_snr, 0.1) + 1.0) / 1.8));
      var score = (20.0 * fit + 8.0 * b_ratio + 8.0 * strength + 12.0 * quality +
                   18.0 * mix_sim + 14.0 * morph_p + 20.0 * speed_plaus);
      if (is_star_drift) score *= 0.30;
      if (cadence_penalty !== 1.0) score *= cadence_penalty; // v14: non-uniform time jump discount
      score = Math.max(0.0, Math.min(100.0, score));
      // v18: compact point-core validation (all 3 frames): broad coronal-streamer fluctuations
      // cannot be promoted to a confident (>= 70) candidate -> score capped below the cutoff.
      var compact = compactCoreMetrics(sharp_maps, [[x0, y0], [x1, y1], [x2, y2]]);
      var compact_snr_min = compact[0], compact_snr_avg = compact[1], compact_conc = compact[2], compact_ok = compact[3];
      if (!compact_ok && score > COMPACT_SCORE_CAP) score = COMPACT_SCORE_CAP;

      var entry = {
        score: pyRound(score, 1),
        cos_sun: pyRound(cos_sun, 2),
        step_px: pyRound(step_2x, 1),
        speed_px_hr: pyRound(speed_hr, 1),
        speed_plausibility: pyRound(speed_plaus, 2),
        r_start_px: pyRound(r_start_2x, 1),
        err_px: pyRound(perp * 2.0, 1),
        star_angle_deg: pyRound(angle_deg, 1),
        is_star_drift: is_star_drift,
        is_star: is_star_drift,
        predicted_group: predicted_group,
        group_similarity: pyRound(grp_sim, 3),
        mixture_similarity: pyRound(mix_sim, 3),
        group_scores: grp_scores,
        morphology: avg,
        compact_core: {
          snr_min: pyRound(compact_snr_min, 2),
          snr_avg: pyRound(compact_snr_avg, 2),
          conc: pyRound(compact_conc, 3),
          ok: compact_ok
        },
        components: {
          fit: pyRound(fit, 3),
          brightness_consistency: pyRound(b_ratio, 3),
          strength: pyRound(strength, 3),
          quality: pyRound(quality, 3),
          trajectory: pyRound(mix_sim, 3),
          morphology: pyRound(morph_p, 3),
          speed_plausibility: pyRound(speed_plaus, 3)
        },
        pts_512: [
          [pyRound(x0, 1), pyRound(y0, 1)],
          [pyRound(x1, 1), pyRound(y1, 1)],
          [pyRound(x2, 1), pyRound(y2, 1)]
        ],
        pts_orig: [
          [pyRound(x0 * scale, 0), pyRound(y0 * scale, 0)],
          [pyRound(x1 * scale, 0), pyRound(y1 * scale, 0)],
          [pyRound(x2 * scale, 0), pyRound(y2 * scale, 0)]
        ],
        pts_1024: [
          [pyRound(x0 * 2.0, 0), pyRound(y0 * 2.0, 0)],
          [pyRound(x1 * 2.0, 0), pyRound(y1 * 2.0, 0)],
          [pyRound(x2 * 2.0, 0), pyRound(y2 * 2.0, 0)]
        ]
      };
      if (is_star_drift) bg_stars.push(entry);
      else candidates.push(entry);
    }

    candidates.sort(function (a, b) { return b.score - a.score; });
    bg_stars.sort(function (a, b) { return b.score - a.score; });

    // Deduplicate nearby candidates (same source tracked twice)
    var filtered = [];
    for (var ci = 0; ci < candidates.length; ci++) {
      var c = candidates[ci];
      var p0 = c.pts_orig[0];
      var dup = false;
      for (var fi = 0; fi < filtered.length; fi++) {
        var fp0 = filtered[fi].pts_orig[0];
        if (Math.hypot(p0[0] - fp0[0], p0[1] - fp0[1]) < 16) { dup = true; break; }
      }
      if (!dup) filtered.push(c);
    }

    var confident = [];
    for (i = 0; i < filtered.length && confident.length < MAX_CANDIDATES; i++) {
      if (filtered[i].score >= CANDIDATE_MIN_SCORE) confident.push(filtered[i]);
    }
    var weak = [];
    for (i = 0; i < filtered.length; i++) if (filtered[i].score < CANDIDATE_MIN_SCORE) weak.push(filtered[i]);
    var weak_count = weak.length;
    var weak_out = [];
    for (i = 0; i < weak.length && i < MAX_WEAK; i++) {
      var wc = weak[i];
      if (wc.score < WEAK_MIN_SCORE) continue;
      weak_out.push({
        score: wc.score,
        speed_px_hr: wc.speed_px_hr,
        cos_sun: wc.cos_sun,
        predicted_group: wc.predicted_group,
        morphology: { comet_likeness: wc.morphology.comet_likeness },
        compact_core: wc.compact_core,
        pts_512: wc.pts_512,
        pts_orig: wc.pts_orig,
        pts_1024: wc.pts_1024
      });
    }

    // Cross-check against recent normalized Sungrazer reports (1024 UL polylines)
    for (i = 0; i < confident.length && i < MAX_CANDIDATES; i++) {
      confident[i].known_match = knownMatch(confident[i], model, camera, orig_size);
    }

    var reports_checked = ((model || {}).comets || []).length;
    var known_reports_for_camera = 0;
    var modelComets = (model || {}).comets || [];
    for (var kci = 0; kci < modelComets.length; kci++) {
      var kcc = modelComets[kci];
      if (!kcc.camera || normalizeCamera(kcc.camera) === camera) known_reports_for_camera++;
    }

    return {
      ok: true,
      camera: camera,
      candidates: confident,
      weak_candidates: weak_out,
      weak_count: weak_count,
      rejected_speed_count: rejected_speed,
      candidate_cutoff: CANDIDATE_MIN_SCORE,
      bg_stars: bg_stars.slice(0, 4),
      filtered_stars: bg_stars,
      star_flow: star_flow_public,
      reports_checked: reports_checked,
      known_reports_for_camera: known_reports_for_camera,
      learned_count: learned,
      model_info: modelInfo(model),
      peak_thresholds: thresholds,
      fov_border_filtered: border_removed,
      frame_gap_assumed_min: cfg.gap_min,
      is_uniform_cadence: cadence.is_uniform,
      cadence_warning: cadence.warning,
      cadence_penalty: cadence.penalty,
      cadence_gap12_min: cadence.gap12,
      cadence_gap23_min: cadence.gap23,
      cadence_gap_ratio: cadence.ratio,
      nominal_gap_min: cadence.nominal,
      camera_config: {
        min_step: pyRound(MIN_STEP, 2),
        max_step: pyRound(MAX_STEP, 2),
        min_cos_turn: MIN_COS_TURN,
        max_perp: MAX_PERP,
        speed_lo: cfg.speed_lo,
        speed_hi: cfg.speed_hi,
        gap_min: cfg.gap_min,
        inner: cfg.inner,
        outer: cfg.outer,
        cx: cfg.cx,
        cy: cfg.cy,
        max_peaks: cfg.max_peaks
      }
    };
  }

  // ------------------------------------------------------------------------
  // Sungrazer live report table parser (same fields as the old Flask backend)
  // ------------------------------------------------------------------------
  function parseReportsHtml(html) {
    var reports = [];
    if (!html) return reports;
    var rows = html.match(/<tr[^>]*>[\s\S]*?<\/tr>/gi) || [];
    for (var r = 0; r < rows.length; r++) {
      var cols = rows[r].match(/<td[^>]*>[\s\S]*?<\/td>/gi) || [];
      if (cols.length < 7) continue;
      var clean = [];
      for (var c = 0; c < cols.length; c++) {
        var txt = cols[c].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
        clean.push(txt);
      }
      var title = clean[0], contributor = clean[1], date_str = clean[2], stype = clean[3];
      var group = clean[4], cam = clean[5], frames = clean[6];
      var endorsed = clean.length > 7 ? clean[7] : '';
      var m = frames.match(/(\d{2}:?\d{2})\s+(\d{1,4})\s+(\d{1,4})/);
      var fx = m ? parseInt(m[2], 10) : null;
      var fy = m ? parseInt(m[3], 10) : null;
      reports.push({
        title: title,
        contributor: contributor,
        date: date_str,
        type: stype,
        group: group,
        camera: cam,
        frames: frames.slice(0, 120),
        endorsed: endorsed,
        x: fx,
        y: fy
      });
    }
    return reports;
  }

  // Markdown fallback parser for the same report table when read through r.jina.ai
  // (rows look like: [report_id](url)Contributor 2026-12-19 Potential Comet Kreutz C2 0800 958 155 ...✔️)
  function parseReportsMarkdown(text) {
    var out = [];
    if (!text) return out;
    var GROUPS = { 'Kreutz': 1, 'Meyer': 1, 'Non-Group': 1, 'Marsden': 1, 'Kracht': 1, 'Kracht2': 1, 'Unknown': 1, 'Sunskirter': 1, 'Sungrazer': 1 };
    var blocks = text.split(/\n(?=\[report_)/);
    for (var i = 0; i < blocks.length; i++) {
      var block = blocks[i].trim();
      var m = block.match(/^\[(report_[^\]]+)\]\([^)]*\)([\s\S]*)$/);
      if (!m) continue;
      var title = m[1];
      var body = m[2].replace(/\s+/g, ' ').trim();
      var dm = body.match(/^(.*?)\s+(\d{4}-\d{2}-\d{2})\s+([\s\S]*)$/);
      if (!dm) continue;
      var contributor = dm[1].trim();
      var dateStr = dm[2];
      var rest = dm[3];
      var camMatch = rest.match(/\b(CCOR2|C2|C3|STA|STB|COR2)\b/);
      if (!camMatch) continue;
      var camTok = camMatch[1];
      var beforeCam = rest.slice(0, camMatch.index).trim();
      var afterCam = rest.slice(camMatch.index + camTok.length).trim();
      // type + optional group before the camera column
      var toks = beforeCam ? beforeCam.split(/\s+/) : [];
      var group = '';
      if (toks.length && GROUPS[toks[toks.length - 1]]) { group = toks.pop(); }
      var stype = toks.join(' ');
      // endorsed checkmarks trail the frame list
      var endorsed = '';
      var em = afterCam.match(/[✔✅]/g);
      if (em && em.length) endorsed = em.length > 1 ? '✔️ ×' + em.length : '✔️';
      var frames = afterCam.replace(/[✔✅][^\s]*/g, '').replace(/[✔✅,]/g, '').replace(/\s+/g, ' ').trim();
      var fm = frames.match(/(\d{2}:?\d{2})\s+(\d{1,4})\s+(\d{1,4})/);
      var fx = fm ? parseInt(fm[2], 10) : null;
      var fy = fm ? parseInt(fm[3], 10) : null;
      out.push({
        title: title, contributor: contributor, date: dateStr, type: stype,
        group: group, camera: camTok, frames: frames.slice(0, 120), endorsed: endorsed, x: fx, y: fy
      });
    }
    return out;
  }

  return {
    PEAK_MIN_THR: PEAK_MIN_THR,
    PEAK_PCTL_K: PEAK_PCTL_K,
    MAX_PEAKS: MAX_PEAKS,
    MAX_TRACKS: MAX_TRACKS,
    MIN_STEP_RATIO: MIN_STEP_RATIO,
    MAX_STEP_RATIO: MAX_STEP_RATIO,
    ASSUMED_FRAME_GAP_MIN: ASSUMED_FRAME_GAP_MIN,
    CANDIDATE_MIN_SCORE: CANDIDATE_MIN_SCORE,
    WEAK_MIN_SCORE: WEAK_MIN_SCORE,
    MAX_CANDIDATES: MAX_CANDIDATES,
    MAX_WEAK: MAX_WEAK,
    HARD_LO_FACTOR: HARD_LO_FACTOR,
    HARD_HI_FACTOR: HARD_HI_FACTOR,
    FOV_BORDER_BLACK_VAL: FOV_BORDER_BLACK_VAL,
    FOV_BORDER_BLACK_FRAC: FOV_BORDER_BLACK_FRAC,
    CCOR1_BOTTOM_BAR_FRAC: CCOR1_BOTTOM_BAR_FRAC,
    COMPACT_SNR_MIN: COMPACT_SNR_MIN,
    COMPACT_CONC_MIN: COMPACT_CONC_MIN,
    COMPACT_SCORE_CAP: COMPACT_SCORE_CAP,
    CAM_FALLBACK: CAM_FALLBACK,
    NOMINAL_GAP_MIN: NOMINAL_GAP_MIN,
    CADENCE_PENALTY: CADENCE_PENALTY,
    CADENCE_WARNING: CADENCE_WARNING,
    WAITING_MESSAGE: WAITING_MESSAGE,
    parseFrameTime: parseFrameTime,
    nominalGapMin: nominalGapMin,
    pickConsecutive3: pickConsecutive3,
    frameGapsMin: frameGapsMin,
    evaluateCadence: evaluateCadence,
    modelInfo: modelInfo,
    normalizeCamera: normalizeCamera,
    CAM_ALIASES: CAM_ALIASES,
    camCfg: camCfg,
    patchFeats2: patchFeats2,
    morphCometLikeness: morphCometLikeness,
    speedPlausibility: speedPlausibility,
    groupSimilarities: groupSimilarities,
    knownMatch: knownMatch,
    angDiffDeg: angDiffDeg,
    estimateStarFlow: estimateStarFlow,
    isDynamicStar: isDynamicStar,
    fovBorderPeak: fovBorderPeak,
    compactCoreMetrics: compactCoreMetrics,
    analyzeFrames: analyzeFrames,
    parseReportsHtml: parseReportsHtml,
    parseReportsMarkdown: parseReportsMarkdown,
    pyRound: pyRound
  };
});
