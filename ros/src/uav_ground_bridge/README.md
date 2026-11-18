# uav_ground_bridge

独立 ROS1 包，归地面站联调仓库维护。不修改 XD 任何现有 ROS 包，通过公共接口接入。

## 当前范围

默认 `bridge.launch` 汇总遥测并支持状态查询。在 `xd_single.launch` 的 uav1 仿真配置下，命令入口同时支持 takeoff、task_path、cancel 和 land_home。回执由相同 command_id、mission_id 和规划 goal_id 关联。验证步骤见联调仓库的 [单机操作说明](../../../docs/XD_SINGLE_RUNBOOK.md)。

## 构建和运行

在本机单独构建本包，不编译或改写 XD 工作空间：

```bash
cd /home/ldb/uav-integration
bash scripts/build_bridge.sh
```

以下需要两个终端。已有需要连接的 ROS master 时，跳过启动 roscore，两个终端使用一致的 ROS_MASTER_URI。不要让不同仿真混用 master。

```bash
# 终端一：仅在没有 ROS master 时运行
source /opt/ros/noetic/setup.bash
roscore
```

```bash
# 终端二
source /home/ldb/uav-integration/runs/bridge_ws/devel/setup.bash
roslaunch uav_ground_bridge bridge.launch
```

启动参数由 `config/bridge.yaml` 提供，可用 `config:=/绝对路径/bridge.yaml` 指定副本。`vehicles` 映射业务 ID 与 ROS namespace；`topics` 是相对 namespace 的话题后缀。通过 launch 的 `namespace` 参数调整输出 namespace。

停止本包：在其 roslaunch 终端按 Ctrl+C。该 launch 只启动桥接节点，不启动飞机、Gazebo 或 XD 功能节点。

## ROS 接口

| 方向 | 默认话题 | 类型 |
|---|---|---|
| 输入 | `/ground_bridge/command` | `std_msgs/String`，JSON 请求 |
| 输出 | `/ground_bridge/result` | `std_msgs/String`，JSON 回执，不 latch |
| 输出 | `/ground_bridge/telemetry` | `std_msgs/String`，2 Hz 状态汇总 |
| 输入，每架飞机 | `/<uav>/mavros/state` | `mavros_msgs/State` |
| 输入，每架飞机 | `/<uav>/mavros/extended_state` | `mavros_msgs/ExtendedState` |
| 输入，每架飞机 | `/<uav>/mavros/battery` | `sensor_msgs/BatteryState` |
| 输入，每架飞机 | `/<uav>/state_estimator/main/frames/world/odom` | `nav_msgs/Odometry` |

JSON 是首轮传输约定，避免要求现有底座增加业务 msg 依赖。未来网络适配器仍可复用这个格式；它不是底座已有消息的替代定义。

查询示例（第三个终端，先 source 本包环境）：

```bash
python3 - <<'PY'
import json, time, rospy
from std_msgs.msg import String
rospy.init_node('bridge_query_example', anonymous=True)
rospy.Subscriber('/ground_bridge/result', String, lambda m: print(m.data, flush=True))
pub = rospy.Publisher('/ground_bridge/command', String, queue_size=1)
deadline = time.monotonic() + 5
while pub.get_num_connections() == 0 and time.monotonic() < deadline:
    time.sleep(0.1)
if not pub.get_num_connections():
    raise SystemExit('Bridge is not connected')
# Allow the result subscription handshake to complete as well.
time.sleep(0.5)
now = time.time()
pub.publish(String(data=json.dumps(dict(schema_version=1, command_id='query-' + str(time.time_ns()),
    mission_id='inspection-demo', vehicle_id='uav1', action='query_state',
    issued_at=now, expires_at=now + 10, payload={}))))
time.sleep(2)
PY
```

`phase=completed` 仅表示查询完成，`executed=false` 表示没有下发飞行动作。默认只读配置下其他 action 返回 rejected。回执带 command_id、mission_id、vehicle_id；当前 goal_id 为 null，因为没有向规划器派发目标。

命令时间为 Unix UTC 秒，不用仿真时钟。遥测分别保留 ROS 原始时间戳和本机接收时间。`stale` 仅衡量距最近一次接收的单调时钟时长，不能证明数据源本身健康；需结合来源时间戳及以后接入的 ControlState 判断。暂停 Gazebo 时本包仍持续更新接收超时。未知电量为 null，percentage 单位为 0–1。world frame 不匹配只报告，不擅自做坐标转换；Odometry 速度保留 child_frame_id 语义，不宣称已经转成 world 速度。

## 验证

```bash
cd /home/ldb/uav-integration
PYTHONPATH=ros/src/uav_ground_bridge/src python3 -m unittest discover -s ros/src/uav_ground_bridge/tests -v
source runs/bridge_ws/devel/setup.bash
python3 scripts/smoke_bridge.py
```

冒烟检查自行启动独立端口的 ROS master 和本包，发送合成遥测，验证映射、查询及飞行动作拒绝；结束后只清理自己启动的进程。不启动 PX4/Gazebo，也不连接已有 master。

