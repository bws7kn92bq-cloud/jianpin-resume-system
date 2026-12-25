#!/bin/bash
# 鉴聘一键启动：./start.sh        （真实模型）
#              LLM_MOCK=1 ./start.sh （离线假模型，只测流程）
cd "$(dirname "$0")"
PORT=${PORT:-8000}
IP=$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')
echo "本机打开：  http://127.0.0.1:$PORT"
[ -n "$IP" ] && echo "同一 Wi-Fi 的电脑/手机打开：  http://$IP:$PORT"
echo "演示账号：${JIANPIN_DEMO_USER:-admin}"
echo "演示密码：${JIANPIN_DEMO_PASSWORD:-jianpin2026}"
exec uv run uvicorn app.main:app --host 0.0.0.0 --port "$PORT" --log-level warning
