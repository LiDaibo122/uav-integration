#!/usr/bin/env python3
"""Ground telemetry and optional single-aircraft SITL command adapter."""
import os
import math
import re
import threading
import time

import rospy
from mavros_msgs.msg import ExtendedState, State
from nav_msgs.msg import Odometry
from sensor_msgs.msg import BatteryState
from std_msgs.msg import String

from uav_ground_bridge.core import CommandHandler, TelemetryCache, dumps, number_or_none


class BridgeNode:
    def __init__(self):
        vehicles = rospy.get_param('~vehicles')
        topics = rospy.get_param('~topics')
        if not isinstance(vehicles, dict) or not vehicles:
            raise ValueError('vehicles must be a non-empty ID-to-namespace mapping')
        if any(not isinstance(k, str) or not k or not isinstance(v, str)
               or not re.fullmatch(r'/[A-Za-z][A-Za-z0-9_]*(/[A-Za-z][A-Za-z0-9_]*)*', v)
               for k, v in vehicles.items()):
            raise ValueError('Each vehicle must have an ID and absolute non-root ROS namespace')
        if len(set(vehicles.values())) != len(vehicles):
            raise ValueError('Each vehicle must map to a different namespace')
        for source in TelemetryCache.SOURCES:
            topic = topics.get(source)
            if not isinstance(topic, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_/]*', topic):
                raise ValueError('Topic suffix must be relative: ' + source)
        self.hz = float(rospy.get_param('~publish_hz', 2.0))
        stale = float(rospy.get_param('~stale_after_sec', 3.0))
        skew = float(rospy.get_param('~max_future_skew_sec', 5.0))
        if not all(math.isfinite(v) for v in (self.hz, stale, skew)) or not (0 < self.hz <= 20 and stale > 0 and skew >= 0):
            raise ValueError('Invalid publish rate, stale threshold or clock skew')
        self.frame = rospy.get_param('~expected_world_frame', 'world')
        self.cache = TelemetryCache(vehicles, stale)
        self.handler = CommandHandler(self.cache, skew)
        self.results = rospy.Publisher('~result', String, queue_size=100)
        self.telemetry = rospy.Publisher('~telemetry', String, queue_size=1)
        self.subscribers = []
        for vehicle, namespace in vehicles.items():
            for source, message_type in (('state', State), ('extended_state', ExtendedState),
                                         ('battery', BatteryState), ('world_odom', Odometry)):
                topic = namespace + '/' + topics[source]
                self.subscribers.append(rospy.Subscriber(
                    topic, message_type, self.on_telemetry, (vehicle, source), queue_size=1))
        self.executors = {}
        self.dispatch_lock = threading.Lock()
        if rospy.get_param('~xd_single_commands', False):
            expected = {'uav%d' % i: '/uav%d' % i for i in range(1, len(vehicles) + 1)}
            if not (vehicles == expected and len(vehicles) <= 4 and rospy.get_param('/use_sim_time', False)
                    and os.environ.get('ROS_MASTER_URI') == 'http://127.0.0.1:11321'):
                raise ValueError('XD command adapter requires the local fixed-wing SITL scene')
            for i in range(len(vehicles)):
                expected_url = 'udp://:%d@127.0.0.1:%d' % (14540+i, 14580+i)
                if rospy.get_param('/uav%d/mavros/fcu_url' % (i+1), '') != expected_url:
                    raise ValueError('Expected local SITL MAVROS connection for uav%d' % (i+1))
            from uav_ground_bridge.xd_sitl import SingleAircraft
            journal = os.path.join(os.environ['ROS_HOME'], 'ground_commands.sqlite')
            interfaces = rospy.get_param('~xd_interfaces')
            for vehicle in vehicles:
                self.executors[vehicle] = SingleAircraft(self.cache, self.publish_result, journal, vehicle, interfaces)
        self.subscribers.append(rospy.Subscriber('~command', String, self.on_command, queue_size=50))
        self.stop = threading.Event()
        rospy.on_shutdown(self.stop.set)
        self.thread = threading.Thread(target=self.publish_loop, daemon=True)
        self.thread.start()
        rospy.loginfo('uav_ground_bridge: XD SITL command vehicles: %s', sorted(self.executors))

    def dispatch(self, command, result):
        with self.dispatch_lock:
            self.executors[command['vehicle_id']].dispatch(command, result)

    def on_command(self, message):
        result = self.handler.handle(message.data, self.dispatch if self.executors else None)
        if result is not None:
            self.publish_result(result)

    def publish_result(self, result):
        self.results.publish(String(data=dumps(result)))

    def on_telemetry(self, message, context):
        vehicle, source = context
        if source == 'state':
            data = {'connected': message.connected, 'armed': message.armed, 'mode': message.mode}
        elif source == 'extended_state':
            # MAVROS constants: undefined=0, on_ground=1, in_air=2, takeoff=3, landing=4.
            phase = {0: 'unknown', 1: 'on_ground', 2: 'in_air', 3: 'taking_off', 4: 'landing'}
            data = {'landed_state': message.landed_state,
                    'flight_phase': phase.get(message.landed_state, 'unknown'),
                    'vtol_state': message.vtol_state}
        elif source == 'battery':
            percentage = message.percentage
            data = {'percentage': percentage if math.isfinite(percentage) and 0 <= percentage <= 1 else None,
                    'voltage_v': number_or_none(message.voltage), 'present': message.present}
        else:
            p, v = message.pose.pose.position, message.twist.twist.linear
            q = message.pose.pose.orientation
            heading = math.atan2(2.0 * (q.w * q.z + q.x * q.y),
                                 1.0 - 2.0 * (q.y * q.y + q.z * q.z))
            data = {'frame_id': message.header.frame_id, 'child_frame_id': message.child_frame_id,
                    'frame_matches_expected': message.header.frame_id == self.frame,
                    'heading_rad': number_or_none(heading),
                    'position_m': {k: number_or_none(getattr(p, k)) for k in ('x', 'y', 'z')},
                    'velocity_mps': {k: number_or_none(getattr(v, k)) for k in ('x', 'y', 'z')}}
        self.cache.update(vehicle, source, data, message.header.stamp.to_sec())

    def publish_loop(self):
        # Wall time keeps the bridge observable even while Gazebo /clock is paused.
        while not self.stop.is_set() and not rospy.is_shutdown():
            for executor in self.executors.values():
                executor.observe()
            packet = {'schema_version': 1, 'bridge_mode': 'xd_fleet' if len(self.executors) > 2 else 'xd_dual' if len(self.executors) == 2 else 'xd_single' if self.executors else 'read_only', 'published_at': time.time(),
                      'vehicles': [self.cache.snapshot(v) for v in self.cache.vehicles]}
            self.telemetry.publish(String(data=dumps(packet)))
            self.stop.wait(1.0 / self.hz)


if __name__ == '__main__':
    rospy.init_node('uav_ground_bridge')
    node = BridgeNode()
    rospy.spin()
