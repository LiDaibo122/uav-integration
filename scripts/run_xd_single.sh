#!/usr/bin/env bash
set -e
source "$(dirname "${BASH_SOURCE[0]}")/xd_single_env.sh"
# Isolated SITL instance only; never change real-vehicle parameters here.
printf '%s\n' 'param set-default COM_RC_IN_MODE 1' 'param set-default COM_RCL_EXCEPT 4' > "$integration_root/runs/xd_single/px4_config/px4-rc.params"
if [[ -n "${XD_FLEET_LAUNCH:-}" ]]; then
  exec roslaunch "$XD_FLEET_LAUNCH" "$@"
fi
exec roslaunch uav_ground_bridge xd_single.launch "$@"
