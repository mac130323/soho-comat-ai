# ☄️ SOHO 혜성 AI 탐색기 (PWA)

**6개 카메라**(LASCO C2·C3, GOES-19 CCOR-1, SOLAR-1 CCOR-2, STEREO-A COR2-A·HI1-A)의 연속 사진 3장을 고르면, **서버 없이 브라우저 안에서** 혜성 후보 궤적과 Sungrazer 보고용 좌표를 뽑아 주는 정적 웹앱(PWA)입니다.

- 기존 Flask 백엔드(`app.py`)의 탐지·점수 로직을 순수 JavaScript(`engine.js`, Canvas + TypedArray)로 1:1 포팅했고, v13에서 카메라별 프로파일(태양 중심·차폐막/시야 마스크·프레임 간격·속도 분포·텍스트 마스크)을 양쪽 엔진에 동일하게 적용했습니다. v14에서는 위성 수신 갭으로 프레임 간격이 크게 점프할 때 가짜 후보를 잡지 않도록 **정상 연속 3장(12분/15분/40분 간격) 필터**와 엔진의 **비균일 간격(cadence) 가드**를 추가했습니다. v15에서는 자동모드에서 새 사진 3장(`latest_key`)이 올라와 분석을 마쳤는데 70점 이상 확실 후보가 없을 때, 기존 4음 발견 차임벨과 구분되는 **짧고 산뜻한 2음 딩동 새 사진 도착 알림음**(`playNewPhotoChime`, G5→B5, 사인파, 약 0.35초)을 울려 줍니다. v16에서는 CCOR-1/CCOR-2/COR2-A/HI1-A에서도 배경 별이 혜성으로 오인되지 않도록 **동적 배경 별(Common-motion Star Drift) 필터**를 추가했습니다: 약한 피크 매칭에서 다수 트랙이 공유하는 3프레임 지배 이동 벡터(`star_flow`)를 추정하고, 그 벡터를 따라가거나 CCOR-1의 겉보기 수평 저속(+X, 3~14px/h) 별 흐름과 일치하는 트랙을 `is_star: true`로 `bg_stars`/`filtered_stars`에 분리해 확실 후보에서 제외합니다. v18에서는 2026-12-21 19:25 실제 밀린 후보 검사에서 나온 오탐 4건(COR2-A 73.8 · CCOR-1 73.4 / 72.2 / 71.4)을 막기 위해 **① FOV 경계·정보바 마스킹**, **② 3프레임 점상 코어(compact core) 검증**, **③ 비균일 간격(15분+30분)에서도 동작하는 시간 정규화 별 속도 벡터(`vx_px_hr`, `vy_px_hr`)**를 추가했습니다.
- 2000~2026년 Sungrazer LASCO C2/C3 4,409건 + CCOR-1 709건 + CCOR-2 141건 + STEREO 확인 114건(좌표 없음) 학습 모델(`comet_model.json`, 약 84 KB)을 그대로 포함했습니다.
- GitHub Pages 같은 정적 호스팅에 폴더째 올리면 바로 동작합니다. 설치(PWA)하면 오프라인에서도 분석할 수 있습니다.

## 주요 기능

