"""鸣潮桌面挂件 —— 公共部分：数据目录、配置读写、时间计算、数据校验。

挂件本体（wuwa_widget.pyw）和给 AI / 脚本用的命令行工具（wuwactl.py）都用这里的函数，
所以两边对 events.json / settings.json 的理解永远一致。只用 Python 标准库。
"""
import json
import os
import shutil
import sys
from datetime import datetime, timedelta, timezone

APP_NAME = "WuWaWidget"
VERSION = "1.1.0"


# ---------------------------------------------------------------- 路径
def app_dir():
    """程序自带资源（字体、默认数据、头像）所在目录；打包成 exe 后是 PyInstaller 的解包目录。"""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def data_dir(override=None):
    """用户数据目录。优先级：参数 --data > 环境变量 WUWA_WIDGET_DATA > %APPDATA%\\WuWaWidget。"""
    d = override or os.environ.get("WUWA_WIDGET_DATA") or os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    os.makedirs(d, exist_ok=True)
    return d


def paths(override=None):
    d = data_dir(override)
    return {
        "dir": d,
        "events": os.path.join(d, "events.json"),
        "settings": os.path.join(d, "settings.json"),
        "state": os.path.join(d, "state.json"),
    }


def ensure_data(override=None):
    """第一次运行时把自带的示例数据复制到用户数据目录。"""
    p = paths(override)
    if not os.path.exists(p["events"]):
        src = os.path.join(app_dir(), "default_events.json")
        if os.path.exists(src):
            shutil.copyfile(src, p["events"])
        else:
            save_json(p["events"], {"items": []})
    return p


def parse_data_arg(argv):
    """从命令行里取出 --data <目录>，返回 (目录或 None, 剩下的参数)。"""
    out, d, i = [], None, 0
    while i < len(argv):
        if argv[i] == "--data" and i + 1 < len(argv):
            d = argv[i + 1]
            i += 2
            continue
        if argv[i].startswith("--data="):
            d = argv[i].split("=", 1)[1]
        else:
            out.append(argv[i])
        i += 1
    return d, out


# ---------------------------------------------------------------- JSON
def load_json(path, default):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, obj, backup=False):
    """原子写入（先写临时文件再替换），UTF-8 无 BOM、LF、2 空格缩进。"""
    if backup and os.path.exists(path):
        shutil.copyfile(path, os.path.splitext(path)[0] + ".bak.json")
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)


# ---------------------------------------------------------------- 设置
DEFAULT_SETTINGS = {
    "accent": "#D97757",          # 主题色（默认 Claude 橙）
    "mode": "light",              # light = 浅色壁纸 / dark = 深色壁纸
    "wallpaper": "#FEFEFB",       # 壁纸底色，透明抠色用；跟壁纸越接近，文字边缘越干净
    "scale": 1.0,                 # 整体缩放
    "max_rows": 9,                # 一屏显示几行，多了用滚轮翻
    "show_clock": True,           # 顶部时钟和日期
    "remind": True,               # 到期提醒气泡
    "remind_days": 7,             # 剩几天开始提醒
    "sound": True,                # 进入红色报警时响一声
    "auto_fetch": True,           # 定期从官网公告自动更新活动
    "fetch_hours": 12,            # 自动更新间隔（小时）
    "avatar": "",                 # 提醒气泡旁的头像；空 = 自带头像，"none" = 不显示，其他 = PNG/GIF 路径
    "remind_lines": [             # 提醒台词，{n}=活动名，{l}=剩余时间
        "「{n}」只剩 {l} 了，别忘了哦！",
        "「{n}」还有 {l} 就结束啦，奖励记得领完。",
        "提醒一下：「{n}」{l}后结束。",
    ],
}

ACCENT_PRESETS = [
    ("Claude 橙", "#D97757"),
    ("赤红", "#B8382C"),
    ("樱粉", "#D9668A"),
    ("海蓝", "#3E7CB1"),
    ("竹青", "#4E8F6A"),
    ("紫藤", "#7E63B8"),
    ("墨灰", "#5A5A66"),
]


def load_settings(path):
    s = dict(DEFAULT_SETTINGS)
    s.update(load_json(path, {}))
    return s


# ---------------------------------------------------------------- 时间
def now():
    return datetime.now(timezone.utc).astimezone()


def parse_time(s):
    """ISO 时间；没写时区的按服务器时间 +08:00 处理。"""
    d = datetime.fromisoformat(s)
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(hours=8)))
    return d


def parse_tz(s):
    sign = 1 if s[0] == "+" else -1
    h, m = s[1:].split(":")
    return timezone(sign * timedelta(hours=int(h), minutes=int(m)))


