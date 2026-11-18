#!/usr/bin/env bash
set -e
integration_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Download and unpack into this repository's ignored runtime directory.
# No sudo and no changes to /opt/ros or other ROS source packages.
deps_root="$integration_root/runs/ros_deps"
mkdir -p "$deps_root/downloads" "$deps_root/root"
cd "$deps_root/downloads"
for package in ros-noetic-vision-msgs ros-noetic-tf2-sensor-msgs; do
  apt-get download "$package"
done
for package in *.deb; do dpkg-deb -x "$package" "$deps_root/root"; done
touch "$deps_root/root/opt/ros/noetic/.catkin"
sha256sum ./*.deb > "$deps_root/downloads.sha256"
