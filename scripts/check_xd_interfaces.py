#!/usr/bin/env python3
"""Read-only ROS graph and wire-type check for the running XD simulator."""
import argparse
import json
import sys

import rosgraph
import rospy
import rosservice


def inspect(vehicle):
    root = '/ground_bridge/bridge/'
    vehicles = rospy.get_param(root + 'vehicles')
    if vehicle and vehicle not in vehicles:
        raise ValueError('未配置的机号 ' + vehicle)
    endpoints = rospy.get_param(root + 'xd_interfaces')
    master = rosgraph.Master('/xd_interface_check')
    registrations = dict(zip(('publisher', 'subscriber', 'service'), map(dict, master.getSystemState())))
    topic_types = dict(master.getTopicTypes())
    rows = []
    for key, namespace in vehicles.items():
        if vehicle and key != vehicle:
            continue
        for action, spec in endpoints.items():
            path = namespace + '/' + spec['name']
            role = spec['requires']
            nodes = registrations[role].get(path, [])
            observed = topic_types.get(path)
            if role == 'service':
                observed = rosservice.get_service_type(path) if nodes else None
            rows.append(dict(vehicle=key, interface=action, path=path, role=role, nodes=nodes,
                             expected=spec['type'], observed=observed, ok=bool(nodes) and observed == spec['type']))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--vehicle', help='只检查指定机号，默认检查全部')
    args = parser.parse_args()
    try:
        rows = inspect(args.vehicle)
    except (KeyError, ValueError, OSError, rospy.ROSException, rosgraph.MasterException,
            rosservice.ROSServiceException) as exc:
        print('无法读取 XD 接口，请检查 ROS 环境和仿真状态。' + str(exc), file=sys.stderr)
        return 1
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return 0 if rows and all(row['ok'] for row in rows) else 1


if __name__ == '__main__':
    sys.exit(main())
