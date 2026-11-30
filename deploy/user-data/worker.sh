#!/bin/bash
# 워커 EC2 "사용자 데이터"에 그대로 붙여넣는다. 첫 부팅 때 한 번 실행된다.
# 진행 상황: sudo tail -f /var/log/referee-install.log
REPO=https://github.com/w0ne23/team-contrib-referee.git
BRANCH=master

dnf install -y -q git
git clone --branch "$BRANCH" "$REPO" /opt/team-contrib-referee
bash /opt/team-contrib-referee/deploy/scripts/install.sh worker
