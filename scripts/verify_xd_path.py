#!/usr/bin/env python3
"""Submit one forward test route to XD planning; observe its correlated result."""
import json
import math
from pathlib import Path
import time
import rospy
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Odometry, Path as RosPath
from xd_uav_task_allocate.msg import PlannerStatus
from tf.transformations import euler_from_quaternion


if __name__ == '__main__':
    rospy.init_node('ground_route_check', anonymous=True)
    goal = int(time.time()) % (2 ** 32)
    statuses = []
    latest = []
    rospy.Subscriber('/uav1/planning/status', PlannerStatus,
                     lambda m: statuses.append(m) if m.goal_id == goal else None)
    rospy.Subscriber('/uav1/state_estimator/main/frames/world/odom', Odometry,
                     lambda m: latest.__setitem__(slice(None), [m]))
    publisher = rospy.Publisher('/uav1/planning/task_path', RosPath, queue_size=1)
    deadline = time.monotonic() + 10
    while time.monotonic() < deadline and (not latest or not publisher.get_num_connections()):
        time.sleep(0.05)
    if not latest or not publisher.get_num_connections():
        raise SystemExit('World odometry or planning subscriber unavailable')
    start = latest[0]
    if start.header.frame_id != 'world' or (rospy.Time.now() - start.header.stamp).to_sec() > 0.5:
        raise SystemExit('World position not valid/fresh')
    p, q = start.pose.pose.position, start.pose.pose.orientation
    yaw = euler_from_quaternion((q.x, q.y, q.z, q.w))[2]
    route = RosPath()
    route.header.frame_id = 'world'
    route.header.stamp = rospy.Time.now()
    points = []
    for distance in (0, 200, 400):
        pose = PoseStamped()
        pose.header.frame_id, pose.header.seq, pose.header.stamp = 'world', goal, route.header.stamp
        pose.pose.position.x = p.x + distance * math.cos(yaw)
        pose.pose.position.y = p.y + distance * math.sin(yaw)
        pose.pose.position.z = p.z
        pose.pose.orientation.w = 1
        route.poses.append(pose)
        points.append([pose.pose.position.x, pose.pose.position.y, pose.pose.position.z])
    publisher.publish(route)
    print(json.dumps({'goal_id': goal, 'frame_id': 'world', 'points_m': points}), flush=True)
    deadline, seen = time.monotonic() + 90, 0
    result = {'goal_id': goal, 'vehicle_id': 'uav1', 'points_m': points, 'completed': False}
    while time.monotonic() < deadline:
        if len(statuses) > seen:
            for status in statuses[seen:]:
                print(json.dumps({'goal_id': goal, 'state': status.state, 'detail': status.detail}), flush=True)
            seen = len(statuses)
            if statuses[-1].state in (PlannerStatus.REACHED, PlannerStatus.BLOCKED, PlannerStatus.FAILED):
                result['completed'] = statuses[-1].state == PlannerStatus.REACHED
                break
        time.sleep(0.1)
    if latest:
        end = latest[0].pose.pose.position
        result['displacement_m'] = math.hypot(end.x - p.x, end.y - p.y)
        result['end_position_m'] = [end.x, end.y, end.z]
    result['statuses'] = [{'state': s.state, 'detail': s.detail} for s in statuses]
    destination = Path(__file__).resolve().parents[1] / 'runs/xd_single/path_result.json'
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if not result['completed']:
        raise SystemExit(1)
