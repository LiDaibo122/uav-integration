# XD 集群巡检联调手册

本机用四套 PX4、MAVROS 和 XD 固定翼节点共用一个 Gazebo 世界。地面站负责 Qwen 对话、可用性检查、CBBA 分工和逐机任务顺序。XD 规划器和控制器负责飞行，地面站用执行编号关联每架飞机的回执。地面主机和 XD 主机通过 Wi-Fi 对接时可先用同一套规划界面验收遥测和分工。

## 1. 在本机看四架飞机执行

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_single.py start --vehicles 4 --web
```

等待 Gazebo 出现四架飞机。在浏览器打开 [本机 Qwen 工作台](http://127.0.0.1:11844/chat.html)，等状态栏显示 4/4 在线、四架有效定位且在地面。Windows QGC 可继续使用已有的 UDP 接收。启动器支持 1 到 4 架，原来的 `--dual` 等同于 `--vehicles 2`。切换机数前先停止当前场次。

使用下面的文字坐标示例时，取消勾选 **使用已提交任务库**，把这段话发给 Qwen。

> 只规划，不执行。仿真 world 坐标，单位米。道路东650北0，河堤东650北120，学校东650北240，水库东650北360，桥面东900北360。使用 CBBA，根据各机实时状态自动分配，完成后返航。

核对卡片上五个任务的坐标和逐机顺序，在当前对话点 **确认飞行**。 网页会显示每架飞机的任务进度，Gazebo 可看运动，QGC 可切换系统号 1–4。若要演示检修，在确认前先向主对话发送 **保持这五个点，uav3 本轮检修，请排除它重新分配。** 此时请以最新卡片为准。排除只作用于这轮规划。

可用下面的命令代替手动发任务，在一场新启动、四机空闲的仿真中完成自动验收。脚本会通过 Qwen 规划并执行，复查重复确认、逐机航点顺序、返航回执和最终上锁状态。

```bash
cd /home/ldb/ground_station
source /home/ldb/uav-integration/scripts/xd_single_env.sh
python3 tests/verify_xd_fleet_execution.py --vehicles 4 --output runs/xd_four_acceptance.json
```

```bash
python3 /home/ldb/uav-integration/scripts/xd_single.py status
python3 /home/ldb/uav-integration/scripts/xd_single.py stop
```

`stop` 结束本场仿真并报告进程和 tmux 的退出情况。在新终端运行，或在 tmux 中按 `Ctrl+b` 再按 `d` 后运行。可用 `--headless` 启动无 Gazebo 图形的同一仿真。

## 2. 两台电脑通过 Wi-Fi 对接

双方使用同一份 [连接配置](../config/xd_link.yaml)。若继续使用默认命名，通常只需要改三项。

| 字段 | 填写内容 |
|---|---|
| `master_uri` | 现有 ROS Master 的局域网地址，含实际端口 |
| `ground_ip` | XD 主机能直接回连的地面 ROS 主机 IPv4 |
| `xd_ip` | 地面站能直接访问的 XD ROS 主机 IPv4 |
| `vehicles` | 有增减或改名时，按底座登记机号及其绝对命名空间 |
| `bridge_namespace` | 默认 `/ground_bridge`，有命名冲突时更换 |

**准备。** 两端先加载各自 ROS Noetic 工作空间。XD 端须能找到 `uav_ground_bridge` 和底座消息包。地面端的只读网页使用地面站代码、XD Python 消息及规划库和本地 Ollama/Qwen。当前电脑可运行 `source /home/ldb/uav-integration/runs/xd_single_ws/devel/setup.bash`，如需额外解包的 ROS 依赖，可先加载 `scripts/xd_single_env.sh`。下面的命令自行从 YAML 设置本进程的网络环境。新机器的构建见 [现有构建步骤](XD_SINGLE_RUNBOOK.md)。

**XD 主机。** 已有 Master 时直接复用。由 XD 主机新建 Master 时，在独立终端执行 `python3 scripts/xd_link.py master`。在启动底座节点的终端中，先运行：

```bash
cd /home/ldb/uav-integration
source <(python3 scripts/xd_link.py env --role xd)
```

再按底座负责人的流程启动 XD，让其节点向地面站公布可回连的地址。已有节点若使用回环地址注册，应先由负责人调整其启动环境。另开已加载 ROS 环境的终端，启动前台桥接：

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_link.py bridge
```

桥接已经在该 Master 上运行且配置正确时，可直接做地面端检查。XD 侧应有四种遥测源，另有每架飞机的 `control_manager/state` 供网页核对定位和就绪状态。

