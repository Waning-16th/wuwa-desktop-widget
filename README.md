<p align="center"><img src="installer/icon_256.png" width="96"></p>

<h1 align="center">鸣潮桌面挂件 · WuWa Desktop Widget</h1>

<p align="center">贴在壁纸上的《鸣潮》活动 / 卡池倒计时 —— 以版本时间为主轴，一眼看清什么快结束了。</p>

<p align="center"><img src="docs/preview.png" width="440"></p>

## 特点

- **融进壁纸**：透明背景，贴在桌面图标那一层。不挡窗口、不占任务栏，按「显示桌面」也不会消失。
- **版本主轴**：时间条从版本开服画到版本结束，活动和卡池各占一行。进行中的按结束时间排在前面，没开始的排在后面。
- **快结束会变色**：剩余时间少了变黄，再少变红、闪烁，并响一声。
- **悬停看奖励**：鼠标停在某一行上，会弹出起止时间（本地时间）、星声奖励和备注。
- **到期提醒**：一周内要结束的活动，由头像配一个对话框轮流提醒（天数可调）。
- **右键设置**：主题色（默认 Claude 橙，可以自定义）、浅色 / 深色壁纸、缩放、一屏行数、提醒开关、头像、开机自启。
- **自动从官网更新**：定期读取国服官网的「版本内容说明」公告，自动更新版本主轴、活动时间和卡池，不需要 AI 也不需要手动改。
- **给 AI 留了接口**：`wuwactl` 命令行加上 [AGENTS.md](AGENTS.md) 交接文档，让 Claude / Codex 之类的 AI 助手帮你定期更新活动数据。

## 安装

**方式一：安装包（推荐）**

到 [Releases](../../releases) 下载 `WuWaWidget-Setup-x.y.z.exe`，双击安装。安装时可以勾选「开机自动启动」。

**方式二：源码运行**（需要 Python 3.8+，只用标准库）

```bash
git clone <本仓库地址>
cd wuwa-desktop-widget/src
pythonw wuwa_widget.pyw
```

## 使用

| 操作 | 效果 |
|---|---|
| 鼠标悬停某一行 | 弹出详情：起止时间、星声奖励、备注 |
| 滚轮 | 条目超过一屏时上下翻 |
| 右键某一行 → 标记本期已完成 | 这一期不再提醒，变灰沉到底部 |
| 右键 → 设置… | 主题色、壁纸底色、缩放、提醒、头像、开机自启 |
| 右键 → 解锁位置 | 解锁后可以拖动，拖好记得再锁上（默认锁定，防止误拖） |
| 右键 → 从官网更新活动 | 立即读取官网公告，更新版本和活动 |
| 右键 → 编辑活动数据 | 用记事本打开 `events.json` |

> 透明效果靠「抠掉壁纸底色」实现。如果文字边缘有杂色，到 **设置 → 壁纸底色** 里选一个和挂件所在位置的壁纸最接近的颜色。

## 活动数据怎么更新

数据在 `%APPDATA%\WuWaWidget\events.json`，保存后挂件自动刷新。

**默认会自动更新**：挂件每 12 小时读一次官网公告（右键 → 从官网更新活动，可以立即更新），版本、活动时间、卡池都会自己更新。公告里没有星声数量，奖励这一栏可以用下面几种方式补：

1. **自己改**：右键 → 编辑活动数据。格式见 [AGENTS.md](AGENTS.md#3-数据格式)。
2. **命令行**：
   ```bash
   wuwactl list --text
   wuwactl upsert --json "{\"id\":\"newevent\",\"name\":\"新活动\",\"type\":\"once\",\"start\":\"2026-12-03T10:00+08:00\",\"end\":\"2026-12-17T03:59+08:00\",\"rewards\":[\"400 星声\"]}"
   ```
3. **交给 AI**：对你的 AI 助手说「读一下 AGENTS.md，帮我更新鸣潮挂件的活动数据」。还可以让它设成每隔几天自动查一次官网公告。

自带的示例数据是国服 3.8 版本「旧梦凋零的百合」。

## 自己打包

```powershell
pip install pyinstaller
# 另外需要安装 Inno Setup 6：https://jrsoftware.org/isdl.php
./build.ps1
```

生成的文件在 `dist/`：`WuWaWidget.exe`、`wuwactl.exe` 和 `WuWaWidget-Setup-x.y.z.exe`。

## 许可与声明

- 代码：[MIT](LICENSE)
- 字体：[Permanent Marker](src/fonts/LICENSE-PermanentMarker.txt)（Apache 2.0），[Yusei Magic](src/fonts/OFL-YuseiMagic.txt)（SIL OFL 1.1）
- 默认头像是 AI 生成的插画。
- 本项目是玩家自制的非官方工具，与库洛游戏（Kuro Games）无关。《鸣潮》及相关名称归其权利人所有。活动数据仅供参考，请以游戏内为准。
