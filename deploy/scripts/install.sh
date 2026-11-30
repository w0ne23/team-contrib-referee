#!/bin/bash
# EC2(Amazon Linux 2023) 설치 스크립트. user-data가 코드를 받은 뒤 root로 실행한다.
#   bash deploy/scripts/install.sh web      # Nginx + API (+ 스키마 적용)
#   bash deploy/scripts/install.sh worker   # 수집 워커
# 로그: /var/log/referee-install.log
#
# 테스트용 환경변수: SKIP_SYSTEMD=1 (컨테이너처럼 systemd가 없을 때), SKIP_SWAP=1
set -euo pipefail

ROLE="${1:-}"
if [[ "$ROLE" != "web" && "$ROLE" != "worker" ]]; then
    echo "사용법: $0 web|worker" >&2
    exit 1
fi

APP_DIR=/opt/team-contrib-referee
APP_USER=referee
exec > >(tee -a /var/log/referee-install.log) 2>&1
echo "===== $(date -Is) install ($ROLE) ====="
cd "$APP_DIR"

# 1) 메모리가 작은 인스턴스(t3.micro, 1GB)에서 pip/npm 빌드가 죽지 않도록 스왑 1GB
if [[ "${SKIP_SWAP:-0}" != 1 && ! -f /swapfile ]]; then
    dd if=/dev/zero of=/swapfile bs=1M count=1024 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    echo '/swapfile swap swap defaults 0 0' >> /etc/fstab
fi

# 2) 패키지
dnf install -y -q git python3.12 python3.12-pip || dnf install -y -q git python3.11 python3.11-pip
PY=$(command -v python3.12 || command -v python3.11)
echo "Python: $($PY --version)"

if [[ "$ROLE" == "web" ]]; then
    dnf install -y -q nginx
    dnf install -y -q nodejs22 nodejs22-npm 2>/dev/null || dnf install -y -q nodejs20 nodejs20-npm
    # Amazon Linux는 nodejs22를 node-22 같은 이름으로 설치하므로 PATH에서 찾는다
    NODE_BIN=$(ls -d /usr/lib/nodejs*/bin 2>/dev/null | sort -V | tail -1 || true)
    [[ -n "$NODE_BIN" ]] && export PATH="$NODE_BIN:$PATH"
    echo "Node: $(node --version)"
fi

# 3) 실행 계정 (로그인 불가 시스템 계정)
id "$APP_USER" &>/dev/null || useradd --system --no-create-home --shell /sbin/nologin "$APP_USER"

# 4) 백엔드 의존성
[[ -d .venv ]] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r backend/requirements.txt

# 5) 웹: 프론트 빌드 + Nginx
if [[ "$ROLE" == "web" ]]; then
    (cd frontend && npm ci --no-audit --no-fund && npm run build)
    cp deploy/nginx/nginx.conf /etc/nginx/nginx.conf
    nginx -t
fi

chmod +x deploy/scripts/*.sh

if [[ "${SKIP_SYSTEMD:-0}" == 1 ]]; then
    echo "SKIP_SYSTEMD=1: 서비스 등록을 건너뜁니다"
    exit 0
fi

# 6) 서비스 등록·시작
cp deploy/systemd/referee-env.service /etc/systemd/system/
if [[ "$ROLE" == "web" ]]; then
    cp deploy/systemd/referee-api.service /etc/systemd/system/
else
    cp deploy/systemd/referee-worker.service /etc/systemd/system/
fi
systemctl daemon-reload
systemctl enable referee-env.service
systemctl restart referee-env.service   # 다시 실행할 때도 Parameter Store 값을 새로 읽는다

if [[ "$ROLE" == "web" ]]; then
    # 스키마 적용 (CREATE TABLE IF NOT EXISTS라 웹 서버 두 대가 각각 실행해도 안전)
    (set -a; source /etc/team-contrib-referee/env; set +a; cd backend && ../.venv/bin/python -m scripts.init_db)   # env 파일은 root만 읽을 수 있음
    systemctl enable --now referee-api.service nginx
    sleep 3
    curl -sf http://127.0.0.1/api/health && echo " ← 헬스체크 성공"
else
    systemctl enable --now referee-worker.service
fi

echo "===== $(date -Is) install ($ROLE) 완료 ====="