| 단계 | 내용 |
| --- | --- |
| 입력 | 6개 카메라 선택: LASCO C2/C3 1024 JPEG(12분 간격), GOES-19 CCOR-1·SOLAR-1 CCOR-2 1204×1205 JPEG(15분), STEREO-A COR2-A(15분)·HI1-A(40분) 1024 PNG. 프레임 간격은 파일명 시각에서 자동 계산해 속도 환산에 사용 |
| 카메라 프로파일 | `comet_model.json`의 `cameras`(512 분석 공간): 태양 중심(`cx,cy`), 마스크 중심/반경(`mask_cx,cy`, `inner,outer`), 분면 기준점, 텍스트/로고 마스크 박스, 기본 프레임 간격(`gap_min`), `max_peaks`, `min_cos_turn`, `max_perp`, 별 드리프트 규칙(`star_angle_deg` — CCOR/STEREO는 0으로 비활성), 속도 하드컷. HI1-A는 태양이 프레임 오른쪽 밖(가상 태양 중심 614,256) |
| 전처리 | 512×512 리사이즈 → 3프레임 시간 중앙값 배경 차감 → 마스크(차폐막·시야·타임스탬프/로고) → 링 평균 제거(sharp map) |
| 피크 | 3×3 스무딩, 적응 임계값(0.6 × 99.9th percentile, 최소 6.0), 5×5 로컬 최대값, 프레임당 C2 110 / C3 160 / CCOR 130 / COR2A 130 / HI1A 150 개. **v18 FOV 경계·정보바 마스킹**: 피크 주변 반경 r=10px 디스크의 검은 dead 픽셀(val ≤ 4) 비율이 15% 이상이면 FOV 경계 피크로 제외하고, CCOR-1/CCOR-2는 하단 정보바·FOV 아래 경계 가드(`y ≥ int(512 × 0.85) = 435`, 실제 시야 하단 경계 448px 안쪽 13px) 행의 피크를 제외합니다(제외 수는 결과의 `fov_border_filtered`에 집계). |
| 궤적 | 3프레임 등속 직선 매칭(허용 스텝 비율 0.35~2.8, cos_turn ≥ 0.95/0.90, perp ≤ 1.6/1.3) |
| 하드컷 | 학습된 카메라별 속도 분포 기반 (1024 정규화 px/h, 프레임 간격 반영): C2 24.78~147.56, C3 3.5~26.73, CCOR-1 0.95~25.26, CCOR-2 1.25~24.23, COR2A 8.42~56.03, HI1A 3.38~22.49 |
| 점수 | fit 20 + 밝기 일관성 8 + 강도 8 + 품질(SNR) 12 + 혜성군 유사도(mixture) 18 + 형태(morph_model) 14 + 속도 타당성 20, 배경 별은 ×0.30 (C2/C3는 기존 `star_angle_deg` 규칙, v16부터 CCOR1/CCOR2/COR2A/HI1A도 동적 별 벡터로 판별해 ×0.30). **v18 점상 코어 검증**: sharp 맵에서 프레임별 `local_snr = (3×3 최대 − 고리 5~9px 중앙값) / max(고리 5~9px 표준편차, 1.0)`과 `conc = (r≤3 양의 sharp 합) / (r≤9 양의 sharp 합)`를 계산해, 3프레임 모두 `local_snr ≥ 3.0`(3프레임 일관성)이고 평균 `conc ≥ 0.15`인 트랙만 확실 후보(70점+)로 올라갑니다. 통과하지 못한 넓고 흐릿한 코로나 가스 요동은 점수를 69.0점으로 상한 처리해 약한 후보로만 남습니다. |
| 필터 | 배경 별(+X 수평 드리프트, v16 동적 공통 이동 벡터) 분리, 70점 이상 확실 후보(최대 5), 70점 미만 약한 후보는 기본 접힘 토글 버튼(`약한 후보 N개 보기 ▾`, 최대 10개, 블링크용 `pts_512`·좌표·속도·혜성군 포함)으로 펼쳐 확인 |
| 대조 | 모델에 담긴 2026년 정규화 보고 80건 궤적(1024 UL 폴리라인)과 기하학적 대조(방향·속도·태양방향·거리 40px). CCOR/STEREO는 좌표계가 달라 LASCO 대조 대상에서 제외됨을 결과 카드에 표시 |
| 자동모드 | 6개 카메라 각각의 자동모드 슬라이드 토글(`C2`, `C3`, `CCOR-1`, `CCOR-2`, `COR2-A`, `HI1-A` 자동모드). 켜면 바로 1회 확인 후 15초마다 새 사진 확인(같은 3장이면 재분석 생략). **v14 정상 연속 3장 필터**(`pickConsecutive3` / `_pick_consecutive_3`): 카메라별 기준 간격(C2/C3 12분 → 6~24분, CCOR-1/CCOR-2/COR2-A 15분 → 7.5~30분, HI1-A 40분 → 20~80분) 안에 들어오는 인접 간격의 **가장 최신 연속 3장**만 분석합니다. 맨 끝에 위성 수신 갭(예: `00:36 → 03:48 → 04:00`, 192분 점프)이 끼면 그 직전 정상 연속 3장(`00:12, 00:24, 00:36`)을 유지하고 상태줄에 `⏳ 위성 수신 갭 감지 (최신 04:00 · 연속 3장 대기 중, 직전 연속 3장 유지)`를 표시합니다. 하루 전체에 연속 3장이 없으면 분석하지 않고 `⏳ 정상 연속 3장(12분/15분/40분 간격) 대기 중` 상태로 대기합니다. 소스: C2/C3 NASA SOHO `REPROCESSING/Completed/{YYYY}/{c2\|c3}/{YYYYMMDD}/`, CCOR-1/CCOR-2 NOAA SWPC `products/ccor{1,2}/jpegs.json`(직접 CORS), STEREO-A NRL SECCHI `png/a/{cor2\|hi}/{YYYY}/{YYYYMMDD}/1024/`(r.jina.ai 목록 + images.weserv.nl PNG). 각 카메라가 자기만의 결과 카드(`📡 … 실시간 감시 결과`)에 ① 최신 3장 파일명·UTC/KST 시각, ② 미니 블링크 비교기(프레임 전환·재생), ③ 확실 후보(70점+)·약한 후보 펼치기 토글·배경별 수, ④ 공식 사진 폴더 링크를 따로 표시. 2개 이상 카메라를 동시에 켜면 `⚡ 여러 카메라 동시 자동 감시 중 …` 배너. `☀️ 화면 안 꺼짐`(Screen Wake Lock), `🔔 발견 알림음`(Web Audio C5-E5-G5-C6 차임벨, 기본 ON)·`🔊 소리 테스트` 버튼, `📸 새 사진 알림음`(G5→B5 2음 딩동, 기본 ON)·`🔊 새 사진 소리` 버튼도 그대로 |
| 시간 점프 가드 (v14) | 수동 업로드·일반 분석에서도 `gap12`/`gap23` 비율이 2.0을 넘거나 `gap_min`이 기준 간격의 2배를 넘으면 비정상 시간 점프로 간주해 `is_uniform_cadence: false`·`cadence_warning` 안내를 내려주고 점수에 ×0.75 감점을 적용합니다(71.6점 → 53.7점처럼 70점+ 확실 후보 승격에서 제외). 정상 간격(기존 10개 시나리오)은 영향받지 않습니다. |
| 새 사진 알림음 (v15) | 자동모드(6개 카메라 모두: C2·C3·CCOR-1·CCOR-2·COR2-A·HI1-A)에서 새 3장 키(`latest_key`)를 받아 분석을 마쳤을 때, **70점 이상 확실 후보가 발견되면 기존 4음 발견 차임벨(`playDiscoveryChime`, C5-E5-G5-C6)만** 울리고 **두 소리가 겹치지 않게** 하며, 확실 후보가 없으면 **짧은 2음 새 사진 딩동(`playNewPhotoChime`, G5 783.99Hz → B5 987.77Hz, 사인파, 약 0.35초)**이 울립니다. `변화 없음 · 최신 3장 그대로`로 스킵될 때는 울리지 않습니다. 토글 `📸 새 사진 알림음`(`newPhotoSoundToggle`, 기본 ON, localStorage `sohoNewPhotoSound`), 테스트 버튼 `🔊 새 사진 소리`(`testPhotoChimeBtn`), 상태줄 `photoChimeLine`을 제공하며, 자동모드 토글을 켜거나 테스트 버튼을 누르면 `unlockDiscoveryAudio()`로 모바일 브라우저 오디오 잠금을 함께 풉니다. |
| 동적 배경 별 필터 (v16) | `star_angle_deg == 0`인 카메라(CCOR1·CCOR2·COR2A·HI1A)에서 ① 약한 피크 패스(`max(PEAK_MIN_THR, 0.30×p99.9)`, 프레임당 최대 400피크)로 3프레임 피크를 매칭해 직선·등속 트랙을 모으고, 방향 15° 이내·속도 ±40%(또는 step 차이 2.5px 이내)가 겹치는 **3개 이상 공통 이동 벡터**를 지배 별 흐름 `star_flow`(방향·속도·dx·dy·step·support)로 판정합니다. ② 이 벡터와 일치하거나, CCOR-1처럼 `dx > 0`·스텝당 `|dy| <= 1.5px`·3~14px/h인 겉보기 수평 별 흐름이 별 무리 벡터와 20° 이내·속도 0.5~1.8배 이내이면 `is_star: true`·`is_star_drift: true`로 분류해 `bg_stars`/`filtered_stars`에 빼고 점수 ×0.30으로 확실 후보(70점+)에서 제외합니다. ③ 기존 C2/C3의 `star_angle_deg` 판별은 그대로 유지해 기존 10개 시나리오 점수는 변하지 않으며, Python(`app.py`)과 JS(`engine.js`)가 같은 `star_flow`·별 분류·점수를 냅니다. 실사례(2026-12-21 CCOR-1 05:15/05:30/05:45, 78점 수평 8px/h 후보)는 `star_flow` 0°·8px/h·support 4로 검출되어 `확실 후보 0개 · 배경별 1개`로 걸러지고, 같은 날 12-15 CCOR1 Kreutz 혜성(78.1점)·COR2A 혜성(74.8점)은 그대로 검출됩니다. |
| 최근 24시간 발견 기록 (v17→v19) | 수동 분석과 6개 카메라 자동모드·밀린 후보 검사에서 **70점 이상 확실 후보**(배경 별 제외)가 나오면 `localStorage` 키 `soho_comet_history_12h_v1`(v17 키 이름은 기존 기록 호환을 위해 유지)에 저장합니다. v19부터 저장 시각 `detectedAt` 기준 **24시간** 동안 유지되며 로드/렌더/저장 시 24시간이 지난 항목은 자동 제거됩니다. 같은 카메라 + 같은 3프레임(파일명 또는 프레임 시각 3개) + 평균 좌표 거리 8px 이내면 중복 추가하지 않고 더 높은 점수 등 최신 정보로 합칩니다. 상단 카드 `📜 최근 24시간 발견 기록 (70점+)`에는 최신순으로 카메라(`C2`, `CCOR-1` 등)·점수(`78.1점`)·예측 군(`Kreutz`)·발견 시각(KST `HH:MM:SS`)과 궤적 한 줄(`05:00 x=22.3, y=55.6 → 05:12 x=72.7, y=33.3 → 05:24 x=125.5, y=54.7`, UTC `HH:MM` + 원본 좌표 `pts_orig`, 파일명에 시각이 없으면 `1번·2번·3번` 폴백)을 보여 주고, 항목별 작은 `복사` 버튼(클립보드 복사 + `복사됨` 피드백)과 전체 `기록 비우기` 버튼을 제공합니다. |
| 밀린 후보 검사 (v17→v19) | 카메라별 마지막 분석 프레임(`lastFrameTimeMs`/`lastFile`)과 마지막 앱 확인 시각(`lastCheckedAt`)을 `localStorage` 키 `soho_comet_last_seen_v1`에 저장합니다. `📜 최근 24시간 발견 기록 (70점+)` 패널의 **`⏪ 밀린 후보 검사 (최대 24시간)`** 버튼(실행 중 `⏹️ 중지`)을 누르면 6개 카메라(`C2`·`C3`·`CCOR-1`·`CCOR-2`·`COR2-A`·`HI1-A`)의 프레임 목록을 받아 `last_seen` 이후 첫 새 프레임의 **앞 2장을 겹친 연속 3장 슬라이딩 윈도우**를 만들고, 정상 간격(0.5~2.0 × 카메라 기준 간격)을 벗어나는 시간 점프 구간은 건너뜁니다. v19부터 최대 범위가 **24시간**(`BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000`)이라 최초 방문·24시간 지난 `last_seen`은 최신 프레임 기준 직전 24시간의 모든 정상 3장 윈도우를 스캔하고, 24시간을 넘는 구간은 컷합니다. `last_seen`이 24시간 이내면 밀린 구간만 검사하며, **`🕓 24시간 전체 다시 검사`** 버튼으로 언제든 최근 24시간 전체를 다시 훑을 수 있습니다. 각 구간을 순서대로 분석하며 `C2 15/112 스캔 중 · 전체 15/320` 진행 텍스트와 진행 바, 카메라별 상태 행을 실시간 갱신(`yieldFrame()`으로 UI 양보)하고, 70점 이상 확실 후보가 나오면 즉시 24시간 기록에 저장·목록 갱신·발견 알림음을 울립니다. 밀린 구간이 없는 카메라는 `최신 상태(밀린 구간 없음)`로 빠르게 스킵하고, 카메라 스캔이 성공적으로 끝나면 `last_seen`을 해당 카메라 최신 프레임 시각으로 갱신합니다. 날짜 경계를 넘는 24시간을 위해 C2/C3는 어제+오늘 UTC 폴더를 모두 조회하고, CCOR1/CCOR2는 `jpegs.json`에 24시간 컷, SECCHI(COR2-A/HI1-A)는 최신 3개 날짜 폴더를 읽습니다. PWA는 `engine.js`를 직접 실행하고 Pickle 미니앱은 `/api/latest?backlog=1(&since=...)`, `/api/latest_image`, `/api/analyze`를 통해 동일하게 동작합니다. |
| FOV·점상 코어·시간 정규화 별 필터 (v18) | ① **FOV 경계·정보바 마스킹**: 모든 카메라에서 피크 주변 r=10px 디스크에 검은 dead 픽셀(val ≤ 4)이 15% 이상이면 FOV 경계 피크로 제외합니다. CCOR-1/CCOR-2는 원본 JPEG의 유효 시야 안에도 0 루미넌스 그림자(차폐막 지지대·어두운 스트리머 틈)가 있어 val ≤ 4 규칙을 적용하면 12-15 실제 혜성(78.1점)·v16 drift 별까지 걸리므로, 대신 하단 정보바+시야 아래 경계 가드(`y ≥ int(512 × 0.85) = 435`)만 적용합니다. ② **국소 SNR·점상 코어 검증**: 프레임별 sharp 맵에서 `local_snr = (3×3 최대 − 링 5~9px 중앙값) / max(링 표준편차, 1.0)`, `conc = (r≤3 양의 합)/(r≤9 양의 합)`을 계산해 3프레임 모두 `local_snr ≥ 3.0` + 평균 `conc ≥ 0.15`가 아니면 점수를 69.0으로 상한(확실 후보 승격 차단)합니다. ③ **시간 정규화 별 속도 벡터**: 15분+30분처럼 프레임 간격이 다를 때도 `gap12_min`·`gap23_min`으로 각 구간을 1024 px/h 속도 벡터 `(vx_px_hr, vy_px_hr)`로 환산해 등속·직선 여부를 판정하고, `star_flow`에 `vx_px_hr`·`vy_px_hr`를 함께 출력합니다(간격이 같으면 v16과 동일한 계산). 실사례 검증: 같은 날 19:25 오탐 4건(COR2-A 15+30분 73.8점 → 왼쪽(−X) 별 벡터로 `bg_stars` 이동, CCOR-1 73.4점 → 하단 경계 피크 제거, CCOR-1 72.2/71.4점 → 점상 코어 미통과로 69.0점 약한 후보)이 모두 확실 후보 0개가 되고, CCOR1 78.1점·COR2A 74.8점·C2 합성 71.6점과 v16 CCOR1 drift 사례는 그대로 통과합니다. |
| 밀린 후보 검사 24시간 확장 (v19) | **`BACKLOG_WINDOW_MS = 24 * 60 * 60 * 1000`**: 밀린 후보 검사의 최대 범위를 24시간으로 늘렸습니다. 최초 방문(`last_seen` 없음)이거나 `last_seen`이 24시간보다 오래된 경우에는 최신 프레임 시각(없으면 현재 시각)을 끝점으로 한 **직전 24시간의 모든 정상 연속 3장 윈도우**를 스캔합니다(기존 최신 10프레임 제한 해제 — C2 12분 간격이면 최대 ~119개 윈도우). `last_seen`이 24시간 이내면 기존처럼 `last_seen` 이후(앞 2장 겹침) ~ 최신만 스캔하고, 언제든 **`🕓 24시간 전체 다시 검사`** 버튼으로 최근 24시간 전체를 다시 훑을 수 있습니다. 24시간을 넘는 프레임·구간은 컷(`cutFrames`). C2/C3는 24시간 창이 UTC 날짜 경계를 넘으므로 **어제 UTC + 오늘 UTC 날짜 폴더 2개를 모두 조회**하고(PWA·Pickle 백엔드 `/api/latest?backlog=1` 모두), CCOR1/CCOR2는 `jpegs.json` 목록에 24시간 컷만 적용하며, COR2A/HI1A(SECCHI)는 업로드 지연을 감안해 **최신 3개 날짜 폴더**(최신 가용 프레임 기준 24시간 구간)를 읽습니다. 진행 표시(`C2 15/112 스캔 중 · 전체 15/320`), 진행 바, `⏹️ 중지`는 `yieldFrame()`(`requestAnimationFrame`)으로 매 구간 UI를 다시 그려 부드럽게 반응합니다. 발견 기록 보관도 24시간(`DISCOVERY_HISTORY_TTL_MS = 24h`, 제목 `📜 최근 24시간 발견 기록 (70점+)`)으로 늘렸습니다. |
| SECCHI 타임아웃·에러 처리 (v20) | 2026-12-22 실제 `밀린 후보 검사`에서 `COR2-A · 확인 실패: SECCHI 연도 폴더에 날짜가 없습니다` / `HI1-A · 확인 실패: SECCHI 연도 폴더에 날짜가 없습니다`가 뜬 버그를 고쳤습니다. ① **응답 검증**: `fetchDirText(url, opts)`에 `validate` 콜백을 추가해, SECCHI 연도 폴더 조회는 `\d{8}(?=\/)` 날짜 항목이 없으면(프록시 에러 HTML·빈 페이지 등) 실패로 보고 다음 경로를 시도합니다. 날짜 폴더 목록도 카메라 PNG 이름 또는 Apache `Index of`가 없으면 에러 페이지로 간주합니다. ② **경로·타임아웃**: `secchi.nrl.navy.mil` 전용 `SECCHI_DIR_SOURCES`는 `r.jina.ai`를 **30초** 타임아웃으로 먼저 시도하고, `direct`는 3초짜리 짧은 시도로 줄였으며(5초씩 버리는 현상 개선), `allorigins`·`codetabs`(7초) 뒤에 `r.jina.ai`를 **25초**로 1회 재시도합니다(`_t` 캐시 버스터 새로 발급). `r.jina.ai` 요청은 `queueJinaFetch()`로 직렬화해 동시 부하를 막고, `fetchDirText`는 `budgetMs`로 한 번의 조회 예산을 제한합니다. ③ **localStorage 폴백**: 성공한 연도 폴더 날짜 목록(`days`)을 `localStorage` 키 `soho_comet_secchi_days_v1`에 24시간 TTL(`SECCHI_DAY_CACHE_TTL_MS`)로 저장하고, 메모리 캐시는 5분입니다. 네트워크 타임아웃/검증 실패 시 24시간 이내의 마지막 성공 목록으로 계속 진행하며 `⚠️ SECCHI 서버 지연 · 저장된 날짜 목록으로 계속` 안내를 자동모드 상태줄과 밀린 후보 검사 행에 표시합니다. 처음부터 캐시도 없고 모든 경로가 실패하면 `SECCHI 서버 응답 지연(잠시 후 재시도)`로 정확히 안내합니다. ④ `fetchSecchiLatestNames`와 `fetchSecchiBacklogNames`가 공용 헬퍼 `fetchSecchiDaysList`·`fetchSecchiDayNames`를 씁니다. ⑤ Pickle 백엔드 `app.py`도 같은 원칙으로 미니앱 요청 제한(10초) 안에 답하도록 direct 2.5초 프로브 → `r.jina.ai` 미러(캐시 버스터 `_t` + `X-No-Cache`, 5.5초, 필요 시 1회 재시도)와 전체 8초 예산을 쓰고, 응답 검증과 성공한 날짜 목록의 `DATA_DIR/secchi_days_cache.json` 24시간 TTL 폴백 캐시를 구현하며, `api/latest`의 `notice` 필드와 `SECCHI 서버 응답 지연(잠시 후 재시도)` 메시지를 돌려주고 미니앱 페이지가 이를 표시합니다. |

