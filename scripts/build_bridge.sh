#!/usr/bin/env bash
set -e
integration_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
bridge_workspace="$integration_root/runs/bridge_ws"
bridge_source="$integration_root/ros/src/uav_ground_bridge"
source /opt/ros/noetic/setup.bash
mkdir -p "$bridge_workspace/src"
bridge_link="$bridge_workspace/src/uav_ground_bridge"
if [[ -e "$bridge_link" || -L "$bridge_link" ]]; then
  if [[ "$(readlink -f "$bridge_link")" != "$bridge_source" ]]; then
    echo "Workspace package path is occupied: $bridge_link" >&2
    exit 1
  fi
else
  ln -s "$bridge_source" "$bridge_link"
fi
catkin_make -C "$bridge_workspace" -DPYTHON_EXECUTABLE=/usr/bin/python3 "$@"
