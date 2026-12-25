#!/bin/bash
# 公网试用：./start_public.sh      用空的试用库，不碰正式数据。关掉这个窗口（Ctrl+C）链接就失效。
# 只读本目录；需要先装 cloudflared：brew install cloudflared
cd "$(dirname "$0")" || exit 1
command -v cloudflared >/dev/null || { echo "还没装 cloudflared，先运行：brew install cloudflared"; exit 1; }
PORT=${PORT:-8020}
lsof -tiTCP:"$PORT" -sTCP:LISTEN >/dev/null && { echo "端口 $PORT 已被占用"; exit 1; }
mkdir -p data/trial && chmod 700 data/trial
export JIANPIN_PUBLIC=1 LLM_CACHE=0
# Never reuse the repository's demo database. A fresh file keeps old candidate
# data out of a public trial while still allowing callers to opt into a path.
export JIANPIN_DB=${JIANPIN_DB:-$PWD/data/trial/public-$(date +%Y%m%d%H%M%S)-$$.db}
export JIANPIN_CODE=$(openssl rand -hex 12)
export LLM_MAX_CALLS=${LLM_MAX_CALLS:-300}
LOG=$(mktemp)
uv run uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --log-level warning & APP=$!
trap 'kill $APP $TUN 2>/dev/null; rm -f "$LOG"' EXIT
trap 'exit 130' INT TERM
for _ in $(seq 1 40); do curl -s --noproxy '*' -o /dev/null "http://127.0.0.1:$PORT/static/app.css" && break; sleep 0.5; done
cloudflared tunnel --no-autoupdate --protocol http2 --url "http://127.0.0.1:$PORT" >"$LOG" 2>&1 & TUN=$!
URL=""
for _ in $(seq 1 60); do URL=$(grep -oE 'https://[a-z0-9-]+\.trycloudflare\.com' "$LOG" | grep -v '//api\.' | head -1); [ -n "$URL" ] && break; kill -0 $TUN 2>/dev/null || break; sleep 1; done
[ -z "$URL" ] && { echo "隧道没建起来："; tail -5 "$LOG"; exit 1; }
echo; echo "发给试用者（含访问码，只发给信任的人）："; echo "  $URL/?code=$JIANPIN_CODE"
echo "演示账号：${JIANPIN_DEMO_USER:-admin}"
echo "演示密码：${JIANPIN_DEMO_PASSWORD:-jianpin2026}"
echo "模型调用上限 $LLM_MAX_CALLS 次。Ctrl+C 结束试用。"
if command -v caffeinate >/dev/null; then
  caffeinate -is -w $TUN & wait $TUN
else
  wait $TUN
fi
