#!/usr/bin/env bash
set -e
integration_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
xd_root="${XD_ROOT:-$integration_root/../xd-uav-system}"
workspace="$integration_root/runs/xd_single_ws"
source /opt/ros/noetic/setup.bash
if [[ -d "$integration_root/runs/ros_deps/root/opt/ros/noetic" ]]; then
  export CMAKE_PREFIX_PATH="$integration_root/runs/ros_deps/root/opt/ros/noetic:$CMAKE_PREFIX_PATH"
fi
mkdir -p "$workspace/src"
for package in xd_uav_controller xd_uav_control_manager xd_uav_state_estimators xd_uav_single_tf_manager xd_uav_world_tf_manager xd_uav_track sar_yolo_detector xd_uav_task_execute target_geolocation xd_uav_task_allocate xd_uav_planning uav_ground_bridge; do
  if [[ "$package" == uav_ground_bridge ]]; then
    source_path="$(realpath -e "$integration_root/ros/src/$package")"
  else
    source_path="$(realpath -e "$xd_root/src/$package")"
  fi
  link="$workspace/src/$package"
  if [[ -e "$link" || -L "$link" ]]; then
    [[ "$(readlink -f "$link")" == "$source_path" ]] || { echo "Occupied: $link" >&2; exit 1; }
  else
    ln -s "$source_path" "$link"
  fi
done
# Build only runtime C++ nodes and ROS messages; detection/track binaries are not needed for this flight.
catkin_make -C "$workspace" -j2 -l2 -DPYTHON_EXECUTABLE=/usr/bin/python3 -DCMAKE_BUILD_TYPE=Release -DCMAKE_MODULE_PATH=/usr/share/cmake/geographiclib controller_node control_manager_node multi_source_estimator_node odometry_adapter_manager_node single_tf_manager_node gps_global_alignment_node world_tf_manager_node xd_uav_planning_generate_messages xd_uav_task_allocate_generate_messages "$@"
