# AGENTS.md —— 给 AI 助手的交接文档

这份文档写给帮用户维护「鸣潮桌面挂件」数据的 AI 助手（Claude Code、Codex、Cursor、DeepSeek 等都行）。
挂件**自己会定期读取官网公告**（`wuwactl fetch` 也是同一套逻辑），自动更新版本主轴、活动起止时间和卡池。
公告里**没有**的信息才需要你来补：各活动给多少星声、下半卡池阵容、前瞻和兑换码、公告以外的临时活动。

---

## 1. 数据在哪

| 文件 | 内容 | 谁来改 |
|---|---|---|
| `%APPDATA%\WuWaWidget\events.json` | 版本时间轴、活动、卡池 | **你**（通过 `wuwactl`） |
| `%APPDATA%\WuWaWidget\settings.json` | 主题色、缩放、提醒等外观设置 | 用户（右键 → 设置），或你按用户要求改 |
| `%APPDATA%\WuWaWidget\state.json` | 挂件位置、「本期已完成」标记 | 挂件自己；`wuwactl done/undone` |

- 数据目录可以用 `--data <目录>` 参数或环境变量 `WUWA_WIDGET_DATA` 改。`wuwactl paths` 会打印实际路径。
- 挂件每秒检查文件有没有变化，**改完不用重启**。
- 时间统一写**国服服务器时间 +08:00** 的 ISO 格式，例如 `2026-12-03T10:00:00+08:00`。挂件会换算成用户的本地时间显示。

## 2. 接口：wuwactl

优先用命令行工具改数据。它会先校验格式，再备份成 `events.bak.json`，最后原子写入，不会写坏文件。

- 安装版：`%LOCALAPPDATA%\Programs\WuWaWidget\wuwactl.exe`（安装程序会把它加入 PATH，可以直接敲 `wuwactl`）
- 源码版：`python src/wuwactl.py`

```text
wuwactl list [--expiring 7] [--text]        列出条目和当前状态（JSON；--text 是表格）
wuwactl get <id>                            看一条
wuwactl upsert --json '<对象或数组>'          新增，或按 id 整条覆盖（也支持 --file / 标准输入）
wuwactl patch <id> --json '<部分字段>'        只改部分字段
wuwactl remove <id> [<id> ...]              删除
wuwactl prune --days 3                      删掉已结束超过 3 天的一次性活动
wuwactl set-version --name 3.9 --title 版本名 --start <ISO> --end <ISO>
wuwactl done <id> / undone <id>             标记 / 取消「本期已完成」
wuwactl fetch [--dry-run]                   从官网「版本内容说明」自动更新（不覆盖已填的 rewards / note）
wuwactl validate                            校验 events.json
wuwactl settings [<键> <值>]                 看 / 改设置（值按 JSON 解析，如 '"#D97757"'、1.2、true）
wuwactl schema                              打印字段说明
```

输出都是 JSON。退出码：0 成功，1 参数错误，2 校验没通过（stderr 里有原因）。

## 3. 数据格式

```jsonc
{
  "version": { "name": "3.8", "title": "旧梦凋零的百合",
               "start": "2026-11-12T11:00:00+08:00", "end": "2026-12-22T04:00:00+08:00" },
  "items": [
    // 一次性活动
    { "id": "lahailuo", "name": "拉海洛方块・逆转", "type": "once",
      "start": "2026-11-19T04:00:00+08:00", "end": "2026-12-03T03:59:00+08:00",
      "rewards": ["400 星声"], "note": "休闲活动", "warn_h": 48, "alarm_h": 12 },
    // 卡池：kind = pool
    { "id": "pool1", "kind": "pool", "name": "上半卡池：莉莉", "type": "once",
      "start": "...", "end": "...", "rewards": ["5★ 莉莉", "复刻：西格莉卡、仇远"] },
    // 每周重置
    { "id": "weekly", "name": "周本 / 每周重置", "type": "weekly",
      "weekday": 0, "time": "04:00", "tz": "+08:00", "no_remind": true },
    // 固定周期：anchor 填任意一次刷新时刻
    { "id": "tower", "name": "逆境深塔（深境再临）", "type": "periodic",
      "anchor": "2026-12-07T04:00:00+08:00", "period_days": 28, "rewards": ["800 星声"] }
  ]
}
```

