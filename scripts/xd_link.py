#!/usr/bin/env python3
"""Configure either ROS1 host from one profile and verify bidirectional application traffic."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import shlex
import socket
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / 'ros/src/uav_ground_bridge'
ROS_NAME = re.compile(r'/[a-zA-Z][a-zA-Z0-9_]*(?:/[a-zA-Z][a-zA-Z0-9_]*)*')


def load(path, role):
    cfg = yaml.safe_load(path.read_text())
    if not isinstance(cfg, dict):
        raise ValueError('连接配置应为 YAML 映射')
    master = urlsplit(cfg['master_uri'])
    if (master.scheme != 'http' or not master.hostname or not master.port or master.path not in ('', '/')
            or master.username or master.password or master.query or master.fragment):
        raise ValueError('master_uri 应为 http://主机:端口')
    vehicles = cfg['vehicles']
    if not isinstance(vehicles, dict) or not vehicles or not all(
            isinstance(k, str) and k and isinstance(v, str) and ROS_NAME.fullmatch(v) for k, v in vehicles.items()):
        raise ValueError('vehicles 应为机号与绝对命名空间的映射')
    if len(set(vehicles.values())) != len(vehicles):
        raise ValueError('机号和命名空间必须一一对应')
    if not isinstance(cfg['bridge_namespace'], str) or not ROS_NAME.fullmatch(cfg['bridge_namespace']):
        raise ValueError('bridge_namespace 需要绝对 ROS 名称')
    ip = ipaddress.IPv4Address(cfg[role + '_ip'])
    if ip.is_unspecified or ip.is_multicast:
        raise ValueError('请填写对端可回连的本机 IPv4')
    addr = str(ip)
    with socket.socket(socket.AF_INET) as probe:
        probe.bind((addr, 0))
    os.environ.update(ROS_MASTER_URI=cfg['master_uri'], ROS_IP=addr)
    os.environ.pop('ROS_HOSTNAME', None)
    return cfg


def check(cfg, timeout):
    import rospy
    from std_msgs.msg import String

    bridge = cfg['bridge_namespace']
    names = cfg['vehicles']
    pending = {name: uuid4().hex for name in names}
    session = uuid4().hex
    fresh = set()
    receipts = {}
    last_packet = 0.0
    lock = threading.Lock()

    def telemetry(msg):
        nonlocal last_packet
        packet = json.loads(msg.data)
        valid = set()
        for v in packet['vehicles']:
            key = v['vehicle_id']
            if names.get(key) != v['namespace']:
                continue
            sources = v['sources']
            if all(sources.get(s) and not sources[s]['stale'] and sources[s]['data']
                   for s in ('state', 'extended_state', 'battery', 'world_odom')):
                if sources['state']['data']['connected'] and sources['world_odom']['data']['frame_matches_expected']:
                    valid.add(key)
        with lock:
            last_packet = time.monotonic()
            fresh.clear()
            fresh.update(valid)

    def result(msg):
        row = json.loads(msg.data)
        name = row.get('vehicle_id')
        if (name in pending and pending[name] == row.get('command_id') and row.get('mission_id') == session
                and row.get('action') == 'query_state'):
            with lock:
                receipts[name] = row

    rospy.init_node('xd_link_check', anonymous=True, disable_signals=True)
    result_sub = rospy.Subscriber(bridge+'/result', String, result, queue_size=100)
    telemetry_sub = rospy.Subscriber(bridge+'/telemetry', String, telemetry, queue_size=1)
    pub = rospy.Publisher(bridge+'/command', String, queue_size=len(names))
    deadline = time.monotonic() + timeout
    sent = False
    try:
        while time.monotonic() < deadline and not rospy.is_shutdown():
            if not sent and pub.get_num_connections() and result_sub.get_num_connections():
                now = time.time()
                for key, cid in pending.items():
                    query = dict(schema_version=1, mission_id=session, command_id=cid, vehicle_id=key,
                                 action='query_state', issued_at=now, expires_at=now+timeout, payload={})
                    pub.publish(String(data=json.dumps(query)))
                sent = True
            with lock:
                if fresh == set(names) and time.monotonic()-last_packet < 3 and receipts.keys() == names.keys():
                    break
            time.sleep(0.05)
        with lock:
            report = {key: dict(fresh_telemetry=key in fresh and time.monotonic()-last_packet < 3, query=receipts.get(key, {}).get('code'),
                                phase=receipts.get(key, {}).get('phase')) for key in names}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return all(row['fresh_telemetry'] and row['query'] == 'STATE_SNAPSHOT' and row['phase'] == 'completed'
                   for row in report.values())
    finally:
        pub.unregister()
        result_sub.unregister()
        telemetry_sub.unregister()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=('env', 'master', 'bridge', 'check', 'console'))
    parser.add_argument('--profile', type=Path, default=ROOT / 'config/xd_link.yaml')
    parser.add_argument('--role', choices=('ground', 'xd'), help='env 子命令的本机角色')
    parser.add_argument('--timeout', type=int, default=15)
    parser.add_argument('--port', type=int, default=11845, help='只读网页端口')
    args = parser.parse_args()
    if args.timeout <= 0 or not 1 <= args.port <= 65535:
        parser.error('超时必须大于零，端口必须在 1 至 65535 之间')
    role = 'xd' if args.action in ('master', 'bridge') else 'ground'
    if args.action == 'env' and not args.role:
        parser.error('env 需要 --role ground 或 --role xd')
    cfg = load(args.profile, args.role if args.action == 'env' else role)
    if args.action == 'env':
        print('unset ROS_HOSTNAME')
        for key in ('ROS_MASTER_URI', 'ROS_IP'):
            print('export ' + key + '=' + shlex.quote(os.environ[key]))
        return 0
    if args.action == 'master':
        url = urlsplit(cfg['master_uri'])
        if socket.gethostbyname(url.hostname) != cfg['xd_ip']:
            raise ValueError('master 子命令仅用于由 XD 主机提供 Master 的部署')
        os.execlp('roscore', 'roscore', '-p', str(url.port))
    import rosgraph
    if not rosgraph.is_master_online():
        raise ValueError('无法连接 ' + cfg['master_uri'] + '，请核对 ROS Master、地址与网络')
    bridge = cfg['bridge_namespace']
    master = rosgraph.Master('/xd_link_inspect')
    if args.action == 'bridge':
        if any(bridge+'/bridge' in nodes for entries in master.getSystemState() for _, nodes in entries):
            raise ValueError('该命名空间已有桥接节点，请直接使用 check')
        settings = yaml.safe_load((PACKAGE / 'config/bridge.yaml').read_text())
        settings.update(vehicles=cfg['vehicles'], xd_single_commands=False)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'bridge.yaml'
            path.write_text(yaml.safe_dump(settings))
            return subprocess.call(['roslaunch', 'uav_ground_bridge', 'bridge.launch',
                                    'namespace:='+bridge, 'config:='+str(path)])
    try:
        actual = master.getParam(bridge+'/bridge/vehicles')
    except rosgraph.MasterError as exc:
        raise ValueError('未发现桥接参数，请确认 XD 端桥接已启动且命名空间一致') from exc
    if actual != cfg['vehicles']:
        raise ValueError('桥接节点机号映射与配置不同，实际为 ' + str(actual))
    if args.action == 'check':
        return 0 if check(cfg, args.timeout) else 1
    station = Path(os.environ.get('GROUND_STATION_ROOT', ROOT.parent / 'ground_station'))
    starter = Path.home()/'.local/bin/ollama-start'
    if os.access(starter, os.X_OK) and not os.environ.get('GROUND_OLLAMA_URL'):
        subprocess.run([str(starter)], check=True)
    os.execv(sys.executable, [sys.executable, str(station/'server/app.py'), '--xd-monitor', bridge,
                              '--port', str(args.port)])


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (OSError, ValueError, KeyError, ImportError, yaml.YAMLError) as exc:
        sys.exit('XD 联调启动失败，请核对 ROS 环境及配置。' + str(exc))
