# XD 集群自动分配验收

本阶段用实时 XD 双机仿真遥测和本地 Qwen 生成民用巡检分配草案。分配工具使用已有 CBBA。提交给它的任务可为点或矩形。矩形的分配距离按中心估算，S 形是可选的覆盖偏好，完整扫线、入场和转弯留给航线规划阶段。

## 启动和自动验收

在 WSL 第一个终端启动双机。加 `--headless --qgc-host off` 可以只看网页和回执。

```bash
cd /home/ldb/uav-integration
python3 scripts/xd_single.py start --dual --web
```

在第二个终端运行以下命令。验收脚本需要空闲且没有历史任务的新仿真。它会等待两机起飞条件就绪，创建临时的模拟道路塌方报告，然后在同一个只规划会话里两次请求 Qwen。退出时会清除本次临时观测。

```bash
cd /home/ldb/ground_station
source /home/ldb/uav-integration/scripts/xd_single_env.sh
python3 tests/verify_xd_fleet_planning.py --output runs/xd_allocation_acceptance.json
```

通过时打印 `PASS`。第一次返回三项任务，只有道路附近有待复核报告，道路得高优先级，其余为常规；每个任务恰有一个归属。第二次假设 uav2 检修，只在本轮规划排除它，保持设备真实遥测；uav1 接两项，剩余一项显示容量已满。脚本同时监听地面站 ROS 命令，检查飞行命令为零、两机在地面上锁且没有新任务记录。报告含两次快照和分配结果。

## 网页手动复核

在上面已经加载环境的第二个终端运行：

```bash
python3 tests/verify_xd_fleet_planning.py --seed-only
```

打开 <http://127.0.0.1:11844/chat.html?mode=plan>。这个页面只开放分配、查询状态和查询接口三个工具。发送：

1. “请集群自动分配三个巡检任务，只规划。以 world 为基准，道路东300米北0米，河堤东300米北120米，桥面东500米北120米。请根据观测判定优先级。”
2. “保持刚才三个任务，假设 uav2 本轮检修，排除它，用最新状态重新分配，只规划。”

核对分配卡中的机号及顺序、优先级、观测原文和未分配原因。展开实际工具记录可查 `xd_allocate` 的输入和返回快照。停止本次仿真：

```bash
python3 /home/ldb/uav-integration/scripts/xd_single.py stop
```

## 给模块负责人

- 观测输入暂用仿真 ROS 参数 `/ground_bridge/planning/observations/<观测编号>`，每次规划重新读取。结构见[观测格式](xd-inspection-observations-v1.schema.json)。更新同一编号为 `resolved` 后，该报告不再提高优先级。仿真重启时清空。观测时间使用 Unix 秒，单位与仿真 `/clock` 不同。
- 遥测通过现有地面站快照输入，采集时间、电量、定位、飞行阶段或任务状态不满足条件时返回原因。载荷和标称速度取自地面站 `config/xd_planning.json`。可在 `aircraft_profiles` 下按机号覆盖，例如 `{"uav2":{"capabilities":["rgb","thermal"],"speed_mps":18}}`。这是规划用的设备声明。
- 默认按 25 米半径匹配点观测，矩形取区内观测；未来时间、已解决和超过 30 分钟的报告不参与提级。有效待复核报告使任务成为高优先级，其余为常规。用户明确指定等级时保存其原话。CBBA 根据任务收益、预计到达时间、电量和载荷约束计算归属及次序。每机本轮最多两项，策略参数在上述 JSON 文件中，可在下次启动前调整。
- `xd_allocate` 新草案传 `tasks`，沿用当前会话的任务重新计算时省略 `tasks`。排除飞机传 `exclude_vehicles`，恢复全部候选传空数组。结果提供 `id / created_at / fleet / tasks / assignments / unassigned`。任务编号在该草案内唯一。上层可保存草案 ID 与快照用于复盘。
- 集群点巡检已接通版本确认与逐机回执，操作见下节。区域分配仍可预览，固定翼 S 形航线的单机入口见 [XD 双机说明](XD_DUAL.md)。

## 集群点巡检执行与统一验收

在刚启动的本地双机仿真中，按顺序运行上述只规划验收及以下飞行验收，两者可共用一次启动。飞行验收需要两架飞机空闲、在地面上锁且本场次尚无飞行任务。系统使用两套本机 PX4 SITL 地址与仿真时钟。

```bash
cd /home/ldb/ground_station
source /home/ldb/uav-integration/scripts/xd_single_env.sh
python3 tests/verify_xd_fleet_execution.py --output runs/xd_cluster_execution.json
```

验收脚本让 Qwen 先分配三个点，再确认同一草案两次。通过条件为两机各完成一次起飞、一次本机航线、一次航路释放、一次返航上锁；同一飞机的四项 ROS 命令共享任务编号，各有独立指令编号。脚本检查下发坐标及顺序与草案一致。输出报告保留完整回执、实际 ROS 命令和最终遥测。

手动使用时，可在普通 XD 调度页直接对话，也可在只规划页的草案卡片点击“在调度页打开这份草案”，使用当前页面的侧边调度对话框。核对对话框中的草案编号、任务归属、巡检高度和返航设置后，发送“按刚才的集群方案执行”。重复确认返回原记录。请求中有修改位置、改高度等新条件时，先生成新版本再确认。默认场景巡检高度为 40 米，地面飞机先起飞，已在空中且满足条件的飞机接续航线。各机按所分点执行，完成后返回 XD 的返航落地回执。本阶段的完成指标是飞机完成航线并落地，灾情图像和观测复核有独立的验收条件。

| 对接项 | 约定 |
| --- | --- |
| 草案确认 | Qwen 工具 `xd_confirm_allocation(plan_id)`。草案由服务器按当前会话和仿真 `run_id` 读取，网页核对所展示的版本。坐标和机号从保存的草案取出 |
| 执行查询 | `GET /api/xd/executions/<plan_id>`；对话可调用 `xd_allocation_status`。每机保留任务编号、执行编号、阶段、原因和分步回执 |
| 确认时有飞机不可用 | 该机显示 `rejected` 和原因，可用飞机独立执行。恢复连接后重复确认只读回执。剩余任务可重新规划 |
| 进程重启 | 按场次和草案编号保存确认记录。已经确认的草案只返回旧记录；中断处缺回执时显示 `unknown`，由联调人员核对 |
| 汇总状态 | `running` 执行中；`completed` 全部完成；`partial` 有飞机完成且仍有拒绝、失败或未分配任务；`failed` 无飞机成功；`unknown` 有待核实结果 |

二次确认、版本不匹配、陈旧遥测、后端重启的回归用例可单独运行：

```bash
python3 -m unittest discover -s tests -p 'test_xd_dispatch.py'
```