## 자동모드와 CORS

- NASA `soho.nascom.nasa.gov`는 `Access-Control-Allow-Origin` 헤더가 없어서 브라우저에서 직접 `fetch`할 수 없습니다. 그래서 GitHub Pages(정적) 버전은 **폴더 목록**을 `r.jina.ai` 렌더링 텍스트로, **1024 JPEG 바이너리**를 `images.weserv.nl`/`wsrv.nl` 이미지 CDN(CORS `*`)을 통해 받고, 안 되면 `api.allorigins.win`·`api.codetabs.com` 를 마지막으로 시도합니다.
- NOAA SWPC CCOR-1/CCOR-2(`services.swpc.noaa.gov/products/ccor{1,2}/jpegs.json`, `/jpegs/*.jpg`)는 `Access-Control-Allow-Origin: *`를 보내므로 브라우저가 직접 받습니다(15분 간격, 실제 JPEG 크기 1204×1205).
- NRL SECCHI STEREO-A(`secchi.nrl.navy.mil/png/a/{cor2,hi}/…`)는 CORS 헤더가 없어 폴더 목록(연도 → 최신 날짜 폴더 → `/1024/`)을 `r.jina.ai`(캐시 버스터 `_t` + `X-No-Cache`)로, 1024 PNG를 `images.weserv.nl`(URL 전체 인코딩)로 받습니다. v20부터 SECCHI 목록은 `r.jina.ai` 30초 우선 → `direct` 3초 → 공개 릴레이 → `r.jina.ai` 25초 재시도 순서에 응답 검증과 `soho_comet_secchi_days_v1` 24시간 폴백 캐시를 갖췄습니다(아래 `SECCHI 타임아웃·에러 처리 (v20)` 참고). 최신 날짜 폴더는 5분간 캐시하고, HI1-A는 하루 폴더에 `tbh1A`/`tbh2A`가 섞여 있어 `tbh1A`만 고릅니다. (2026-12-21 기준 SECCHI 최신 게시일 2026-12-18)
- `stereo-ssc.nascom.nasa.gov`는 연결이 거부되어 사용하지 않습니다.
- `r.jina.ai`는 같은 원본 URL의 결과를 캐시해 폴더 목록이 `..._0030`에 멈춘 채 갱신되지 않았습니다(v11 버그). 그래서 v12부터는 NASA Apache 인덱스가 무시하는 쿼리스트링에 매 요청 다른 `_t` 캐시 버스터를 붙이고(`bustUrlCache()`/`jinaLiveUrl()`, 실시간 Sungrazer 보고 목록에도 적용) `X-No-Cache: true` 헤더를 함께 보냅니다. NASA 원본은 `?_t=...`가 붙어도 같은 목록을 주고, `r.jina.ai`는 이 헤더의 OPTIONS preflight를 허용함을 curl로 확인했습니다.
- 이 경로는 외부 무료 릴레이에 의존하므로, 릴레이가 막히거나 느려지면 자동모드 상태줄에 `확인 실패: ...`가 표시됩니다(수동 업로드·분석은 정상 동작). `images.weserv.nl`은 JPEG를 재인코딩(약 78KB)하므로 원본과 픽셀 차이가 조금 있지만, 실제 C2 프레임 3장 비교에서 후보 좌표·점수는 사실상 동일했습니다.
- Pickle 미니앱 버전은 백엔드가 직접 받아오므로(`GET api/latest?cam=c2|c3|ccor1|ccor2|cor2a|hi1a`, `GET api/latest_image?cam=..&name=..`) CORS 없이 100% 서버 경유로 동작합니다. v14부터 `api/latest`는 전체 후보 목록을 `_pick_consecutive_3()`로 거른 뒤 선택된 3장만 `files`로 돌려주고 `cadence_status`(`ok`/`gap_jump`/`waiting`)·`cadence_message`·`names`·`gap12_min`·`gap23_min`을 함께 보냅니다. v19부터 `api/latest?backlog=1`은 24시간 범위를 위해 C2/C3는 어제+오늘 UTC 날짜 폴더를 모두, SECCHI(HI1-A/COR2-A)는 최신 3개 날짜 폴더를 돌려주며 `names`에 그 구간의 모든 프레임을 담습니다. v20부터 백엔드 SECCHI 조회는 direct 2.5초 프로브 → `r.jina.ai` 미러(5.5초, 1회 재시도)와 전체 8초 예산, `DATA_DIR/secchi_days_cache.json` 24시간 폴백 캐시를 쓰며, 폴백을 쓰면 `api/latest` 응답에 `notice`를 담고 서버 지연 시 `SECCHI 서버 응답 지연(잠시 후 재시도)` 오류를 돌려줍니다.

