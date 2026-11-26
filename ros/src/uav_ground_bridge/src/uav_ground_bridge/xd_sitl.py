"""Single-aircraft XD public interfaces used by the local SITL launch."""
import json
import math
import sqlite3
import threading
import time
from pathlib import Path

import rospy
from geometry_msgs.msg import PoseStamped
from nav_msgs.msg import Path as FlightPath
from std_srvs.srv import Trigger
from xd_uav_controller.msg import ControlCommand
from xd_uav_controller.srv import Takeoff
from xd_uav_task_allocate.msg import PlannerStatus
from xd_uav_task_allocate.srv import CancelPlanning

from .core import ProtocolError, finite


class SingleAircraft:
    def __init__(self, cache, publish, journal, vehicle, interfaces):
        self.vehicle = vehicle
        self.endpoints = {key: cache.vehicles[vehicle] + "/" + spec["name"] for key, spec in interfaces.items()}
        self.cache = cache
        self.publish = publish
        self.lock = threading.RLock()
        self.pending = None
        self.deadline = 0
        self.goal = None
        self.takeoff_generation = None
        self.takeoff_stamp = None
        self.takeoff_in_loiter = False
        Path(journal).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(journal, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS commands (id TEXT UNIQUE, request TEXT, receipt TEXT, run_id TEXT)')
        self.run_id = rospy.get_param('/run_id')
        # Restore route ownership after a bridge restart within this simulation.
        for run_id, receipt in self.db.execute('SELECT run_id, receipt FROM commands ORDER BY rowid'):
            row = json.loads(receipt)
            if row.get("vehicle_id") != vehicle:
                continue
            if run_id == self.run_id and row['action'] == 'task_path' and row.get('goal_id'):
                self.goal = row['goal_id']
            if run_id == self.run_id and row['action'] == 'cancel' and row['phase'] == 'completed':
                self.goal = None
            if row['phase'] in ('sent','accepted','running'):
                row.update(phase='unknown', code='BRIDGE_RESTARTED', message='查询底座状态，原指令不会重发')
                self.save(row)
        self.path = rospy.Publisher(self.endpoints['task_path'], FlightPath, queue_size=1)
        self.sub = rospy.Subscriber(self.endpoints['planner_status'], PlannerStatus, self.status, queue_size=50)

        self.controller_sub = rospy.Subscriber(self.endpoints['controller_command'], ControlCommand,
                                               self.observe_takeoff, queue_size=1)

    def observe_takeoff(self, msg):
        with self.lock:
            if not self.pending or self.pending['action'] != 'takeoff':
                return
            if not msg.valid or not msg.action_generation or msg.header.stamp < self.takeoff_stamp:
                return
            if msg.takeoff_active and msg.action_status == ControlCommand.ACTION_ACTIVE:
                if self.takeoff_generation is None:
                    self.takeoff_generation = msg.action_generation
            elif (msg.action_generation == self.takeoff_generation and not msg.takeoff_active
                  and msg.action_status == ControlCommand.ACTION_SUCCEEDED
                  and msg.reference_source == 'fixedwing_loiter'):
                self.takeoff_in_loiter = True

    def save(self, row):
        with self.db:
            self.db.execute('UPDATE commands SET receipt=? WHERE id=?', (json.dumps(row), row['command_id']))

    def event(self, row, phase, code, message):
        row.update(phase=phase, code=code, message=message, updated_at=time.time(),
                   executed=phase in ('running','completed'))
        self.save(row)
        self.publish(row)

    def dispatch(self, cmd, row):
        with self.lock:
            content = json.dumps({k:v for k,v in cmd.items() if k not in ('issued_at','expires_at')},sort_keys=True)
            previous = self.db.execute('SELECT request,receipt FROM commands WHERE id=?',(cmd['command_id'],)).fetchone()
            if previous:
                if content != previous[0]:
                    raise ProtocolError('ID_CONFLICT','该指令编号已用于其他请求')
                self.publish(json.loads(previous[1]))
                return
            action, payload = cmd['action'], cmd['payload']
            if self.pending and not (action == 'cancel' and self.pending['action']=='task_path'):
                raise ProtocolError('BUSY','当前指令尚未完成')
            if self.goal and action in ('task_path','land_home','takeoff'):
                raise ProtocolError('RELEASE_REQUIRED','请先释放航线 goal_id=%d' % self.goal)
            state = self.cache.snapshot(self.vehicle)['sources']
            def sample(name):
                if state[name]['stale'] or not state[name]['data']:
                    raise ProtocolError('STALE_STATE','缺少新鲜反馈 '+name)
                return state[name]['data']
            if not sample('state')['connected']:
                raise ProtocolError('DISCONNECTED','飞控未连接')
            altitude = payload.get('altitude_m')
            points = payload.get('points_m')
            if action == 'takeoff':
                if not finite(altitude) or altitude <= 0:
                    raise ProtocolError('BAD_ALTITUDE','起飞高度必须为正数，单位米')
                if sample('extended_state')['flight_phase'] != 'on_ground' or sample('state')['armed']:
                    raise ProtocolError('NOT_ON_GROUND','需要已落地且上锁状态')
                odom = sample('world_odom')
                if not odom['frame_matches_expected'] or not finite(odom['position_m']['z']):
                    raise ProtocolError('NO_POSITION','缺少 world 高度')
                self.takeoff_generation = None
                self.takeoff_in_loiter = False
                self.takeoff_stamp = rospy.Time.now()
            elif action == 'task_path':
                if (cmd.get('frame_id') != 'world' or not isinstance(points,list) or not 2<=len(points)<=10000
                    or not all(isinstance(p,list) and len(p)==3 and all(finite(x) for x in p) for p in points)):
                    raise ProtocolError('INVALID_PATH','需要 world 坐标系下至少两个有限 XYZ 米坐标')
                if any(math.dist(a,b)<0.05 for a,b in zip(points,points[1:])):
                    raise ProtocolError('INVALID_PATH','相邻航点间距小于 0.05 米')
                if not (sample('state')['armed'] and sample('state')['mode']=='OFFBOARD'
                        and sample('extended_state')['flight_phase']=='in_air'
                        and sample('world_odom')['frame_matches_expected'] and self.path.get_num_connections()):
                    raise ProtocolError('NOT_READY','需要空中 OFFBOARD、world 定位和规划器连接')
            elif action == 'cancel':
                if type(payload.get('goal_id')) is not int or payload['goal_id'] != self.goal:
                    raise ProtocolError('GOAL_MISMATCH','需要当前航线的 goal_id')
            elif action == 'land_home':
                if not sample('state')['armed'] or sample('extended_state')['flight_phase']!='in_air':
                    raise ProtocolError('NOT_AIRBORNE','返航需要已解锁且在空中')
            else:
                raise ProtocolError('UNKNOWN_ACTION','不支持此动作')
            # Commit the reservation before any ROS side effect.
            row.update(phase='sent', code='DISPATCHING', message='提交给 XD', goal_id=None, run_id=self.run_id)
            with self.db:
                seq = self.db.execute('INSERT INTO commands VALUES (?,?,?,?)',
                    (cmd['command_id'],content,json.dumps(row),self.run_id)).lastrowid
                if action == 'task_path':
                    row['goal_id'] = seq
                elif action == 'cancel':
                    row['goal_id'] = self.goal
                self.db.execute('UPDATE commands SET receipt=? WHERE id=?',(json.dumps(row),cmd['command_id']))
            try:
                if action == 'task_path':
                    route = FlightPath()
                    route.header.frame_id, route.header.stamp = 'world', rospy.Time.now()
                    for x,y,z in points:
                        pose = PoseStamped()
                        pose.header.seq, pose.header.frame_id, pose.header.stamp = seq,'world',route.header.stamp
                        pose.pose.position.x, pose.pose.position.y, pose.pose.position.z = x,y,z
                        pose.pose.orientation.w = 1
                        route.poses.append(pose)
                    self.goal = seq
                    self.path.publish(route)
                    self.event(row,'sent','PATH_SENT','已发送，等待 XD 规划器确认')
                else:
                    if action=='cancel':
                        response = rospy.ServiceProxy(self.endpoints['cancel'],CancelPlanning)(self.goal,'ground_request')
                    elif action=='takeoff':
                        response = rospy.ServiceProxy(self.endpoints['takeoff'],Takeoff)(altitude)
                    else:
                        response = rospy.ServiceProxy(self.endpoints['land_home'],Trigger)()
                    if not response.success:
                        self.event(row,'rejected','XD_REJECTED',response.message)
                        return
                    if action=='cancel':
                        if self.pending:
                            self.event(self.pending,'cancelled','PATH_RELEASED',response.message)
                            self.pending=None
                        self.goal=None
                        self.event(row,'completed','PATH_RELEASED',response.message)
                        return
                    self.event(row,'accepted','XD_ACCEPTED',response.message)
                self.pending = row
                self.deadline = time.monotonic()+ (300 if action!='takeoff' else 120)
            except rospy.ROSException as exc:
                self.event(row,'unknown','ROS_ERROR',str(exc))
            except rospy.ServiceException as exc:
                self.event(row,'unknown','SERVICE_ERROR',str(exc))

    def status(self, msg):
        with self.lock:
            row=self.pending
            if not row or row['action']!='task_path' or msg.goal_id!=row['goal_id']:
                return
            phases={1:'accepted',2:'running',3:'completed',4:'failed',5:'failed'}
            phase=phases.get(msg.state)
            if phase and phase!=row['phase']:
                self.event(row,phase,'XD_PLANNER_'+str(msg.state),msg.detail)
                if phase in ('completed','failed'):
                    self.pending=None

    def observe(self):
        with self.lock:
            row=self.pending
            if not row:
                return
            if time.monotonic()>self.deadline:
                self.event(row,'unknown','FEEDBACK_TIMEOUT','等待底座反馈超时')
                self.pending=None
                return
            if row['action']=='task_path':
                return
            src=self.cache.snapshot(self.vehicle)['sources']
            if any(src[k]['stale'] for k in ('state','extended_state','world_odom')):
                return
            state, phase, odom=(src[k]['data'] for k in ('state','extended_state','world_odom'))
            if not state['connected'] or not odom['frame_matches_expected']:
                return
            z=odom['position_m']['z']
            airborne=phase['flight_phase']=='in_air' and state['armed']
            takeoff=row['action']=='takeoff'
            complete=(airborne and finite(z) and self.takeoff_in_loiter) if takeoff else (
                phase['flight_phase']=='on_ground' and not state['armed'])
            if complete:
                self.event(row,'completed','TELEMETRY_CONFIRMED','XD 完成起飞并进入盘旋，遥测确认已离地' if takeoff else '已落地并上锁')
                self.pending=None
            elif row['phase']=='accepted' and ((takeoff and airborne) or (not takeoff and phase['flight_phase'] in ('landing','on_ground'))):
                self.event(row,'running','TELEMETRY_PROGRESS','飞行状态已变化')
