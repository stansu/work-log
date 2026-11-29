#!/usr/bin/env bash
# 把 auto-out 裝成 systemd 使用者計時器（不需要 root）
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
UNIT="$HOME/.config/systemd/user"

mkdir -p "$UNIT"
sed "s|__DIR__|$DIR|g" "$DIR/deploy/wl-out.service" > "$UNIT/wl-out.service"
cp "$DIR/deploy/wl-out.timer" "$UNIT/wl-out.timer"

systemctl --user daemon-reload
systemctl --user enable --now wl-out.timer

echo "已安裝。接下來每 5 分鐘會檢查一次。"
systemctl --user list-timers wl-out.timer --no-pager || true
