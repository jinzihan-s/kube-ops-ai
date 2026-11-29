#!/usr/bin/env bash
set -Eeuo pipefail

IMAGE="${1:?必须提供镜像名称}"
APP_NAME="kube-ops"
STATE_DIR="/opt/kube-ops-releases"
RUN_ID="$(date +%s)-$$"
CANDIDATE="kube-ops-check-${RUN_ID}"
BACKUP="kube-ops-backup-${RUN_ID}"

# 同一台服务器上的发布操作串行执行。
exec 9>"${STATE_DIR}/release.lock"
flock -n 9 || {
    echo "另一个发布正在执行"
    exit 1
}

case "$IMAGE" in
    kube-ops-ai:*) ;;
    *) echo "仅允许发布 kube-ops-ai 镜像"; exit 1 ;;
esac

docker image inspect "$IMAGE" >/dev/null

OLD_EXISTS=false
OLD_STOPPED=false
NEW_CREATED=false
SUCCESS=false

container_exists() {
    docker container inspect "$1" >/dev/null 2>&1
}

start_container() {
    local name="$1"
    local publish="$2"
    local ports=()

    if [ "$publish" = "yes" ]; then
        ports=(-p 8080:8000)
    fi

    docker run -d \
        --name "$name" \
        --label managed-by=kube-ops-release \
        --restart unless-stopped \
        "${ports[@]}" \
        --mount type=bind,src=/opt/kube-ops/.env,dst=/opt/kube-ops/.env,readonly \
        --mount type=bind,src=/opt/kube-ops/config,dst=/opt/kube-ops/config,readonly \
        "$IMAGE"
}

wait_healthy() {
    local name="$1"
    local state
    local health

    for attempt in $(seq 1 45); do
        state=$(docker inspect --format '{{.State.Status}}' "$name")
        health=$(docker inspect \
            --format '{{if .State.Health}}{{.State.Health.Status}}{{end}}' "$name")

        if [ "$state" != "running" ]; then
            break
        fi

        if [ "$health" = "healthy" ]; then
            return 0
        fi

        sleep 2
    done

    echo "容器健康检查失败：$name"
    docker logs --tail 80 "$name"
    return 1
}

verify_application() {
    docker exec "$1" python -c '
import json
import os
import urllib.request

def get(path):
    with urllib.request.urlopen(
        "http://127.0.0.1:8000" + path, timeout=30
    ) as response:
        return json.load(response)

if get("/api/version")["version"] != os.environ["APP_VERSION"]:
    raise RuntimeError("版本接口校验失败")

nodes = get("/api/clusters/lab/nodes")
if not nodes.get("nodes"):
    raise RuntimeError("集群查询没有返回节点")

print("应用版本和集群连接验证通过")
'
}

cleanup() {
    local exit_code=$?
    trap - EXIT

    if container_exists "$CANDIDATE"; then
        docker rm -f "$CANDIDATE" || true
    fi

    if [ "$SUCCESS" != "true" ]; then
        if [ "$NEW_CREATED" = "true" ] && container_exists "$APP_NAME"; then
            docker logs --tail 80 "$APP_NAME" || true
            docker rm -f "$APP_NAME" || true
        fi

        if [ "$OLD_EXISTS" = "true" ]; then
            if container_exists "$BACKUP"; then
                docker rename "$BACKUP" "$APP_NAME" || true
            fi

            if [ "$OLD_STOPPED" = "true" ]; then
                echo "正在恢复发布前的容器"
                if docker start "$APP_NAME" && wait_healthy "$APP_NAME"; then
                    echo "发布前版本已恢复"
                else
                    echo "自动恢复失败，需要人工检查"
                fi
            fi
        fi
    fi

    exit "$exit_code"
}
trap cleanup EXIT

# 先验证候选版本，不占用正式端口。
start_container "$CANDIDATE" no
wait_healthy "$CANDIDATE"
verify_application "$CANDIDATE"
docker rm -f "$CANDIDATE"

# 已有正式容器时，确认它属于这套发布流程。
if container_exists "$APP_NAME"; then
    owner=$(docker inspect \
        --format '{{index .Config.Labels "managed-by"}}' "$APP_NAME")

    if [ "$owner" != "kube-ops-release" ]; then
        echo "同名容器尚未纳入发布管理，请先人工确认"
        exit 1
    fi

    OLD_EXISTS=true
    docker stop "$APP_NAME"
    OLD_STOPPED=true
    docker rename "$APP_NAME" "$BACKUP"
fi

# 标记创建尝试，覆盖 docker run 失败但留下容器的情况。
NEW_CREATED=true
start_container "$APP_NAME" yes
wait_healthy "$APP_NAME"
verify_application "$APP_NAME"

# 从宿主机正式端口再验证一次。
python3 - <<'PY'
import json
import urllib.request

opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
with opener.open("http://127.0.0.1:8080/healthz", timeout=10) as response:
    if json.load(response).get("status") != "ok":
        raise RuntimeError("正式端口健康检查失败")
PY

# 成功后写入版本记录。临时文件和目标文件在同一目录。
export RELEASE_IMAGE="$IMAGE"
python3 - <<'PY'
import json
import os
from datetime import datetime, timezone
from pathlib import Path

root = Path("/opt/kube-ops-releases")
current = root / "current.json"

def replace_json(path, value):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(
        json.dumps(value, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temporary.replace(path)

record = {
    "image": os.environ["RELEASE_IMAGE"],
    "action": os.environ.get("ACTION", "MANUAL"),
    "build_number": os.environ.get("BUILD_NUMBER", ""),
    "source_commit": os.environ.get("SOURCE_COMMIT", ""),
    "time": datetime.now(timezone.utc).isoformat(),
}

if current.exists():
    replace_json(
        root / "previous.json",
        json.loads(current.read_text(encoding="utf-8")),
    )

replace_json(current, record)

with (root / "history.jsonl").open("a", encoding="utf-8") as stream:
    stream.write(json.dumps(record, ensure_ascii=False) + "\n")
PY

SUCCESS=true

# 成功后清理备用容器，历史镜像保留。
if container_exists "$BACKUP"; then
    docker rm "$BACKUP" || echo "备用容器待人工清理：$BACKUP"
fi

echo "发布成功：$IMAGE"
