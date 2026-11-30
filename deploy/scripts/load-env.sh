#!/bin/bash
# SSM Parameter Store의 /team-contrib-referee/* 를 /etc/team-contrib-referee/env 로 받아 온다.
#   /team-contrib-referee/DB_HOST      → DB_HOST="..."
#   /team-contrib-referee/DB_PASSWORD  → DB_PASSWORD="..."   (SecureString은 복호화해서 받음)
# EC2 인스턴스 역할에 ssm:GetParametersByPath 권한이 있어야 한다.
set -euo pipefail

PREFIX="${PARAM_PREFIX:-/team-contrib-referee}"
ENV_DIR=/etc/team-contrib-referee
ENV_FILE="$ENV_DIR/env"

# 리전은 인스턴스 메타데이터(IMDSv2)에서 읽는다 (AWS_REGION을 주면 그 값 사용)
REGION="${AWS_REGION:-}"
if [[ -z "$REGION" ]]; then
    TOKEN=$(curl -sf -X PUT http://169.254.169.254/latest/api/token -H "X-aws-ec2-metadata-token-ttl-seconds: 60")
    REGION=$(curl -sf -H "X-aws-ec2-metadata-token: $TOKEN" http://169.254.169.254/latest/meta-data/placement/region)
fi

mkdir -p "$ENV_DIR"
TMP=$(mktemp "$ENV_DIR/env.XXXXXX")
trap 'rm -f "$TMP"' EXIT

aws ssm get-parameters-by-path --region "$REGION" --path "$PREFIX/" --with-decryption \
    --query 'Parameters[*].[Name,Value]' --output text |
while IFS=$'\t' read -r name value; do
    key="${name##*/}"
    # 이 파일은 systemd(EnvironmentFile)와 bash(source)가 모두 읽는다. 둘이 다르게 해석하는 문자는 받지 않는다.
    if LC_ALL=C grep -q '[^ -~]' <<< "$value"; then
        echo "오류: $name 값에 한글 등 영문이 아닌 문자가 있습니다. 설명 문구가 아니라 실제 값을 넣었는지 확인하세요." >&2
        exit 1
    fi
    if [[ "$value" == *[\$\"\\\`]* ]]; then
        echo "오류: $name 값에 \$ \" \\ \` 문자는 쓸 수 없습니다. 영문·숫자 위주로 바꿔 주세요." >&2
        exit 1
    fi
    printf '%s="%s"\n' "$key" "$value"
done > "$TMP"

for required in DB_HOST DB_USER DB_PASSWORD; do
    if ! grep -q "^${required}=" "$TMP"; then
        echo "필수 파라미터가 없습니다: $PREFIX/$required" >&2
        exit 1
    fi
done

chmod 600 "$TMP"
mv "$TMP" "$ENV_FILE"
trap - EXIT
echo "환경변수 $(wc -l < "$ENV_FILE")개를 $ENV_FILE 에 저장했습니다 (리전 $REGION)"
