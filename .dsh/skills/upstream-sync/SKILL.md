---
name: upstream-sync
description: 用于 OK-NTE 上游同步、稳定版本选择、冲突分析、本地定制去留、官方依赖升级和回退。
---

# OK-NTE 上游同步与本地差异维护

先读取共享流程 `E:\Documents\deepseek-harness\shared\upstream-sync.md`，再按本文件、`AGENTS.md` 和 `本地定制维护清单.md` 执行。项目规则优先。本项目只使用官方 `ok-script`，不维护 OK-Script Fork；WGC 兼容由 OK-NTE 自身补丁负责。

## 一、升级前备份

- 确认 OK-NTE 和游戏任务已停止。
- 在项目目录旁复制完整环境，包含 `.git`、工作区、未跟踪文件、`.venv`、模板、配置和用户数据；核对文件数与字节数。
- 记录原 HEAD、官方目标提交、实际依赖版本和可恢复备份路径。
- 备份完成前不改原环境。

## 二、Git 与 AGENTS.md 保护

`AGENTS.md` 是本地权威版本，并且应提交到个人 Fork。每个克隆都需配置本地路径合并驱动；这些配置留在 `.git` 中，不随仓库提交：

```text
# .git/info/attributes
/AGENTS.md merge=keep-local

# git config --local
merge.keep-local.driver = cmd.exe /c exit 0
pull.ff = false
pull.rebase = false
```

更新上游使用非快进合并，让 `AGENTS.md` 的本地驱动生效。禁止用 `git pull --ff-only` 绕过驱动。合并后检查 `AGENTS.md` 与本地权威副本一致。`-X ours` 会影响其他文件冲突，不用于代替文件级规则。

个人 Fork 主分支若与官方历史无共同祖先，不强推覆盖；基于官方提交创建新分支，再把权威版 `AGENTS.md` 提交并推送到该分支。

## 三、上游与依赖对齐

- 核实官方远端、个人 Fork、目标分支和最新提交；记录是否为正式标签或标签之后的开发提交。
- 用 `git merge-tree` 和文件差异预审重叠项；区分 Git 文本冲突与接口、配置、运行语义冲突。
- 以项目 `pyproject.toml` 和 `uv.lock` 为依赖基准，在确认任务停止后运行 `uv sync --locked`。
- 核对 `.venv` 中 `ok-script`、`onnxocr-ppocrv6`、`pyappify` 等实际版本。源码更新后不得让旧框架继续运行。

## 四、WGC 兼容

- 使用官方 `ok-script`，不向 `.venv/Lib/site-packages` 写入 Fork 补丁。
- 保留 `src/patches/wgc_compat.py`：仅在 Windows build 19041–20347 上真实探测 `GraphicsCaptureItem` 工厂。
- 在 `main.py` 中于 `install_startup_patches()` 之后、`ok.OK(config)` 之前调用 `install_wgc_compat()`；框架在初始化时就会筛选 capture backend。
- 保持 `window`、`update`、`ok` 三处引用一致。核对补丁加载顺序及 WGC/BitBlt 降级日志。
- 已放弃计划任务唤醒、WGC 句柄等待、启动重试和首帧重试；不得从旧 Fork 快照恢复这些行为。

## 五、恢复本地定制

按 `本地定制维护清单.md` 逐项核对并保留仍需要的功能：

- `GiftTask.py`：羁遇待机；未购买或不在首屏的礼物记为跳过。
- `LauncherTask.py` 与 `launcher_probe.py`：登录后主界面确认、双后端诊断与超时恢复。
- `resolution_notice_patch.py` 与 `startup_patches.py`：分辨率提醒改为日志。
- `openvino_detector.py`：连续同步超时恢复与请求轮换。
- `AnomalyPilgrimage.py`、`CombatCheck.py`、`BaseNTETask.py`：巡礼次数及入战诊断。
- `wgc_compat.py`：OK-NTE 自身的低版本 WGC 可用性探测。

保留上游新接口和任务重构，不用旧文件整份覆盖新版。明确淘汰的 Fork 逻辑不再移植。

## 六、验收与回退

- 运行受影响任务的定向测试和相关项目测试，重点核对每日批量结果是否返回给框架、失败是否得到非零退出状态。
- 核对实际安装依赖、WGC 补丁加载顺序、礼物跳过语义及本地诊断功能。
- 真实游戏交互未实测时明确标注；不要把单测通过或管理器显示成功当作实机验收。
- 任一步失败立即停止，从完整备份恢复原路径并核对；不得在坏状态继续叠加修改。
- 更新维护清单记录新基线、依赖版本、保留差异和实际验证结果。