## 카메라별 학습 데이터 (v13)

- **LASCO C2/C3**: 2000~2026 Sungrazer x-y 파일 4,164 + 2026 보고 245 = 4,409건 (기존 모델 그대로)
- **CCOR-1/CCOR-2**: `/reports` 목록 page=0~149 (4,500행)에서 카메라 CCOR1 1,093·CCOR2 216건을 골라 상세 1,278건의 프레임 좌표·Image Size·원점(Upper Left 등)을 정규화 → 중복 제거·속도 이상치 제거 후 CCOR-1 709건(2025~2026), CCOR-2 141건(2026). 보고 좌표는 원본 FITS 2048×1920 UL 기준이라 실측한 SWPC JPEG 변환(CCOR-1 JPEG/raw 0.40·회전 ≈ -1.5°, CCOR-2 0.45·회전 ≈ 162°)으로 1024 정규화 분석 공간 속도로 환산하고 분면을 회전 보정했습니다.
- **STEREO-A COR2-A/HI1-A**: `/confirmation_lists`의 `STEREO_Confs.txt`+`conf_20xx.txt`에서 확인 120건(카메라별 HI1A 101, HI1B 10, COR2A 3, COR2B 1 등, 2008~2019). Sungrazer는 STEREO 픽셀 궤적을 공개하지 않으므로(구 Yahoo STEREOHunter 링크 소실, `/reports`에 STEREO 카메라 없음) 속도·궤적 통계는 2000~2026 LASCO C2/C3의 **각속도(deg/h) 분포**를 실측 SECCHI 판축척(COR2-A 127.5 px/deg, HI1-A 51.2 px/deg, 1024 정규화)으로 환산해 만들었고, 그 근거를 `meta.stereo_note`에 남겼습니다.
- **형태(morph_model)**: 실제 CCOR-1(20프레임)·CCOR-2(21프레임)·COR2-A/HI1-A(각 4프레임) 공개 아카이브 이미지로 엔진을 실행해 검증했고, LASCO 패치로 학습한 morph_model을 모든 카메라에 동일 적용합니다.