约定：
- `source: "official"` 的条目是 `fetch` 自动生成的，结束 3 天后会被自动清理；你手动加的条目不会被它删。
- `id` 用英文或数字，在整个文件里唯一。新版本的活动换新 id，不要沿用上个版本的。
- `rewards` 建议**只写星声**（大多数玩家只关心这个），例如 `"1200 星声"`。不知道就写 `"星声：待确认"`。
- 推算出来、还没核实的信息，在 `note` 里写清楚「推算」或「据前瞻，以游戏内为准」。
- 周本、深塔、海墟、终焉矩阵这类常驻周期项不要删；一次性活动结束后用 `prune` 清理。

## 4. 去哪找信息

按可靠程度从高到低：

1. **游戏内**（最准）：F1 = 推荐活动（左侧第二个页签是周期活动），F2 = 索拉指南。奖励预览里星声图标右下角的数字就是星声数量。
2. **官网公告 JSON**（国服，不用登录）：
   - 文章列表：`https://media-cdn-mingchao.kurogame.com/akiwebsite/website2.0/json/G152/zh/ArticleMenu.json`
   - 文章正文：`https://media-cdn-mingchao.kurogame.com/akiwebsite/website2.0/json/G152/zh/article/{articleId}.json`（正文在 `articleContent`，是 HTML）
   - 重点看标题带「版本内容说明」「版本资讯」「唤取」「近期活动汇总」的文章。很多时间表是图片，读不到就去游戏里看。
3. **前瞻直播 / 社区汇总**：只采信多个来源一致的信息，并在 `note` 里注明。

## 5. 推荐的定期任务

如果你的环境支持定时任务，可以照下面设：

| 频率 | 做什么 |
|---|---|
| 每 3 天 | 先跑 `wuwactl fetch`（挂件开着的话它自己也会跑）。然后补公告里没有的：下半卡池阵容、前瞻摘要、兑换码 |
| 每周一次 | 用户不在电脑前、游戏也没开的时候，进游戏核对活动结束时间和星声，修正数据 |
| 新版本当天 | `set-version` 换主轴；上下半卡池各加一条 `kind: pool` |

可以直接用的任务提示词模板：

> 读 AGENTS.md。用 `wuwactl list` 看现有数据，再按第 4 节的官网 JSON 查比上次更新的公告。把新的活动、卡池写进去（只记星声），结束超过 3 天的用 `prune` 清掉。最后用三五句话告诉我改了什么、哪些是推算。

## 6. 规矩

- **只读不动**：进游戏只看。不要抽卡、不要花任何货币、不要领奖励、不要开始战斗、不要改游戏设置。只有用户明确授权时，才可以代输兑换码。
- **别打扰用户**：用户正在用电脑或者正在玩游戏时，不要进游戏操作。
- 不要改 `settings.json` 里用户自己选的外观，除非用户要求。
- 改完跑一次 `wuwactl validate`。

## 7. 源码结构（要改挂件本身时看）

```
src/wuwa_core.py      数据目录、JSON 读写、时间计算、校验（挂件和 CLI 共用）
src/wuwa_widget.pyw   挂件本体（tkinter，贴到桌面图标层）
src/wuwactl.py        命令行接口
src/wuwa_fetch.py     官网公告解析（版本内容说明 → events.json）
src/default_events.json  第一次运行时复制到数据目录的示例数据
build.ps1             用 PyInstaller 打 exe，再用 Inno Setup 打 setup.exe
installer/wuwa_widget.iss  安装程序脚本
```

只用 Python 标准库（3.8+），不依赖第三方包。
