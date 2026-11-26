#!/usr/bin/env python3
"""Own the isolated XD fixed-wing fleet simulation; never kill unrelated ROS processes."""
import argparse
import fcntl
import json
import os
from pathlib import Path
import shlex
import signal
import socket
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET

import yaml

import psutil

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / 'runs/xd_single'
RECORD = RUN / 'process.json'
SOCKET = 'uav-xd-single'
ATTACH = ['tmux', '-L', SOCKET, 'attach', '-t', 'xd-single']


def show_console():
    for key, command in (('S-Left', 'previous-window'), ('S-Right', 'next-window')):
        subprocess.run(['tmux', '-L', SOCKET, 'bind-key', '-n', key, command], check=True)
    print('tmux: Shift+← 上一个窗口，Shift+→ 下一个窗口，Ctrl+b d 返回原终端。', flush=True)
    print('重新进入：' + shlex.join(ATTACH), flush=True)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return
    env = os.environ.copy()
    tmux = env.pop('TMUX', '')
    if tmux.split(',', 1)[0].endswith('/' + SOCKET):
        return
    subprocess.run(ATTACH, env=env, check=True)


def qgc_host(value):
    if value == 'off':
        return None
    if value != 'auto':
        return socket.gethostbyname(value)
    if not os.environ.get('WSL_DISTRO_NAME'):
        return None
    mode = subprocess.check_output(['wslinfo', '--networking-mode'], text=True, timeout=3).strip().lower()
    if mode == 'mirrored':
        return '127.0.0.1'
    if mode != 'nat':
        raise ValueError('WSL 网络模式为 %s，请指定 --qgc-host' % mode)
    routes = json.loads(subprocess.check_output(['ip', '-j', '-4', 'route', 'show', 'default'],
                                                text=True, timeout=3))
    for route in routes:
        if route.get('gateway'):
            return socket.gethostbyname(route['gateway'])
    raise ValueError('找不到 WSL 默认网关，请指定 --qgc-host')


def identity(pid):
    try:
        fields = Path('/proc', str(pid), 'stat').read_text().rsplit(')', 1)[1].split()
        return None if fields[0] == 'Z' else fields[19]
    except (FileNotFoundError, ProcessLookupError):
        return None


def stop_session(record):
    owned = set()
    roots = []
    if record:
        for row in [record, *record.get('extra_processes', [])]:
            if row.get('start_ticks') and identity(row['pid']) == row['start_ticks']:
                try:
                    root = psutil.Process(row['pid'])
                    owned.update(root.children(recursive=True))
                    owned.add(root)
                    roots.append(root)
                except psutil.NoSuchProcess:
                    pass

    def remaining():
        if record and record.get('session_id'):
            for proc in psutil.process_iter(['uids']):
                if proc.info['uids'] and proc.info['uids'].real == os.getuid():
                    try:
                        if proc.environ().get('XD_SINGLE_SESSION') == record['session_id']:
                            owned.add(proc)
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
        live = []
        for proc in owned:
            try:
                if proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE:
                    live.append(proc)
            except psutil.NoSuchProcess:
                pass
        return live

    def signal_all(processes, sig):
        for proc in processes:
            try:
                proc.send_signal(sig)
            except psutil.NoSuchProcess:
                pass

    def wait_exit(seconds):
        deadline = time.monotonic() + seconds
        while remaining() and time.monotonic() < deadline:
            time.sleep(0.2)

    tmux = ['tmux', '-L', SOCKET]
    def has_monitor():
        return subprocess.run(tmux + ['has-session', '-t', '=xd-single'],
                              stderr=subprocess.DEVNULL).returncode == 0

    active = remaining()
    monitor = has_monitor()
    if not active and not monitor:
        print('XD 仿真已停止，没有正在运行的本场进程。')
        return
    label = '%d 机' % ((record or {}).get('vehicle_count', 2 if record and record.get('dual') else 1))
    print('正在结束 XD %s仿真…' % label, flush=True)
    if monitor:
        panes = subprocess.check_output(tmux + ['list-panes', '-s', '-t', '=xd-single', '-F', '#{pane_pid}'], text=True)
        for pid in panes.splitlines():
            try:
                pane = psutil.Process(int(pid))
                owned.update(pane.children(recursive=True))
                owned.add(pane)
            except psutil.NoSuchProcess:
                pass
        subprocess.run(tmux + ['kill-session', '-t', '=xd-single'], check=True)
    signal_all(roots, signal.SIGINT)
    if roots:
        wait_exit(20)
    if remaining():
        signal_all(remaining(), signal.SIGTERM)
        wait_exit(4)
    forced = remaining()
    if forced:
        signal_all(forced, signal.SIGKILL)
        wait_exit(3)
    survivors = remaining()
    if survivors or has_monitor():
        raise SystemExit('关闭未完成，残留 PID：%s，tmux 会话存在：%s' %
                         ([proc.pid for proc in survivors], has_monitor()))
    print('XD %s仿真已结束：已核实 %d 个仿真进程退出，tmux 监视会话已关闭。' % (label, len(owned)))
    if forced:
        print('其中 %d 个进程通过 SIGKILL 强制结束。' % len(forced))