## 파일 구성

```
index.html          메인 페이지 (다크 UI + 블링크 비교기 + 결과 카드 + PWA 연결)
engine.js           브라우저 분석 엔진 (app.py 로직 1:1 포팅 + 카메라 프로파일)
comet_model.json    2000~2026 학습 모델 (C2/C3 4,409 + CCOR-1 709 + CCOR-2 141 + STEREO 확인 114)
manifest.json       PWA 매니페스트 (standalone, #080c16)
sw.js               서비스 워커 (앱 셸 캐시, 오프라인)
icons/              192·512·180·32 PNG 아이콘
tests/              JS↔Python 동등성 검증 스크립트와 픽스처 (CCOR1/CCOR2/COR2A/HI1A 포함)
tools/make_icons.py 아이콘 생성 스크립트
```

## 버전 규칙

- 화면 상단 헤더에 현재 버전 배지(`v20`)가 표시됩니다. 배지 문구는 `index.html`의 `const APP_VERSION = 'v20';` 상수를 그대로 따릅니다.
- 앱을 업데이트할 때마다 `index.html`의 `APP_VERSION`(`v20` → `v21`)과 `sw.js`의 `CACHE_NAME`(`soho-comet-ai-shell-v20` → `soho-comet-ai-shell-v21`)을 **1씩 함께** 올립니다. 두 값이 어긋나면 서비스워커가 새 앱 셸을 받지 못하거나 화면에 옛 버전이 남습니다.
- Pickle 미니앱 페이지(`SOHO 혜성 AI 탐색기`)도 같은 `APP_VERSION` 배지를 쓰며, 두 페이지와 `sw.js`의 버전 일치는 `tests/version_sync_harness.py`가 자동 검사합니다.

