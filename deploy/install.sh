#!/usr/bin/env bash
# 把 auto-out 裝成 systemd 使用者計時器（不需要 root）
set -euo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"
UNIT="$HOME/.config/systemd/user"

mkdir -p "$UNIT"
for name in wl-out wl-sync; do
  sed "s|__DIR__|$DIR|g" "$DIR/deploy/$name.service" > "$UNIT/$name.service"
  cp "$DIR/deploy/$name.timer" "$UNIT/$name.timer"
done

systemctl --user daemon-reload
systemctl --user enable --now wl-out.timer
systemctl --user enable --now wl-sync.timer

echo "已安裝："
echo "  wl-out.timer   每 5 分鐘檢查是否該打下班卡"
echo "  wl-sync.timer  每天 20:00 同步當月資料到本機資料庫"
systemctl --user list-timers 'wl-*' --no-pager || true
