# XD 单架固定翼本机联调

飞机名称统一为 `uav1`，不使用 FW-01。地面端只提交请求和航路目标；XD 规划器、控制管理器和控制器负责实际飞行。没有修改任何 XD 现有 ROS 包源码。

## 目录与构建

新环境将 `uav-integration`、`xd-uav-system` 和 `ground_station` 放在同一个父目录。底座从 `versions.lock.json` 的 `xd.upstream` 获取并检出记录的提交，地面站也检出锁定版本。GitHub 仓库 `uav-ground-station` 在本地使用目录名 `ground_station`。

- 自有 ROS 包：`ros/src/uav_ground_bridge`。
- 独立构建空间为 `runs/xd_single_ws`。构建脚本从相邻的 XD 仓库引用底座包，从本仓库引用桥接包，只编译单机运行所需的节点和消息。底座位于其他目录时，通过 `XD_ROOT` 指定。
- 缺少的 `vision_msgs`、`tf2_sensor_msgs` 通过 apt 下载二进制包，解压在 `runs/ros_deps`；无需 sudo，不修改 `/opt/ros`。
- GeographicLib 已安装，但底座 CMake 中把 `CMAKE_MODULE_PATH` 写成了 `CMKAE_MODULE_PATH`。构建脚本传入正确路径绕过，底座源码未改。
- 固定翼规划包通过消息依赖间接引用检测/跟踪包，因此这些包进入配置及消息生成；本次不启动其检测、跟踪和自动任务分配节点。

首次构建：

```bash
cd /home/ldb/uav-integration
bash scripts/prepare_ros_deps.sh
bash scripts/build_xd_single.sh
```

## 启动与停止

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_single.py start
```

默认打开 Gazebo GUI，并直接在运行命令的终端进入 tmux。窗口包含日志、状态、位置、电量、控制状态、任务进度和桥接反馈。再次执行 `start` 会进入现有会话。`start --headless` 关闭 Gazebo GUI。仿真启动后停在地面等待请求。

```bash
# 重新连接监视窗口
tmux -L uav-xd-single attach -t xd-single

# 查看运行状态
python3 /home/ldb/uav-integration/scripts/xd_single.py status

# 结束本次仿真及监视窗口；不表示执行返航或降落
python3 /home/ldb/uav-integration/scripts/xd_single.py stop
```

直接按 `Shift+←` 或 `Shift+→` 可切换到上一个或下一个状态窗口。按 `Ctrl+b` 再按 `d` 可返回原终端，仿真继续运行。此会话使用 ROS master `127.0.0.1:11321`、Gazebo master `127.0.0.1:11361`，PX4 instance 0 / MAVLink system ID 1，MAVROS 14540 对 PX4 14580，模拟器 TCP 4560。端口冲突时，启动脚本会提示具体端口。

## Windows QGC

打开 Windows 的 QGroundControl，启用 UDP 自动连接，接收端口为 `14550`。在 WSL NAT 下，`start` 自动从默认路由获取 Windows 地址，并让 MAVROS 从本地 UDP `14555` 转发到 Windows UDP `14550`。QGC 中系统号 `1` 对应 ROS 的 `uav1`。

使用 `python3 scripts/xd_single.py status` 可查看 `qgc_target`。如需指定地址，停止本次仿真后以 `start --qgc-host <Windows IPv4>` 启动。需要关闭该转发时使用 `start --qgc-host off`。

2026-11-18 本机验证，Windows QGC 的遥测临时日志收到系统号 `1` 的 PX4 固定翼心跳、全局位置、系统状态和姿态数据。

## 从 Qwen 网页验证单机巡检

在 Windows 打开 QGroundControl。在 WSL 终端运行：

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_single.py start --web
```

打开 <http://127.0.0.1:11844/chat.html>。等页面显示本机 Qwen 已连接、`uav1` 在线。仿真默认启动 Gazebo 窗口；如只看网页，可以用 `start --web --headless`。再次启动会复用当前仿真。关闭网页后，已提交任务仍由 tmux 的 web 后端跟进。飞行期间保留该后端和仿真进程。

在同一网页对话按顺序发送下列四句话，每一步等到对应反馈再继续。坐标为本次仿真 world 的东、北、高，单位米。

| 发送给 Qwen | 验证依据 |
| --- | --- |
| 看看 uav1 现在能不能起飞，只查询状态。 | 展开实际工具调用，可见 `xd_state`。检查时间、地面状态、定位和起飞条件。 |
| 先规划，不执行。以仿真 world 为基准，巡检点一东300米、北0米、高40米；巡检点二东500米、北0米、高40米；巡检点三东700米、北0米、高40米。 | 网页列出三行坐标，飞机保持在地面。 |
| 让 uav1 起飞到40米。 | Gazebo 中飞机离地。等待右侧起飞完成回执，确认空中、OFFBOARD。 |
| 就按刚才保存的三个巡检点执行，完成后自动返航降落。 | 在右侧依次核对航线到达、释放同一 goal_id、接受返航、落地并上锁。 |