## 로컬에서 실행

```bash
cd soho-comet-ai-site
python3 -m http.server 8080
# 브라우저에서 http://localhost:8080/ 열기
```

## 검증

`tests/gen_fixtures.py`는 실제 SOHO 샘플 프레임(및 합성 혜성 프레임)을 기존 Flask `/api/analyze`에 넣어
Python 결과와 512×512 그레이스케일 입력을 저장하고, `tests/run_engine_js.py`는 같은 입력을
QuickJS로 `engine.js`에 넣어 결과 JSON을 비교합니다.

```bash
python3 tests/gen_fixtures.py   # 픽스처 재생성 (기존 백엔드 필요)
python3 tests/run_engine_js.py  # JS ↔ Python 비교 (tolerance 1e-9)
python3 tests/wake_lock_harness.py  # ☀️ 화면 안 꺼짐(Wake Lock) 스모크 테스트
python3 tests/auto_independent_harness.py  # C2·C3 동시 자동모드 독립 패널 테스트 (PWA)
python3 tests/mini_app_auto_independent_harness.py  # 같은 테스트를 Pickle 미니앱 페이지에
python3 tests/discovery_chime_harness.py  # 🔔 발견 알림음·배너·오디오 unlock 테스트 (PWA)
python3 tests/discovery_chime_harness.py ../../mini-apps/soho-comet-ai/index.html  # 같은 테스트를 Pickle 미니앱 페이지에
python3 tests/weak_toggle_harness.py  # 🔽 약한 후보 펼치기·접기 토글 테스트 (PWA)
python3 tests/weak_toggle_harness.py ../../mini-apps/soho-comet-ai/index.html  # 같은 테스트를 Pickle 미니앱 페이지에
python3 tests/version_sync_harness.py  # 🏷️ 화면 버전 배지·APP_VERSION·sw.js CACHE_NAME 일치 검사 (PWA+미니앱)
python3 tests/cache_bust_harness.py  # 🧹 r.jina.ai 실시간 목록 캐시 우회(?_t= + X-No-Cache) 회귀 검사
python3 tests/time_jump_gap_harness.py  # ⏳ v14 정상 연속 3장 선택·시간 점프 차단·비균일 간격 감점 검사 (PWA+미니앱+JS/Python)
python3 tests/new_photo_chime_harness.py  # 📸 v15 새 사진 알림음·6개 카메라 자동모드 검사 (PWA)
python3 tests/new_photo_chime_harness.py ../../mini-apps/soho-comet-ai/index.html  # 같은 테스트를 Pickle 미니앱 페이지에
python3 tests/ccor1_star_drift_harness.py  # 🌠 v16 CCOR-1 실제 배경 별 차단·기존 10개 시나리오 유지·Python↔JS 별 분류 일치 검사
python3 tests/discovery_history_12h_harness.py  # 📜 v19 24시간 발견 기록·자동 만료·중복 방지·복사/reload + ⏪ 밀린 후보 검사 (PWA)
python3 tests/discovery_history_12h_harness.py ../../mini-apps/soho-comet-ai/index.html  # 같은 v19 하네스를 Pickle 미니앱 페이지에
python3 tests/backlog_24h_harness.py  # ⏪ v19 밀린 후보 검사 24시간 확장: 어제+오늘 UTC 폴더, 10프레임 제한 해제, 24시간 컷, 전체 재검사·중지, 미니앱 백엔드 (PWA+미니앱+app.py)
python3 tests/v20_secchi_resilience_harness.py  # 🔧 v20 SECCHI 타임아웃·에러 HTML 스킵·r.jina.ai 재시도·localStorage 폴백·정확한 지연 메시지 (PWA+미니앱+app.py)
python3 tests/v18_false_positive_upgrade_harness.py  # 🚀 v18 FOV 경계·점상 코어·시간 정규화 별 필터: 실사례 오탐 4건 차단 + 기존 10개·v16 drift 유지 + Python↔JS 일치 + 현재 버전 동기화
```

