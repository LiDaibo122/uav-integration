#!/usr/bin/env python3
"""Isolated ROS transport check; only terminates processes created here."""
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time
import xmlrpc.client


def wait_for(predicate, description, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.05)
    raise AssertionError('Timeout: ' + description)


def main():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    os.environ['ROS_MASTER_URI'] = 'http://127.0.0.1:' + str(port)
    os.environ['ROS_IP'] = '127.0.0.1'
    os.environ.pop('ROS_HOSTNAME', None)
    processes = []
    with tempfile.TemporaryDirectory(prefix='uav-bridge-smoke-') as directory:
        os.environ['ROS_HOME'] = directory
        os.environ['ROS_LOG_DIR'] = directory
        with open(Path(directory) / 'process.log', 'w+') as log:
            try:
                def start(argv):
                    process = subprocess.Popen(argv, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
                    processes.append(process)
                    return process
                start(['roscore', '-p', str(port)])

                def master_ready():
                    try:
                        return xmlrpc.client.ServerProxy(os.environ['ROS_MASTER_URI']).getPid('/bridge_smoke')[0] == 1
                    except OSError:
                        return False
                wait_for(master_ready, 'isolated master')

                import rospy
                from mavros_msgs.msg import State, ExtendedState
                from nav_msgs.msg import Odometry
                from sensor_msgs.msg import BatteryState
                from std_msgs.msg import String
                rospy.init_node('bridge_smoke', anonymous=True, disable_signals=True)
                # A stopped simulation clock must not stop bridge telemetry.
                rospy.set_param('/use_sim_time', True)
                start(['roslaunch', 'uav_ground_bridge', 'bridge.launch'])
                received = {'telemetry': [], 'result': []}
                subscribers = [rospy.Subscriber('/ground_bridge/' + topic, String,
                               lambda msg, key=topic: received[key].append(json.loads(msg.data)))
                               for topic in received]
                command = rospy.Publisher('/ground_bridge/command', String, queue_size=10)
                state = rospy.Publisher('/uav1/mavros/state', State, queue_size=1, latch=True)
                landed = rospy.Publisher('/uav1/mavros/extended_state', ExtendedState, queue_size=1, latch=True)
                battery = rospy.Publisher('/uav1/mavros/battery', BatteryState, queue_size=1, latch=True)
                odom = rospy.Publisher('/uav1/state_estimator/main/frames/world/odom', Odometry, queue_size=1, latch=True)
                wait_for(lambda: all(p.get_num_connections() for p in (command, state, landed, battery, odom)), 'subscribers')
                wait_for(lambda: received['telemetry'], 'telemetry with stopped /clock')
                state.publish(State(connected=True, armed=True, mode='AUTO.LOITER'))
                landed.publish(ExtendedState(landed_state=ExtendedState.LANDED_STATE_ON_GROUND))
                battery.publish(BatteryState(percentage=float('nan'), voltage=22.4, present=True))
                position = Odometry()
                position.header.frame_id = 'world'
                position.child_frame_id = 'uav1/base_link'
                position.pose.pose.position.x = 123.0
                odom.publish(position)

                def populated():
                    if not received['telemetry']:
                        return False
                    return all(v['data'] is not None for v in received['telemetry'][-1]['vehicles'][0]['sources'].values())
                wait_for(populated, 'synthetic telemetry')
                snapshot = received['telemetry'][-1]['vehicles']
                assert snapshot[0]['vehicle_id'] == 'uav1'
                sources = snapshot[0]['sources']
                assert sources['state']['data']['mode'] == 'AUTO.LOITER'
                assert sources['extended_state']['data']['flight_phase'] == 'on_ground'
                assert sources['battery']['data']['percentage'] is None
                assert sources['world_odom']['data']['position_m']['x'] == 123.0
                assert snapshot[1]['sources']['state']['data'] is None

                def send(action):
                    now = time.time()
                    message = dict(schema_version=1, command_id=action, mission_id='smoke', vehicle_id='uav1',
                                   action=action, issued_at=now, expires_at=now + 10, payload={})
                    command.publish(String(data=json.dumps(message)))
                    wait_for(lambda: any(r['command_id'] == action for r in received['result']), action)
                    return next(r for r in received['result'] if r['command_id'] == action)
                assert send('query_state')['phase'] == 'completed'
                rejected = send('takeoff')
                assert rejected['code'] == 'EXECUTION_NOT_IMPLEMENTED' and not rejected['executed']
                wait_for(lambda: received['telemetry'][-1]['vehicles'][0]['sources']['state']['stale'], 'stale telemetry')
                code, _, system_state = xmlrpc.client.ServerProxy(os.environ['ROS_MASTER_URI']).getSystemState('/bridge_smoke')
                assert code == 1
                bridge_publishers = {topic for topic, nodes in system_state[0] if '/ground_bridge/bridge' in nodes}
                assert bridge_publishers <= {'/rosout', '/ground_bridge/telemetry', '/ground_bridge/result'}, bridge_publishers
                assert all(p.poll() is None for p in processes)
                rospy.signal_shutdown('smoke complete')
                print('PASS: namespace mapping, null battery, query, flight rejection, stale telemetry with paused clock, no flight publishers')
            except Exception:
                log.flush()
                log.seek(0)
                print(log.read()[-10000:])
                raise
            finally:
                for process in reversed(processes):
                    try:
                        os.killpg(process.pid, signal.SIGINT)
                    except ProcessLookupError:
                        pass
                    try:
                        process.wait(timeout=8)
                    except subprocess.TimeoutExpired:
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        process.wait(timeout=3)


if __name__ == '__main__':
    main()
