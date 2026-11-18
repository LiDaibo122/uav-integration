#!/usr/bin/env python3
"""Read-only landing verification; service acceptance alone is not completion."""
import json
from pathlib import Path
import time
import rospy
from mavros_msgs.msg import State, ExtendedState
from xd_uav_controller.msg import ControlState
from std_msgs.msg import String


if __name__ == '__main__':
    rospy.init_node('ground_landing_observer', anonymous=True)
    latest, receipts = {}, {}

    def receive(key, message):
        latest[key], receipts[key] = message, time.monotonic()

    for key, topic, cls in [
        ('state', '/uav1/mavros/state', State),
        ('landed', '/uav1/mavros/extended_state', ExtendedState),
        ('control', '/uav1/control_manager/state', ControlState),
        ('status', '/uav1/control_manager/status', String),
    ]:
        rospy.Subscriber(topic, cls, lambda m, k=key: receive(k, m))
    run = Path(__file__).resolve().parents[1] / 'runs/xd_single'
    result = {'vehicle_id': 'uav1', 'landed_and_disarmed': False}
    stable_count = 0
    with (run / 'landing_observation.jsonl').open('w') as log:
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline and not rospy.is_shutdown():
            time.sleep(3)
            if not all(k in latest for k in ('state', 'landed', 'control', 'status')):
                continue
            state, control, landed = latest['state'], latest['control'], latest['landed']
            fresh = all(time.monotonic() - receipts[k] < 3 for k in ('state', 'landed', 'control'))
            row = dict(time=time.time(), mode=state.mode, armed=state.armed, landed=landed.landed_state,
                       x=round(control.position_odom.x, 2), y=round(control.position_odom.y, 2),
                       z=round(control.position_odom.z, 2), groundspeed=round(control.groundspeed, 2),
                       valid=control.state_valid, fresh=fresh, status=latest['status'].data)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            log.write(json.dumps(row, ensure_ascii=False) + '\n')
            log.flush()
            complete = fresh and state.connected and not state.armed and landed.landed_state == 1 and control.groundspeed < 2
            stable_count = stable_count + 1 if complete else 0
            if stable_count >= 3:
                result.update(landed_and_disarmed=True, final_observation=row)
                break
    (run / 'landing_result.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if not result['landed_and_disarmed']:
        raise SystemExit(1)