검증 결과: 10개 시나리오(C2/C3 실사진, 간격 넓은 C2/C3, 합성 C2/C3 혜성, v13 CCOR1/CCOR2/COR2A/HI1A 실사진 3프레임) 모두 필드 단위 완전 일치
(후보 점수·좌표·혜성군·형태 유사도·기등록 대조·임계값·카메라 프로파일·v14 cadence 필드·v16 `is_star`/`filtered_stars`/`star_flow` 포함), `knownMatch`·`speedPlausibility`(6개 카메라 경계 스윕)·`parseReportsHtml` 단위 테스트 통과.
Wake Lock 하네스 15/15, 자동모드 독립 패널 하네스 PWA 51/51·미니앱 43/43, 발견 알림음 하네스 PWA 65/65·미니앱 65/65, 약한 후보 토글 하네스 PWA 36/36·미니앱 34/34, 버전 동기화 하네스 12/12, 실시간 목록 캐시 우회 하네스 10/10, v14 시간 점프 가드 하네스 50/50, v15 새 사진 알림음 하네스 PWA 49/49·미니앱 49/49, v16 CCOR-1 동적 배경 별 필터 하네스 18/18, v19 24시간 발견 기록·밀린 후보 검사 하네스 PWA 46/46·미니앱 46/46, v19 밀린 후보 검사 24시간 확장 하네스(PWA+미니앱+백엔드) 55/55, v20 SECCHI 타임아웃·에러 처리 하네스(PWA+미니앱+백엔드) 46/46, v18 FOV·점상 코어·시간 정규화 별 필터 하네스 43/43 통과.

