import threading
import unittest

import rospy
from xd_uav_controller.msg import ControlCommand
from uav_ground_bridge.xd_sitl import SingleAircraft


class TakeoffReceiptTest(unittest.TestCase):
    def test_requires_matching_active_generation_before_success(self):
        aircraft = SingleAircraft.__new__(SingleAircraft)
        aircraft.lock = threading.RLock()
        aircraft.pending = {'action': 'takeoff'}
        aircraft.takeoff_stamp = rospy.Time.from_sec(10)
        aircraft.takeoff_generation = None
        aircraft.takeoff_in_loiter = False
        msg = ControlCommand(valid=True, action_generation=6, takeoff_active=True,
                             action_status=ControlCommand.ACTION_ACTIVE)
        msg.header.stamp = rospy.Time.from_sec(9)
        aircraft.observe_takeoff(msg)
        self.assertIsNone(aircraft.takeoff_generation)
        msg.header.stamp = rospy.Time.from_sec(11)
        aircraft.observe_takeoff(msg)
        self.assertEqual(aircraft.takeoff_generation, 6)
        msg.takeoff_active = False
        msg.action_status = ControlCommand.ACTION_SUCCEEDED
        msg.reference_source = 'fixedwing_loiter'
        msg.action_generation = 7
        aircraft.observe_takeoff(msg)
        self.assertFalse(aircraft.takeoff_in_loiter)
        msg.action_generation = 6
        aircraft.observe_takeoff(msg)
        self.assertTrue(aircraft.takeoff_in_loiter)
