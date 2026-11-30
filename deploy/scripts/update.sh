#!/bin/bash
# 새 코드 반영. Session Manager로 각 서버에 접속해서 실행한다.
#   sudo bash /opt/team-contrib-referee/deploy/scripts/update.sh
# 웹 서버인지 워커인지는 설치된 서비스로 판단한다.
set -euo pipefail

APP_DIR=/opt/team-contrib-referee
BRANCH="${BRANCH:-master}"
cd "$APP_DIR"

git fetch --quiet origin
git checkout --quiet "$BRANCH"
git reset --quiet --hard "origin/$BRANCH"
echo "코드: $(git log --oneline -1)"

.venv/bin/pip install -q -r backend/requirements.txt

if systemctl list-unit-files referee-api.service &>/dev/null && [[ -f /etc/systemd/system/referee-api.service ]]; then
    NODE_BIN=$(ls -d /usr/lib/nodejs*/bin 2>/dev/null | sort -V | tail -1 || true)
    [[ -n "$NODE_BIN" ]] && export PATH="$NODE_BIN:$PATH"
    (cd frontend && npm ci --no-audit --no-fund --silent && npm run build)
    cp deploy/nginx/nginx.conf /etc/nginx/nginx.conf && nginx -t && systemctl reload nginx
    (set -a; source /etc/team-contrib-referee/env; set +a; cd backend && ../.venv/bin/python -m scripts.init_db)   # env 파일은 root만 읽을 수 있음
    systemctl restart referee-api
    sleep 3
    curl -sf http://127.0.0.1/api/health && echo " ← 웹 서버 업데이트 완료"
fi

if [[ -f /etc/systemd/system/referee-worker.service ]]; then
    systemctl restart referee-worker
    systemctl is-active referee-worker && echo "워커 업데이트 완료"
fi
