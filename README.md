# ☄️ SOHO 혜성 AI 탐색기 (PWA)

SOHO LASCO **C2 / C3** 코로나그래프 연속 사진 3장을 고르면, **서버 없이 브라우저 안에서** 혜성 후보 궤적과 Sungrazer 보고용 1024 기준 좌표를 뽑아 주는 정적 웹앱(PWA)입니다.

- 기존 Flask 백엔드(`app.py`)의 탐지·점수 로직을 순수 JavaScript(`engine.js`, Canvas + TypedArray)로 1:1 포팅했습니다.
- 2000~2026년 Sungrazer 4,409건 학습 모델(`comet_model.json`, 약 60 KB)을 그대로 포함했습니다.
- GitHub Pages 같은 정적 호스팅에 폴더째 올리면 바로 동작합니다. 설치(PWA)하면 오프라인에서도 분석할 수 있습니다.

## 주요 기능

| 단계 | 내용 |
| --- | --- |
| 입력 | LASCO C2/C3 512×512(원본 1024) 연속 3장, 약 12분 간격 기준 |
| 전처리 | 512×512 리사이즈 → 3프레임 시간 중앙값 배경 차감 → 마스크(차폐막·시야·타임스탬프 제거) → 링 평균 제거(sharp map) |
| 피크 | 3×3 스무딩, 적응 임계값(0.6 × 99.9th percentile, 최소 6.0), 5×5 로컬 최대값, 프레임당 C2 110 / C3 160 개 |
| 궤적 | 3프레임 등속 직선 매칭(허용 스텝 비율 0.35~2.8, cos_turn ≥ 0.95/0.90, perp ≤ 1.6/1.3) |
| 하드컷 | 학습된 속도 분포 기반 C2 24.78~147.56 px/h, C3 3.5~26.73 px/h (0.7×p0.5 ~ 1.35×p99.5) |
| 점수 | fit 20 + 밝기 일관성 8 + 강도 8 + 품질(SNR) 12 + 혜성군 유사도(mixture) 18 + 형태(morph_model) 14 + 속도 타당성 20, 배경 별은 ×0.30 |
| 필터 | 배경 별(+X 수평 드리프트) 분리, 70점 이상 확실 후보(최대 5), 70점 미만 약한 후보는 기본 접힘 토글 버튼(`약한 후보 N개 보기 ▾`, 최대 10개, 블링크용 `pts_512`·좌표·속도·혜성군 포함)으로 펼쳐 확인 |
| 대조 | 모델에 담긴 2026년 정규화 보고 80건 궤적(1024 UL 폴리라인)과 기하학적 대조(방향·속도·태양방향·거리 40px) |
| 자동모드 | `C2 자동모드` / `C3 자동모드` 슬라이드 토글. NASA SOHO `REPROCESSING/Completed/{YYYY}/{c2\|c3}/{YYYYMMDD}/`(00시 UTC 직후 3장 미만이면 전날 폴더까지)에서 최신 `*_1024.jpg` 3장을 받아 해당 카메라 전용 자동 뷰로 분석. C2와 C3는 각각 자기만의 결과 카드(`📡 C2 실시간 감시 결과` / `📡 C3 실시간 감시 결과`)에 ① 최신 3장 파일명·UTC/KST 시각, ② 미니 블링크 비교기(프레임 전환·재생), ③ 확실 후보(70점+)·약한 후보 펼치기 토글·배경별 수를 따로 표시하고, 수동 업로드/분석 결과(2·3번 섹션)는 자동모드와 서로 덮어쓰지 않음. 켜자마자 1회, 이후 15초마다 새 사진 확인(같은 3장이면 재분석 생략). 두 스위치를 동시에 켜면 `⚡ C2·C3 동시 자동 감시 중 — 네트워크 사용량이 늘어나지만 C2와 C3 결과는 아래에 각각 따로 표시돼요!` 배너 표시. 같은 영역의 `☀️ 화면 안 꺼짐` 슬라이드 토글은 Screen Wake Lock API로 분석 중 화면이 꺼지지 않게 유지(탭으로 돌아오면 자동 재획득, 미지원 브라우저는 안내 문구 표시). `🔔 발견 알림음` 슬라이드 토글(기본 ON)과 `🔊 소리 테스트` 버튼: 자동모드가 새 3장을 분석해 70점 이상 확실 후보(`confirmed.length > 0`)를 찾으면 Web Audio API로 합성한 C5-E5-G5-C6 4음 우주 차임벨(`playDiscoveryChime()`, 외부 오디오 파일 없음)을 1회 울리고 상태줄·배너에 `🔔 혜성 의심 후보 발견!`를 표시(같은 3장 재확인 생략 시·알림음 OFF 시에는 울리지 않음, 자동모드/알림음 토글 ON·테스트 버튼 클릭 때 `AudioContext.resume()`으로 자동재생 제한 해제) |
| UI | 다크 테마, 블링크 비교기(자동 재생/프레임 선택), 후보 오버레이, C2/C3 오늘 폴더 링크(UTC 자동 갱신), 실시간 Sungrazer 보고 목록 |

## 자동모드와 CORS

