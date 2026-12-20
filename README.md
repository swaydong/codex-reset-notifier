# Codex 重置提醒

[![检查状态](https://github.com/swaydong/codex-reset-notifier/actions/workflows/watch.yml/badge.svg)](https://github.com/swaydong/codex-reset-notifier/actions/workflows/watch.yml)

同步 [Did Codex Reset](https://didcodexreset.com/api.html) 收录的 [Tibo](https://x.com/thsottiaux) 公开重置公告。只跟踪明确预告、重置完成和发放重置券。预告与完成分别提醒，时间按北京时间显示。账号是否在活动范围内，请以个人用量页为准。

## 运行

GitHub Actions 每小时从第 3 分钟开始每隔 5 分钟计划检查一次。平台繁忙时可能延迟或漏跑。使用公开仓库标准 Linux 运行器，仓库转为私有后自动跳过。无需 Codex 登录或模型调用。

- 在 [Server酱 Turbo](https://sct.ftqq.com/sendkey/) 绑定个人微信服务号，将 SendKey 存入仓库的 Actions secret `SERVERCHAN_SENDKEY`。不要把密钥提交到文件或贴到 Issues。
- 未配置密钥时仅维护[公开记录](timeline.json)。首次检测到密钥时发送一条测试消息，不回放历史公告。手动复测可在 Actions → Tibo reset tracker → Run workflow 勾选 test。
- 免费服务号卡片可能只显示标题，点开查看原文链接。平台受理不保证微信送达。每个北京时间自然日最多请求 5 次，测试和失败计入。同轮多条合并发送。请勿让其他应用共用同一发送额度。
- 接口不可用时保留原记录。推送失败不更新已通知列表，下一轮重试，达到日上限后等待次日。超过 24 小时的旧完成消息不补发。数据源最多返回最近 10 条，可能有遗漏。若推送成功后保存中断，下一轮可能重复。
- 公开的 timeline.json 保存近期事件的来源编号、时间、类型、去重标记及本工具的匿名计数。检查周次每周更新一次。要暂停，请在 Actions 中禁用工作流。

## 开发

使用 Python 3.9+ 标准库。运行 `python3 -m unittest -q` 做离线测试。不配置密钥运行 `python3 monitor.py` 可以只同步公开数据，请勿把本地重建的文件覆盖到已运行的实例。

这是独立社区工具。第三方数据源可能延迟或误判。自动重置与可储存的重置券区别见 [OpenAI 说明](https://help.openai.com/en/articles/20001498-how-resets-work-in-codex)。
