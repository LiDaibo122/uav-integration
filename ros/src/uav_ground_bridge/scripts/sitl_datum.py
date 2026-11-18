#!/usr/bin/env python3
"""Freeze the single-aircraft SITL world datum from its first valid GPS origin.

This is a simulation startup adapter, not a controller or an aircraft estimator.
"""
import math
import rospy
from geographic_msgs.msg import GeoPointStamped
from sensor_msgs.msg import NavSatFix, NavSatStatus


if __name__ == '__main__':
    rospy.init_node('sitl_datum')
    publisher = rospy.Publisher('/world/datum', NavSatFix, queue_size=1, latch=True)
    frozen = [False]

    def receive(origin):
        if frozen[0]:
            return
        p = origin.position
        if not all(math.isfinite(v) for v in (p.latitude, p.longitude, p.altitude)):
            return
        if abs(p.latitude) > 90 or abs(p.longitude) > 180:
            return
        fix = NavSatFix()
        fix.header = origin.header
        fix.latitude, fix.longitude, fix.altitude = p.latitude, p.longitude, p.altitude
        fix.status.status = NavSatStatus.STATUS_FIX
        publisher.publish(fix)
        frozen[0] = True
        rospy.loginfo('Frozen SITL world datum from uav1 GPS origin: %.8f %.8f %.3f', p.latitude, p.longitude, p.altitude)

    subscriber = rospy.Subscriber('/uav1/mavros/global_position/gp_origin', GeoPointStamped, receive, queue_size=1)
    rospy.spin()
