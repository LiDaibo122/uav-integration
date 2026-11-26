#!/usr/bin/env bash
set -e
source "$(dirname "${BASH_SOURCE[0]}")/xd_single_env.sh"
cd "${GROUND_STATION_ROOT:-$integration_root/../ground_station}"

bridge_ready() {
  rosparam get /ground_bridge/bridge/xd_single_commands 2>/dev/null | grep -qi true
}
for ((attempt=0; attempt<90; attempt++)); do
  if bridge_ready; then break; fi
  sleep 1
done
if ! bridge_ready; then
  echo '未等到 XD 仿真桥接节点，请查看 tmux 的 log 窗口。' >&2
  exit 1
fi
if [[ -x "$HOME/.local/bin/ollama-start" ]]; then
  "$HOME/.local/bin/ollama-start"
fi
exec python3 server/app.py --xd-single --port 11844