## 개인정보

- 분석에 쓰는 사진과 512px 그레이스케일 배열은 **브라우저 메모리 안에서만** 처리되며 어디로도 업로드되지 않습니다.
- 실시간 Sungrazer 목록(4번 섹션)만 공개 페이지 `sungrazer.nrl.navy.mil/reports`를 읽으려고 시도하며, 브라우저 CORS로 막히면 공개 읽기용 릴레이(HTML 프록시, 최후에는 `r.jina.ai` 마크다운 변환)를 거칩니다. 이 경우에도 사용자의 사진은 전송되지 않습니다.

## 배포

정적 호스팅이면 어디든(예: GitHub Pages `main` 브랜치 `/`) 그대로 올리면 됩니다. 서비스 워커는 `./` 기준 상대경로라 하위 경로(`https://mac130323.github.io/soho-comat-ai/`)에서도 동작합니다.

- `tools/deploy.sh`: 레포 생성 → `main` 푸시 → GitHub Pages 활성화(`main`, `/`) → 빌드 상태 확인까지 한 번에 합니다.
- Pickle GitHub App 설치 토큰에는 `contents:write` 등은 있으나 레포 생성/Pages 권한이 없어, 최초 레포 생성(`createRepository`)과 Pages 활성화 API는 거절될 수 있습니다. 그때는 사용자가 `https://github.com/new` 에서 public 레포 `soho-comat-ai` 를 만들고, Pages는 Settings → Pages → Deploy from a branch → `main` / (root) 에서 한 번 켜면 됩니다.
