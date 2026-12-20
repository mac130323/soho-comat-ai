#!/usr/bin/env bash
# GitHub Pages 배포 스크립트 (Pickle GitHub 커넥션용)
#   1) mac130323/soho-comet-ai public 레포가 없으면 생성
#   2) main 브랜치를 푸시
#   3) GitHub Pages (main, /) 활성화 시도
# 레포 생성은 GitHub App 설치 토큰에 권한(administration)이 없어 거절될 수 있음.
# 그 경우 사용자가 https://github.com/new 에서 public 레포 soho-comet-ai 를 한 번 만들면
# 이 스크립트를 다시 실행하면 푸시(contents:write)까지 진행됨.
set -euo pipefail
cd "$(dirname "$0")/.."

REPO="mac130323/soho-comet-ai"
DESC="SOHO 혜성 AI 탐색기 — 브라우저에서 바로 분석하는 LASCO C2/C3 혜성 후보 탐지 PWA"

if ! gh repo view "$REPO" >/dev/null 2>&1; then
  echo "==> creating public repo $REPO"
  gh repo create "$REPO" --public --description "$DESC"
fi

if ! git remote get-url origin >/dev/null 2>&1; then
  git remote add origin "https://github.com/$REPO.git"
fi

echo "==> pushing main"
git push -u origin main

echo "==> enabling GitHub Pages (main /)"
if ! gh api -X POST "repos/$REPO/pages" --input - <<'JSON'
{"source": {"branch": "main", "path": "/"}}
JSON
then
  echo "!! Pages 활성화 API가 거절되었습니다."
  echo "   GitHub 웹에서 Settings → Pages → Source: Deploy from a branch → main / (root) → Save 를 한 번 눌러 주세요."
  echo "   잠시 뒤 https://mac130323.github.io/soho-comet-ai/ 에서 확인하세요."
  exit 0
fi

echo "==> waiting for Pages build..."
for i in $(seq 1 20); do
  STATUS=$(gh api "repos/$REPO/pages" --jq '.status' 2>/dev/null || echo unknown)
  echo "   [$i] pages status: $STATUS"
  if [ "$STATUS" = "built" ]; then break; fi
  sleep 10
done
echo "URL: https://mac130323.github.io/soho-comet-ai/"
