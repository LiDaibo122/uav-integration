# XD 固定翼双机联调

地面站用 vehicle_id 选择一架飞机，桥接按配置找到该机的 ROS 命名空间。每架飞机独立保存草案、执行中的指令、规划目标编号和回执。航线控制由 XD 负责。人工指定飞机的操作见下文；自动分配的只规划验收见[集群分配验收](XD_CLUSTER_PLANNING.md)。

## 本机启动与验证

先打开 Windows QGroundControl，再在 WSL 运行：

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_single.py start --dual --web
```

浏览器打开 <http://127.0.0.1:11844/chat.html>。uav1、uav2 对应 MAVLink 系统号 1、2，共用一个 world 坐标系。第二架的仿真出生点位于第一架以北约 120 米。tmux 的 state、position、task 窗口属于 uav1，同名带 2 后缀的窗口属于 uav2。result 窗口汇总两机回执。

在同一网页对话逐条发送：

1. “查一下当前 XD 接入了哪些 ROS 接口，分别属于哪架飞机。”
2. “只查询两架飞机当前位置、电量和能否起飞。”
3. “请让 uav2 从地面起飞到相对高度 40 米。” 等待 uav2 的起飞完成回执。
4. “让 uav2 立即执行以下 world 巡检航线：东300米北120米高40米、东500米北120米高40米、东700米北120米高40米。任务结束后自动返航降落。”

核对 uav1 保持地面上锁，uav2 的 task_path、cancel、land_home 相继完成。切换到 shell 用 Ctrl+b 再按 d，运行 `python3 /home/ldb/uav-integration/scripts/xd_single.py stop`。单机与双机共用这套启动器和端口，切换场景前先停止当前仿真。

## 给模块负责人的接口

| 与 Qwen 交互的能力 | 数据来源或负责模块 |
| --- | --- |
| 查当前可用功能 `xd_capabilities` | 地面站工具定义、桥接参数和 ROS master 注册信息 |
| 查飞机状态 `xd_state` | MAVROS 状态与电池、XD 状态估计的 world 里程计、控制管理器状态 |
| 保存航点草案 `xd_plan` | 地面站按对话及机号保存，供后续执行 |
| 规划矩形 S 形巡检 `xd_plan_coverage` | 调用 XD 的 `xd_uav_task_allocate.core.coverage` 生成扫线草案 |
| 执行巡检 `xd_execute` | 地面站提交 `task_path`，XD 规划器及控制器执行并返回进度 |
| 起飞、返航降落 `xd_takeoff`、`xd_land` | XD 控制管理器的 `takeoff` 和 `land_home` 服务。工作流在需要时通过 `cancel` 释放旧航线 |

本页飞行验收覆盖本机固定翼 SITL 的指定机号巡检。集群草案的执行、真实识别结果回传和真机验证属于后续阶段。

| 用途 | 入口 |
| --- | --- |
| 已启动场景的飞机、工具 JSON 参数、底座端点和类型 | `GET /api/xd/interfaces` |
| 地面站汇总的遥测和最新任务 | `GET /api/xd/status`，双机返回 `vehicles[]`，每项带 `vehicle` |
| ROS 命令 | `/ground_bridge/command`，std_msgs/String 封装 UTF-8 JSON |
| ROS 回执 | `/ground_bridge/result`，同类型，按 vehicle_id、mission_id、command_id 关联 |
| ROS 遥测 | `/ground_bridge/telemetry`，同类型，vehicles[] 按 vehicle_id 区分，sources 带 age_sec 和 stale |

接收方可以用[回执 JSON Schema](xd-result-v1.schema.json)校验 `/ground_bridge/result`。若收到 `phase=unknown`，先核对当前遥测和任务记录。格式错误的请求可能产生机号或指令编号为空的拒绝回执。

桥接实际加载的相对端点在 [xd_interfaces.yaml](../ros/src/uav_ground_bridge/config/xd_interfaces.yaml)，遥测来源和飞机清单在 [dual.yaml](../ros/src/uav_ground_bridge/config/dual.yaml)。同类型接口改名后修改相对路径并重启；消息类型变化还需调整对应 ROS 发布者、订阅者或服务代理。xd_capabilities 读取 ROS master 注册信息，起飞条件由 xd_state 的新鲜遥测决定。新增模块可按已有工具补充参数定义、地面端适配及回执测试。

命令字段可使用 [JSON Schema](xd-command-v1.schema.json) 做本地格式校验。命令总长上限为 64 KiB；桥接另外检查飞机是否已配置、时间是否有效以及当前飞行阶段。task_path 使用 world 东、北、高米坐标。command_id 在所有飞机中唯一，重查同一请求时复用编号及业务参数，重新填写有效时间。通过 phase、code、message 核对执行结果；航路还需匹配本机 goal_id。结果未知时先查询遥测与原指令记录。

其他模块可用下列只读命令独立核对 uav2 的链路：

```bash
cd /home/ldb/ground_station
source /home/ldb/uav-integration/scripts/xd_single_env.sh
python3 /home/ldb/uav-integration/scripts/check_xd_interfaces.py --vehicle uav2
python3 -m packages.adapters.xd_command query_state --vehicle uav2 --mission-id integration-check
curl -fsS http://127.0.0.1:11844/api/xd/interfaces | python3 -m json.tool
```

省略 `--vehicle` 可检查全部飞机。检查器返回每个端点的 ROS 节点名、所需方向、约定类型、实测类型和 `ok`。全部匹配时退出码为 0。用它先核对模块是否上线，再用 `query_state` 验证命令与回执能否往返。