**地面主机。** 以下示例假定两个仓库目录相邻，地面站目录名为 `ground_station`。布局不同时可设置 `GROUND_STATION_ROOT`。

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_link.py check
python3 scripts/xd_link.py console
```

检查成功时，每架飞机都显示 `fresh_telemetry: true`、`query: STATE_SNAPSHOT`、`phase: completed`。它检查四种新鲜遥测以及带唯一编号的逐机查询往返。打开 [地面端只读规划台](http://127.0.0.1:11845/chat.html)，使用第 1 节的自然语言生成草案和重算。手工启动的 `bridge`、`console`、`master` 分别在自己的终端按 `Ctrl+C` 退出。

这条跨机链路开放遥测、查询回执和 Qwen 分配预览。本机仿真的确认执行入口在 11844。实机执行仍需与底座负责人对接确认执行接口、空中任务占用反馈及返航完成回执。只读规划台遇到已在空中、任务占用状态未知的飞机，会标明原因并从本轮分配中排除。

**连接诊断。** 若 Master 可达但收不到遥测或回执，检查两端公布的 ROS 地址、Wi-Fi 客户端隔离及主机防火墙。ROS1 的话题数据由节点直接建立 TCP 连接。WSL2 中应使用对端能回连的 Linux 地址，双方还应同步系统时间。若仅部分飞机失败，核对该机的命名空间、`world` 坐标系和话题新鲜度。

## 3. 与模块负责人核对的接口

| 对接内容 | 维护入口 |
|---|---|
| 双方网络、飞机清单 | [xd_link.yaml](../config/xd_link.yaml)，支持 `--profile 文件路径` 载入现场副本 |
| 飞机状态、电量、world 里程计输入话题 | [bridge.yaml](../ros/src/uav_ground_bridge/config/bridge.yaml) 的 `topics`，现场桥接从此读取后叠加机号配置 |
| XD 规划、控制和反馈的相对名称、类型及方向 | [xd_interfaces.yaml](../ros/src/uav_ground_bridge/config/xd_interfaces.yaml) |
| 地面请求、执行回执、world 巡检观测 | [请求格式](../contracts/xd-command-v1.schema.json)、[回执格式](../contracts/xd-result-v1.schema.json)、[观测格式](../contracts/xd-inspection-observations-v1.schema.json) |
| 每架容量、标称速度、载荷、遥测时效 | 地面站仓库 `config/xd_planning.json` |

集群草案的机器可读格式见 [分配结果 JSON Schema](../contracts/xd-allocation-preview-v1.schema.json)。在地面端 HTTP `POST /api/chat` 返回值中读取 `draft`，在执行验收报告中读取 `plan`。`tasks` 给出任务编号与位置，`assignments.uav4` 这样的数组按执行顺序引用任务编号，`unassigned` 记录未分配原因。跨模块交接时建议先用报告中的同一份草案核对编号和顺序。

地面请求走 `<bridge_namespace>/command`，逐机回执走 `/result` 后缀，聚合遥测走 `/telemetry` 后缀。三个话题的 ROS 类型均为 `std_msgs/String`，内容为 JSON。双方用 `vehicle_id`、`mission_id`、`command_id` 核对身份。点坐标采用共享 `world`，东、北、上，单位米。

## 4. 验证更大机数的分配

```bash
cd /home/ldb/ground_station
python3 tests/verify_xd_allocation_scale.py --vehicles 16 --output runs/xd_16_planning.json
```

此项使用合成遥测调用地面站同一个 CBBA 规划函数。默认每机容量为 2。正常场景为 16 架、32 项任务。退化场景设置一架低电量、一架遥测过期，预期 28 项已分配、4 项显示待分配原因。可将机数改为 32 复测 64 个任务。它验收算法容量和任务唯一性。带 Gazebo、PX4 和 XD 回执的本机飞行验收规模为四架。

## 本机验收记录

2026-11-19 的四机无图形仿真中，Qwen 调用 CBBA，将道路、河堤、学校分别分给 uav1、uav2、uav3，uav4 依次执行水库和桥面。四架均有航线完成和返航落地上锁回执。两次确认同一草案时，各机只执行了一次。完整结果在地面站 `runs/xd_four_final.json`。

只读桥接使用两个本机回环地址模拟两端，并在独立命名空间核对四架的遥测与查询回执。排除 uav3 后，学校交给 uav2，五个巡检点均保留，巡检高度仍为 40 米。规划前后记录在地面站 `runs/xd_four_monitor.json`。实际 Wi-Fi 双主机连通性需要在现场复测。

32 架合成遥测的 64 个巡检任务全部获得分配。降低一架电量、令另一架遥测过期后，60 项获得分配，其余 4 项记录容量不足。详细分工见地面站 `runs/xd_32_planning.json`。