tmux 的 `task` 窗口显示规划状态，`result` 显示各动作回执，`state` 显示 MAVROS 连接、模式和 armed。用 Shift+← / Shift+→ 切换。网页最新任务也可从另一终端查询：

```bash
curl -fsS http://127.0.0.1:11844/api/xd/status | python3 -m json.tool
```

最终应同时看到任务 `phase=completed`、飞机 `flight_phase=on_ground`、`armed=false`。航线完成依据是 XD 规划器为本次目标返回 REACHED，飞行回执保存在地面站的 `runs/xd_single/jobs/`。若反馈为失败或结果待核实，请先查看 `result` 窗口。结束时按 Ctrl+b 再按 d 回到 shell，运行 `python3 /home/ldb/uav-integration/scripts/xd_single.py stop`。

飞机已经在空中时，可以在同一条消息给出航点并要求巡检完成后自动返航。网页显示“巡检航线已排队”后，看右侧 XD 接收与执行回执。只有草案时，网页显示“巡检草案 · 尚未下发”。高于航线起始高度时，固定翼由 XD 在接入航线过程中调整高度。REACHED 表示航线完成，逐点高度需另看遥测。当前命令接口的高度参数用于起飞和航点。

### 本机网页复测记录

2026-11-18，通过浏览器和本机 `qwen3.5:4b` 依次提交上表四条指令。只查状态和只规划期间没有创建飞行任务。带 Gazebo 窗口复测时，起飞完成后的网页采样高度为 39.7 米，规划器约 41 秒后对本次航线返回 100%，释放同一目标后约 136 秒收到已落地并上锁的回执。Windows QGC 的临时遥测日志收到系统号 1 的心跳、位置、姿态。完整网页回执见相邻地面站仓库 `runs/xd_web_verification.json`。

本次落地时，XD 日志记录了底座先确认触地和零推力，随后因 PX4 尚未识别落地而请求强制上锁。最终 MAVROS 返回地面且已上锁；落地精度以及这段底座逻辑在实机上的表现仍需单独验证。

### 通过 Qwen 执行 S 形区域巡检

用 `start --web` 启动，等 `uav1` 上线。发送“请发起起飞请求，让 uav1 从地面起飞到相对高度 60 米”，等网页显示起飞完成。规划时提供仿真 world 的矩形范围、高度和扫线间距，单位为米。例如：

> 仅规划，不执行。用固定翼对矩形做 S 形往返巡检，仿真 world 东 300 至 920 米、北 -305 至 305 米，高 60 米，扫线间隔 210 米，巡检完成后返航降落。

网页显示区域范围、航点数和路线长度。在同一个对话输入“执行刚才规划的 S 形区域巡检，巡检完成后返航降落”。飞机已经在空中时，也可以在同一句话里给出区域参数并要求执行。网页右侧的任务区依次显示 XD 接收、航线完成及返航落地回执，可在 Gazebo 或 Windows QGC 观察飞行轨迹。

地面站复用 XD 的 `fixedwing_lawnmower_path` 生成航线，在执行时使用当前位置和航向通过 `fixedwing_entry_path` 衔接第一条扫线。单机仿真使用 100 米的规划转弯半径，并通过现有 `task_path` 桥接下发。固定翼入场和转弯会延伸到矩形外，草案长度和航点数统计扫线及掉头段。区域覆盖精度需结合实际轨迹和传感器幅宽核对。

## 从地面站发送单机巡检任务

启动仿真后，在另一个终端执行下面的命令。用同一个 mission-id 串起本轮操作。坐标单位是米，参考系为仿真的 world。

```bash
cd /home/ldb/ground_station
source /home/ldb/uav-integration/scripts/xd_single_env.sh
xd() { python3 -m packages.adapters.xd_command "$@" --mission-id inspection; }
xd query_state
xd takeoff --altitude 40
xd task_path --point 300 0 40 --point 500 0 40 --point 700 0 40
```

每个命令都等到最终回执再退出。巡检完成后，按刚才回执中的整数 goal_id 释放航线，再请求返航。

```bash
read -rp '输入回执中的 goal_id：' goal
xd cancel --goal-id "$goal" && xd land_home
```

