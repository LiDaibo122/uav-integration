#!/usr/bin/env python3
"""Ground-side one-shot requests to XD public services, never PX4 setpoints."""
import argparse
import json
import math
import re
import time


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['takeoff', 'land-home', 'cancel-path'])
    parser.add_argument('--vehicle', default='uav1')
    parser.add_argument('--altitude', type=float, default=40.0)
    parser.add_argument('--goal-id', type=int)
    args = parser.parse_args()
    if not re.fullmatch(r'uav[1-9][0-9]*', args.vehicle):
        parser.error('vehicle must match the XD name, e.g. uav1')
    if args.action == 'takeoff' and (not math.isfinite(args.altitude) or args.altitude <= 0):
        parser.error('altitude must be finite and positive')
    import rospy
    from std_srvs.srv import Trigger
    from xd_uav_controller.srv import Takeoff
    rospy.init_node('ground_xd_request', anonymous=True)
    namespace = '/' + args.vehicle
    if args.action == 'takeoff':
        endpoint, srv_type, kwargs = namespace + '/control_manager/takeoff', Takeoff, {'altitude': args.altitude}
    elif args.action == 'land-home':
        endpoint, srv_type, kwargs = namespace + '/control_manager/land_home', Trigger, {}
    else:
        from xd_uav_task_allocate.srv import CancelPlanning
        if args.goal_id is None or not 0 < args.goal_id < 2 ** 32:
            parser.error('cancel-path needs a uint32 --goal-id greater than zero')
        endpoint, srv_type, kwargs = namespace + '/planning/cancel', CancelPlanning, {'goal_id': args.goal_id, 'reason': 'ground_request'}
    rospy.wait_for_service(endpoint, timeout=10)
    response = rospy.ServiceProxy(endpoint, srv_type)(**kwargs)
    print(json.dumps({'vehicle_id': args.vehicle, 'action': args.action, 'endpoint': endpoint,
                      'request_accepted': response.success, 'message': response.message,
                      'timestamp': time.time(), 'flight_completed': False}, ensure_ascii=False))
    if not response.success:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