- NASA `soho.nascom.nasa.gov`는 `Access-Control-Allow-Origin` 헤더가 없어서 브라우저에서 직접 `fetch`할 수 없습니다. 그래서 GitHub Pages(정적) 버전은 **폴더 목록**을 `r.jina.ai` 렌더링 텍스트로, **1024 JPEG 바이너리**를 `images.weserv.nl`/`wsrv.nl` 이미지 CDN(CORS `*`)을 통해 받고, 안 되면 `api.allorigins.win`·`api.codetabs.com` 를 마지막으로 시도합니다.
- `r.jina.ai`는 같은 원본 URL의 결과를 캐시해 폴더 목록이 `..._0030`에 멈춘 채 갱신되지 않았습니다(v11 버그). 그래서 v12부터는 NASA Apache 인덱스가 무시하는 쿼리스트링에 매 요청 다른 `_t` 캐시 버스터를 붙이고(`bustUrlCache()`/`jinaLiveUrl()`, 실시간 Sungrazer 보고 목록에도 적용) `X-No-Cache: true` 헤더를 함께 보냅니다. NASA 원본은 `?_t=...`가 붙어도 같은 목록을 주고, `r.jina.ai`는 이 헤더의 OPTIONS preflight를 허용함을 curl로 확인했습니다.
- 이 경로는 외부 무료 릴레이에 의존하므로, 릴레이가 막히거나 느려지면 자동모드 상태줄에 `확인 실패: ...`가 표시됩니다(수동 업로드·분석은 정상 동작). `images.weserv.nl`은 JPEG를 재인코딩(약 78KB)하므로 원본과 픽셀 차이가 조금 있지만, 실제 C2 프레임 3장 비교에서 후보 좌표·점수는 사실상 동일했습니다.
- Pickle 미니앱 버전은 백엔드가 NASA에서 직접 받아오므로(`GET api/latest?cam=c2|c3`, `GET api/latest_image?cam=..&name=..`) CORS 없이 100% 서버 경유로 동작합니다.

## 파일 구성

```
index.html          메인 페이지 (다크 UI + 블링크 비교기 + 결과 카드 + PWA 연결)
engine.js           브라우저 분석 엔진 (app.py 로직 1:1 포팅)
comet_model.json    2000~2026 학습 모델 (comet_model_data.py에서 추출, 4,409건)
manifest.json       PWA 매니페스트 (standalone, #080c16)
sw.js               서비스 워커 (앱 셸 캐시, 오프라인)
icons/              192·512·180·32 PNG 아이콘
tests/              JS↔Python 동등성 검증 스크립트와 픽스처
tools/make_icons.py 아이콘 생성 스크립트
```

## 버전 규칙

- 화면 상단 헤더에 현재 버전 배지(`v12`)가 표시됩니다. 배지 문구는 `index.html`의 `const APP_VERSION = 'v12';` 상수를 그대로 따릅니다.
- 앱을 업데이트할 때마다 `index.html`의 `APP_VERSION`(`v12` → `v13`)과 `sw.js`의 `CACHE_NAME`(`soho-comet-ai-shell-v12` → `soho-comet-ai-shell-v13`)을 **1씩 함께** 올립니다. 두 값이 어긋나면 서비스워커가 새 앱 셸을 받지 못하거나 화면에 옛 버전이 남습니다.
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
```

검증 결과: 6개 시나리오(C2/C3 실사진, 간격 넓은 C2/C3, 합성 C2/C3 혜성) 모두 필드 단위 완전 일치
(후보 점수·좌표·혜성군·형태 유사도·기등록 대조·임계값 포함), `knownMatch`·`speedPlausibility`·`parseReportsHtml` 단위 테스트 통과.
Wake Lock 하네스 15/15, 자동모드 독립 패널 하네스 PWA 30/30·미니앱 28/28, 발견 알림음 하네스 PWA 38/38·미니앱 38/38, 약한 후보 토글 하네스 PWA 35/35·미니앱 33/33, 버전 동기화 하네스 12/12, 실시간 목록 캐시 우회 하네스 10/10 통과.

## 개인정보

- 분석에 쓰는 사진과 512px 그레이스케일 배열은 **브라우저 메모리 안에서만** 처리되며 어디로도 업로드되지 않습니다.
- 실시간 Sungrazer 목록(4번 섹션)만 공개 페이지 `sungrazer.nrl.navy.mil/reports`를 읽으려고 시도하며, 브라우저 CORS로 막히면 공개 읽기용 릴레이(HTML 프록시, 최후에는 `r.jina.ai` 마크다운 변환)를 거칩니다. 이 경우에도 사용자의 사진은 전송되지 않습니다.

## 배포

정적 호스팅이면 어디든(예: GitHub Pages `main` 브랜치 `/`) 그대로 올리면 됩니다. 서비스 워커는 `./` 기준 상대경로라 하위 경로(`https://mac130323.github.io/soho-comat-ai/`)에서도 동작합니다.

- `tools/deploy.sh`: 레포 생성 → `main` 푸시 → GitHub Pages 활성화(`main`, `/`) → 빌드 상태 확인까지 한 번에 합니다.
- Pickle GitHub App 설치 토큰에는 `contents:write` 등은 있으나 레포 생성/Pages 권한이 없어, 최초 레포 생성(`createRepository`)과 Pages 활성화 API는 거절될 수 있습니다. 그때는 사용자가 `https://github.com/new` 에서 public 레포 `soho-comat-ai` 를 만들고, Pages는 Settings → Pages → Deploy from a branch → `main` / (root) 에서 한 번 켜면 됩니다.
