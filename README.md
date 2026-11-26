# UAV Integration · 民用无人机集群联调

当前四机仿真、Wi-Fi 连接参数、Qwen 操作和验收见 [集群巡检联调手册](docs/XD_FLEET_HANDOFF.md)。

双机启动和对接入口见 [XD 双机联调](contracts/XD_DUAL.md)。

本仓库维护地面站与 XD 底座之间的接口约定、独立 ROS 桥接包、联调配置和版本组合。地面站业务和底座功能分别保留在另外两个仓库，不复制或修改底座现有 ROS 包源码。

| GitHub 建议名称 | 本机目录 | 职责 |
|---|---|---|
| `xd-uav-system` | `../xd-uav-system` | 原仓库的 Fork；保留上游历史及许可证 |
| `uav-ground-station` | `../ground_station` | Qwen、任务分配、界面、仿真执行器及未来适配层 |
| `uav-integration` | 当前目录 | 独立桥接包、接口、配置、版本基线和联调流程 |

当前状态：底座从 `yuan99993/xd-uav-system` 克隆，基于 `dev`，本地使用 `integration/ground-station` 分支；底座功能代码未修改。已增加独立 `uav_ground_bridge` 单机命令与遥测桥接包和本机 XD 单机启动配置，使用 `uav1` 等底座命名。地面命令脚本可以请求 XD 起飞、释放航路与返航降落，地面命令行通过桥接包向 XD 规划器发送航路并等待对应任务完成。已开展真实 PX4/Gazebo 单机联调；使用 `python3 scripts/xd_single.py start --web` 可以从 Qwen 网页查询 uav1、保存巡检航线、下发起飞及巡检并查看返航落地回执。操作与边界见 `docs/XD_SINGLE_RUNBOOK.md`，运行证据保存在忽略的 `runs/xd_single`。

## 文件

- `docs/XD_SINGLE_RUNBOOK.md`：单机构建、启动、停止、飞行请求及验证步骤。
- `ros/src/uav_ground_bridge/`：独立 ROS1 包，详细接口与运行命令见包内 README。
- `scripts/build_bridge.sh`：在忽略的 `runs/bridge_ws` 中独立构建本包。
- `scripts/smoke_bridge.py`：隔离 ROS master 的合成消息冒烟检查，无飞控调用。
- `contracts/GROUND_XD.md`：业务边界、接口映射、控制交接与结果语义。
- `config/xd_ros1.example.json`：待校准的命名空间、坐标与连接配置。
- `versions.lock.json`：底座与地面站已提交源码的 SHA；运行时联调尚待进行。
- `scripts/configure_remotes.sh`：在本地设置三个仓库的 origin，不创建远程仓库、不推送。
- `scripts/record_versions.py`：记录或核对地面站和底座的已提交版本。
- `docs/GITHUB_SETUP.md`：创建远程仓库、首次提交与推送的完整操作。

## 先做什么

地面站远程为 https://github.com/LiDaibo122/uav-ground-station ，本仓库远程为 https://github.com/LiDaibo122/uav-integration 。两个本地仓库的 origin 已分别配置。底座目前保留原 upstream，尚未配置用户 Fork 的 origin。

单机状态、起飞、基础航路执行和返航落地已进行一次本机验证，后续再完善地面端接口、Qwen 和多机流程。底座如需推送修改，先建立自己的 Fork；新环境配置和版本升级方式见 GitHub 操作说明。

`config/xd_ros1.example.json` 用于记录预留配置。运行中的双机桥接读取 `ros/src/uav_ground_bridge/config/dual.yaml` 和 `xd_interfaces.yaml`。更换仿真场景时，由双方核对飞机类型、Home、跑道方向、world 原点、TF 和 PX4 参数。