`7 result` 窗口显示地面指令回执，`5 task` 显示 XD 航线进度。若客户端超时，带上原来的 `--command-id` 和相同参数可读取保存的结果。飞行指令及最新回执存放在本机 `ROS_HOME/ground_commands.sqlite`。起飞完成要求控制器的同一 action_generation 从起飞转为成功盘旋，同时遥测显示已解锁且在空中。航线完成取自对应 goal_id 的 REACHED，落地完成要求已在地面且上锁。此入口用于命令行联调。网页操作见上面的 Qwen 单机巡检步骤。

结束仿真时，在 tmux 中按 Ctrl+b 再按 d，然后从任意目录运行：

```bash
python3 /home/ldb/uav-integration/scripts/xd_single.py stop
```

脚本等待本次仿真进程退出并检查 tmux 会话。成功时打印“XD 单机仿真已结束”和已退出的进程数量；仍有残留时返回非零退出码和 PID。

## 直接调用 XD 的底座诊断脚本

以下命令在新终端执行；每个新终端都先加载环境。

```bash
cd /home/ldb/uav-integration
source scripts/xd_single_env.sh

# 仅请求 XD 起飞，XD 负责 OFFBOARD、解锁和后续控制
python3 scripts/send_xd_request.py takeoff --vehicle uav1 --altitude 40
```

先确认实际离地、定位有效且高度稳定在约 40 米。然后可以发送测试航线：

```bash
python3 scripts/verify_xd_path.py
```

该测试根据当前 world 位置与机头航向生成一条长 400 米的三点航线，只发布到 `/uav1/planning/task_path`。它不是 Qwen 生成的巡检任务。底座检查并执行航路；脚本匹配 goal_id 等待 REACHED，结果写入 `runs/xd_single/path_result.json`。默认底座到达半径约 20 米，因此 REACHED 不要求精确飞到终点。

返航前，使用航线输出的 **本次实际 goal_id** 释放规划任务：

```bash
python3 scripts/send_xd_request.py cancel-path --goal-id 本次实际编号
# 必须确认上一步 request_accepted=true，再执行下面两步
python3 scripts/send_xd_request.py land-home --vehicle uav1
python3 scripts/observe_xd_landing.py
```

没有下发过航线时无需取消航线，直接发 land-home。服务接受只表示请求已被接收。落地观察脚本要求新鲜的地面状态、未解锁和低地速连续出现三次，结果写入 `runs/xd_single/landing_result.json`。

## 坐标与控制边界

- 新增 `sitl_datum.py` 只做仿真原点消息适配：将首条有效 `GeoPointStamped` GPS 原点转换为独立 `/world/datum` 的 `NavSatFix` 并固定下来。两个不同类型不能直接配置为同一个话题。
- world TF、位置估计与控制仍由 XD 原节点完成，不使用地面站旧仿真的都江堰硬编码原点。
- Home 沿用底座 `fixed_local` 配置。此次平地仿真不验证真实山区、跑道精度或障碍物规避。
- 地面端不发布 MAVROS 姿态/速度 setpoint，不维持 OFFBOARD，不直接调用 PX4 解锁接口。
- `/uav1/mavros/setpoint_raw/attitude` 和 `/local` 的发布者应为 `/uav1/control_manager`；控制参考航路由 XD `fixedwing_path_backend` 发布。

底座版本仍为 `5289177`。本轮只验证单架固定翼和基础公共接口，不代表多机调度、失联自治或实机验证完成。

## 2026-11-17 本机实测

- 起飞服务由地面脚本请求，XD 完成 OFFBOARD/解锁；实际离地，在约 40 米高度盘旋，空速约 17 米/秒。
- 三点直线任务长 400 米，goal_id=`1794925252`，收到规划器 REACHED，实际起终点位移 380.14 米，符合底座约 20 米的到达半径。
- 规划取消回执成功，随后请求 land_home；观察到进近、下滑、落地、上锁，底座返回 STANDBY。
- 最终位置约 `(113.95, 0.52, -0.36)` 米（odom），地速 0.04 米/秒，MAVROS `armed=false`、`landed_state=1`。最终停机点距配置 Home 约 114 米，因此只确认返航降落流程有效，不声称精准着陆；单次平地试验也不能证明可靠性。
- 发布者审计：MAVROS raw setpoint 仅由 XD `control_manager` 发布；控制参考 path 由 XD `fixedwing_path_backend` 发布，地面端没有接管高频控制。
- 已知观察：日志有重复 TF 时间戳警告；触地时定位短暂无效，随后恢复。本轮未改底座代码，应在后续底座验证中复核。
- 本包 5 项单元测试及隔离 ROS 冒烟检查通过。实际飞行证据见 `runs/xd_single/{flight_observation.jsonl,path_result.json,landing_result.json,control_authority.json}`。
