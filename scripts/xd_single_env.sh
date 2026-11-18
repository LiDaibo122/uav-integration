#!/usr/bin/env bash
# Source this in each terminal; no processes or flight commands are started here.
integration_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
px4_root="${PX4_ROOT:-/home/ldb/PX4-Autopilot}"
source "$integration_root/runs/xd_single_ws/devel/setup.bash"
export PYTHONPATH="$integration_root/runs/ros_deps/root/opt/ros/noetic/lib/python3/dist-packages:${PYTHONPATH:-}"
export ROS_MASTER_URI=http://127.0.0.1:11321
export ROS_IP=127.0.0.1
unset ROS_HOSTNAME
export GAZEBO_MASTER_URI=http://127.0.0.1:11361
export GAZEBO_IP=127.0.0.1
export GAZEBO_MODEL_DATABASE_URI=''
export ROS_PACKAGE_PATH="$px4_root:$px4_root/Tools/sitl_gazebo:$ROS_PACKAGE_PATH"
export GAZEBO_PLUGIN_PATH="$px4_root/build/px4_sitl_default/build_gazebo:${GAZEBO_PLUGIN_PATH:-}"
export GAZEBO_MODEL_PATH="$px4_root/Tools/sitl_gazebo/models:${GAZEBO_MODEL_PATH:-}"
export LD_LIBRARY_PATH="$px4_root/build/px4_sitl_default/build_gazebo:${LD_LIBRARY_PATH:-}"
export ROS_HOME="$integration_root/runs/xd_single/ros_home"
export ROS_LOG_DIR="$integration_root/runs/xd_single/ros_logs"
export QT_QPA_PLATFORM=xcb
export LIBGL_ALWAYS_SOFTWARE=1
mkdir -p "$ROS_HOME" "$ROS_LOG_DIR" "$integration_root/runs/xd_single/px4_config"
export PATH="$integration_root/runs/xd_single/px4_config:$PATH"