def web_console():
    tmux = ['tmux', '-L', SOCKET]
    target = 'xd-single:web'
    panes = subprocess.check_output(tmux+['list-windows','-t','xd-single','-F','#{window_name} #{pane_dead}'], text=True)
    if 'web 0' not in panes.splitlines():
        with socket.socket() as probe:
            probe.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1)
            try:
                probe.bind(('127.0.0.1',11844))
            except OSError as exc:
                raise SystemExit('网页启动失败，端口 11844 已占用') from exc
        cmd = 'exec bash '+shlex.quote(str(ROOT/'scripts/run_xd_web.sh'))
        if 'web 1' in panes.splitlines():
            subprocess.run(tmux+['respawn-pane','-t',target,cmd],check=True)
        else:
            subprocess.run(tmux+['new-window','-d','-t','xd-single','-n','web',cmd],check=True)
            subprocess.run(tmux+['set-window-option','-t',target,'remain-on-exit','on'],check=True)
    print('XD · Qwen 网页 http://127.0.0.1:11844/chat.html',flush=True)


def fleet_launch(count, host):
    """Extend the existing dual scene, keeping one Gazebo world, datum and bridge."""
    config = ROOT / 'ros/src/uav_ground_bridge/config'
    names = ['uav%d' % i for i in range(1, count + 1)]
    bridge = yaml.safe_load((config / 'single.yaml').read_text())
    world = yaml.safe_load((config / 'world_single.yaml').read_text())
    bridge['vehicles'] = {name: '/' + name for name in names}
    world['vehicles'] = names
    template = world['vehicle_configs']['uav1']
    world['vehicle_configs'] = {name: dict(template, origin_topic='/' + name + '/mavros/global_position/gp_origin',
                                           local_origin_frame=name + '/local_origin') for name in names}
    for name, cfg in [('world', world), ('bridge', bridge)]:
        (RUN / (name + '.yaml')).write_text(yaml.safe_dump(cfg))
    launch = ET.Element('launch')
    base = ET.SubElement(launch, 'include', file='$(find uav_ground_bridge)/launch/xd_single.launch')
    def arg(node, name, value):
        ET.SubElement(node, 'arg', name=name, value=str(value))
    for key in ('gui', 'gcs_url', 'gcs2_url', 'dual'):
        launch.insert(0, ET.Element('arg', name=key, default=''))
        arg(base, key, '$(arg ' + key + ')')
    for key in ('world', 'bridge'):
        arg(base, key + '_config', RUN / (key + '.yaml'))
    for i in range(2, count):
        aircraft = ET.SubElement(launch, 'include', file='$(find uav_ground_bridge)/launch/xd_aircraft.launch')
        arg(aircraft, 'vehicle', names[i])
        arg(aircraft, 'instance', i)
        arg(aircraft, 'north', 120 * i)
        arg(aircraft, 'gcs_url', 'udp://0.0.0.0:%d@%s:14550' % (14555+i, host) if host else '')
    path = RUN / 'fleet.launch'
    ET.ElementTree(launch).write(path, encoding='utf-8')
    return str(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['start', 'stop', 'status'])
    size = parser.add_mutually_exclusive_group()
    size.add_argument('--vehicles', type=int, choices=range(1, 5), help='本机 XD 固定翼仿真机数 1–4')
    size.add_argument('--dual', action='store_true', help='启动 uav1 和 uav2')
    parser.add_argument('--web',action='store_true',help='启动 XD Qwen 网页')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--qgc-host', default='auto', help='Windows QGC IPv4 or hostname, auto, or off')
    args = parser.parse_args()
    RUN.mkdir(parents=True, exist_ok=True)
    with (RUN / 'lifecycle.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        attach = manage(args)
        if attach and args.web:
            web_console()
    if attach:
        show_console()


def manage(args):
    record = json.loads(RECORD.read_text()) if RECORD.exists() else None
    alive = record and record['start_ticks'] and identity(record['pid']) == record['start_ticks']
    if args.action == 'status':
        print(json.dumps({'running': bool(alive), 'record': record}, indent=2))
        return
    if args.action == 'stop':
        stop_session(record)
        return
    count = args.vehicles or (2 if args.dual else 1)
    if alive:
        running_count = record.get('vehicle_count', 2 if record.get('dual') else 1)
        if (args.vehicles or args.dual) and count != running_count:
            raise SystemExit('当前运行 %d 架，请先 stop 后再以 %d 架启动' % (running_count, count))
        print('XD 仿真已在运行，进入现有监视界面。', flush=True)
        return True
    try:
        host = qgc_host(args.qgc_host)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        if args.qgc_host != 'auto':
            raise SystemExit('无法解析 QGC 地址：%s' % exc)
        print('未能识别 Windows QGC 地址：%s' % exc, file=sys.stderr)
        host = None
    gcs_ports = [14555+i for i in range(count)] if host else []
    udp_ports = [base+i for base in (14540, 14580, 18570) for i in range(count)] + gcs_ports
    tcp_ports = [11321, 11361] + [4560+i for i in range(count)]
    for kind, ports in ((socket.SOCK_STREAM, tcp_ports), (socket.SOCK_DGRAM, udp_ports)):
        for port in ports:
            with socket.socket(socket.AF_INET, kind) as probe:
                if kind == socket.SOCK_STREAM:
                    # A just-stopped ROS master can leave TIME_WAIT sockets.
                    probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                try:
                    probe.bind(('0.0.0.0' if port in gcs_ports else '127.0.0.1', port))
                    if kind == socket.SOCK_STREAM:
                        probe.listen(1)
                except OSError as exc:
                    raise SystemExit('Port %d is occupied; stop the conflicting simulation first: %s' % (port, exc))
    RUN.mkdir(parents=True, exist_ok=True)
    session_id = uuid.uuid4().hex
    gcs_url = 'udp://0.0.0.0:14555@%s:14550' % host if host else ''
    launch_env = dict(os.environ, XD_SINGLE_SESSION=session_id, XD_FLEET_LAUNCH=fleet_launch(count, host) if count > 2 else '')
    with (RUN / 'launch.log').open('w') as log:
        process = subprocess.Popen(['bash', str(ROOT / 'scripts/run_xd_single.sh'),
                                    'gui:=' + ('false' if args.headless else 'true'), 'gcs_url:=' + gcs_url,
                                    'dual:=' + str(count >= 2).lower(),
                                    'gcs2_url:=' + (gcs_url.replace(':14555@', ':14556@') if count >= 2 else '')],
                                   cwd=RUN, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
                                   env=launch_env)
    RECORD.write_text(json.dumps({'pid': process.pid, 'session_id': session_id, 'start_ticks': identity(process.pid),
                                 'started_at': time.time(), 'gui': not args.headless, 'dual': count == 2, 'vehicle_count': count,
                                 'qgc_target': '%s:14550' % host if host else None}, indent=2))
    env_cmd = 'source ' + shlex.quote(str(ROOT / 'scripts/xd_single_env.sh')) + '; '
    commands = {
        'log': 'tail -n 40 -F ' + shlex.quote(str(RUN / 'launch.log')),
        'state': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /uav1/mavros/state',
        'position': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /uav1/state_estimator/main/frames/world/odom/pose/pose/position',
        'battery': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /uav1/mavros/battery',
        'control': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /uav1/control_manager/state',
        'task': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /uav1/planning/status',
        'feedback': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /ground_bridge/telemetry',
        'result': env_cmd + 'until rostopic list >/dev/null 2>&1; do sleep 1; done; rostopic echo /ground_bridge/result/data',
    }
    for i in range(2, count+1):
        for name in ('state', 'position', 'battery', 'control', 'task'):
            commands[name+str(i)] = commands[name].replace('/uav1/', '/uav%d/' % i)
    for i, (name, command) in enumerate(commands.items()):
        argv = ['tmux', '-L', SOCKET]
        argv += ['new-session', '-d', '-s', 'xd-single'] if i == 0 else ['new-window', '-d', '-t', 'xd-single']
        subprocess.run(argv + ['-n', name, 'bash -lc ' + shlex.quote(command)], check=True)
    subprocess.run(['tmux', '-L', SOCKET, 'set-option', '-t', 'xd-single', 'remain-on-exit', 'on'], check=True)
    if host:
        print('Windows QGC UDP 目标为 %s:14550，MAVLink 系统号为 %s。' % (host, '、'.join(str(i) for i in range(1, count+1))), flush=True)
    return True


if __name__ == '__main__':
    main()