def cycle(it, t):
    """返回这一项「当前这一期」的 (开始, 结束)；未设置返回 None。"""
    typ = it.get("type")
    try:
        if typ == "once":
            return parse_time(it["start"]), parse_time(it["end"])
        if typ == "weekly":
            tz = parse_tz(it.get("tz", "+08:00"))
            lt = t.astimezone(tz)
            hh, mm = map(int, it.get("time", "04:00").split(":"))
            base = lt.replace(hour=hh, minute=mm, second=0, microsecond=0)
            start = base - timedelta(days=(lt.weekday() - int(it.get("weekday", 0))) % 7)
            if start > lt:
                start -= timedelta(days=7)
            return start, start + timedelta(days=7)
        if typ == "periodic":
            if not it.get("anchor"):
                return None
            a = parse_time(it["anchor"])
            p = timedelta(days=float(it.get("period_days", 14)))
            start = a + ((t - a) // p) * p
            return start, start + p
    except Exception:
        return None
    return None


def item_key(it, end):
    return f"{it.get('id', it.get('name'))}@{end.isoformat()}"


def fmt_left(d):
    s = int(d.total_seconds())
    if s <= 0:
        return "已结束"
    dd, s = divmod(s, 86400)
    hh, s = divmod(s, 3600)
    if dd:
        return f"{dd}天 {hh}时"
    if hh:
        return f"{hh}时 {s // 60}分"
    return f"{s // 60}分钟"


def status_of(it, t, done):
    """返回 (状态, 剩余时间文字)。状态：upcoming/ok/warn/alarm/done/ended/unset。"""
    c = cycle(it, t)
    if c is None:
        return "unset", "未设置"
    s, e = c
    if t < s:
        return "upcoming", fmt_left(s - t) + "后开始"
    left = e - t
    if left.total_seconds() <= 0:
        return "ended", "已结束"
    if item_key(it, e) in done:
        return "done", "已完成"
    if left <= timedelta(hours=float(it.get("alarm_h", 24))):
        return "alarm", fmt_left(left)
    if left <= timedelta(hours=float(it.get("warn_h", 72))):
        return "warn", fmt_left(left)
    return "ok", fmt_left(left)


def sort_items(items, t, done):
    """进行中按结束时间 → 未开始按开始时间 → 已完成/已结束 → 未设置。"""
    def order(it):
        c = cycle(it, t)
        if c is None:
            return (3, 0)
        s, e = c
        if e <= t or item_key(it, e) in done:
            return (2, e.timestamp())
        if t < s:
            return (1, s.timestamp())
        return (0, e.timestamp())
    return sorted(items, key=order)


# ---------------------------------------------------------------- 校验
ITEM_TYPES = ("once", "weekly", "periodic")


def validate_events(data):
    """返回问题列表（空列表 = 没问题）。"""
    errs = []
    if not isinstance(data, dict) or not isinstance(data.get("items"), list):
        return ["顶层必须是对象，并且有 items 数组"]
    v = data.get("version")
    if v:
        for k in ("start", "end"):
            try:
                parse_time(v[k])
            except Exception:
                errs.append(f"version.{k} 不是合法的 ISO 时间")
    ids = set()
    for i, it in enumerate(data["items"]):
        tag = f"items[{i}]({it.get('id', '?')})"
        if not it.get("id"):
            errs.append(f"{tag}: 缺少 id")
        elif it["id"] in ids:
            errs.append(f"{tag}: id 重复")
        ids.add(it.get("id"))
        if not it.get("name"):
            errs.append(f"{tag}: 缺少 name")
        typ = it.get("type")
        if typ not in ITEM_TYPES:
            errs.append(f"{tag}: type 必须是 {'/'.join(ITEM_TYPES)}")
        elif typ == "once":
            try:
                if parse_time(it["end"]) <= parse_time(it["start"]):
                    errs.append(f"{tag}: end 必须晚于 start")
            except Exception:
                errs.append(f"{tag}: start/end 不是合法的 ISO 时间")
        elif typ == "weekly":
            if not (0 <= int(it.get("weekday", 0)) <= 6):
                errs.append(f"{tag}: weekday 取 0(周一)~6(周日)")
        elif typ == "periodic" and it.get("anchor"):
            try:
                parse_time(it["anchor"])
            except Exception:
                errs.append(f"{tag}: anchor 不是合法的 ISO 时间")
        if "rewards" in it and not isinstance(it["rewards"], list):
            errs.append(f"{tag}: rewards 必须是字符串数组")
    return errs
