"""鸣潮桌面挂件：透明背景、贴在桌面图标那一层的活动 / 卡池倒计时。

- 时间条以「版本开始 ~ 版本结束」为主轴，活动和卡池各占一行，按紧急程度自动排序。
- 鼠标悬停某一行看详情和奖励；滚轮翻页；右键打开菜单和设置。
- 一周内要结束的活动，会由头像配一个对话框轮流提醒。
- 数据在 %APPDATA%\\WuWaWidget\\events.json，改完自动重读；给 AI 用的接口见 wuwactl.py 和 AGENTS.md。
"""
import colorsys
import ctypes
import os
import queue
import sys
import threading
import time
import tkinter as tk
import winreg
import winsound
from ctypes import wintypes
from datetime import datetime, timedelta
from tkinter import colorchooser, filedialog

import wuwa_core as core

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
except Exception:
    pass
u32 = ctypes.windll.user32

HERE = core.app_dir()
for _f in ("PermanentMarker-Regular.ttf", "YuseiMagic-Regular.ttf"):   # 自带字体只在本进程加载（FR_PRIVATE）
    _p = os.path.join(HERE, "fonts", _f)
    if os.path.exists(_p):
        ctypes.windll.gdi32.AddFontResourceExW(_p, 0x10, 0)
CLOCK_FONT, HAND_FONT, UI_FONT = "Permanent Marker", "Yusei Magic", "Microsoft YaHei UI"
WEEK = "月火水木金土日"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


# ---------------------------------------------------------------- 配色：由一个主题色推出整套颜色
def _rgb(c):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


def _hex(r, g, b):
    return "#%02x%02x%02x" % tuple(max(0, min(255, int(round(v)))) for v in (r, g, b))


def mix(a, b, t):
    """a、b 两色按 t 混合（t=0 是 a，t=1 是 b）。"""
    ra, rb = _rgb(a), _rgb(b)
    return _hex(*(x + (y - x) * t for x, y in zip(ra, rb)))


def hue_shift(c, deg, sat=1.0):
    r, g, b = (v / 255 for v in _rgb(c))
    h, l, s = colorsys.rgb_to_hls(r, g, b)
    r, g, b = colorsys.hls_to_rgb((h + deg / 360) % 1, l, min(1, s * sat))
    return _hex(r * 255, g * 255, b * 255)


def palette(accent, mode, wall):
    key = wall if mode == "light" else "#0b0b10"
    if mode != "light" and wall and sum(_rgb(wall)) < 120:
        key = wall
    kr = _rgb(key)
    hit = _hex(*(v - 2 if v > 2 else v + 2 for v in kr))   # 和透明色差一点点，肉眼看不出，但能接住鼠标
    if mode == "light":
        return dict(KEY=key, HIT=hit, SHADOW=None, ACC=accent, FG=mix(accent, "#000000", 0.42),
                    SUB=mix(mix(accent, "#000000", 0.2), "#7a7a7a", 0.3), DIM=mix(accent, key, 0.58),
                    TRACK=mix(accent, key, 0.86), PAST=mix(accent, key, 0.7), POOL=hue_shift(accent, 22, 1.1),
                    OK=mix(accent, "#000000", 0.3), WARN="#d9892a", ALARM="#e0281e", ALARM_DIM="#f2a59c",
                    BUBBLE=mix(accent, "#ffffff", 0.93), BUBBLE_LINE=mix(accent, "#ffffff", 0.4))
    acc = mix(accent, "#ffffff", 0.18)
    return dict(KEY=key, HIT=hit, SHADOW=mix(key, "#000000", 0.4), ACC=acc, FG="#f4f1ec", SUB="#c9c4bc",
                DIM="#8f8a84", TRACK=mix(acc, key, 0.78), PAST="#5c5a60", POOL=hue_shift(acc, 22, 1.1),
                OK=mix(acc, "#ffffff", 0.35), WARN="#f2c879", ALARM="#ff7b7b", ALARM_DIM="#a84a4a",
                BUBBLE=mix(acc, key, 0.85), BUBBLE_LINE=mix(acc, key, 0.4))


# ---------------------------------------------------------------- 桌面层
def desktop_host():
    """找到放桌面图标的那个窗口（Progman 或某个 WorkerW）。"""
    found = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        if u32.FindWindowExW(h, None, "SHELLDLL_DefView", None):
            found.append(h)
        return True

    u32.EnumWindows(cb, 0)
    return found[0] if found else u32.FindWindowW("Progman", None)


def exe_command(data_override):
    """开机自启用的命令行。"""
    if getattr(sys, "frozen", False):
        cmd = f'"{sys.executable}"'
    else:
        pyw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
        cmd = f'"{pyw}" "{os.path.abspath(__file__)}"'
    if data_override:
        cmd += f' --data "{os.path.abspath(data_override)}"'
    return cmd


class App:
    def __init__(self, data_override=None):
        self.data_override = data_override
        self.P = core.ensure_data(data_override)
        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("鸣潮挂件")
        self.dpi = self.root.winfo_fpixels("1i") / 96.0
        self.cfg, self.cfg_mtime = {}, 0
        self.set, self.set_mtime = dict(core.DEFAULT_SETTINGS), 0
        self.rows, self.blink, self.scroll = [], False, 0
        self.pop, self.hover_key, self.hover_job, self.win_set = None, None, None, None
        self.avatar_cache = {}
        self.reload()
        self.state = core.load_json(self.P["state"], {})
        self.state.setdefault("done", {})
        self.state.setdefault("alarmed", {})
        self.root.overrideredirect(True)
        self.cv = tk.Canvas(self.root, highlightthickness=0, width=100, height=100)
        self.cv.pack()
        self.apply_look()
        pos = self.state.get("pos") or self.default_pos()
        self.pos = list(pos)
        self.root.geometry(f"+{pos[0]}+{pos[1]}")
        self.root.deiconify()
        self.root.update_idletasks()
        self.hwnd = u32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
        # 不抢前台焦点（WS_EX_NOACTIVATE），也不出现在任务栏（WS_EX_TOOLWINDOW）
        u32.SetWindowLongW(self.hwnd, -20, u32.GetWindowLongW(self.hwnd, -20) | 0x08000000 | 0x80)
        self.embed()
        self.cv.bind("<ButtonPress-1>", self.drag_start)
        self.cv.bind("<B1-Motion>", self.drag_move)
        self.cv.bind("<ButtonRelease-1>", self.drag_end)
        self.cv.bind("<Button-3>", self.menu)
        self.cv.bind("<Motion>", self.hover)
        self.cv.bind("<Leave>", lambda _e: self.root.after(150, self.hover_leave))
        self.root.bind_all("<MouseWheel>", self.wheel)
        self.fetch_q, self.fetching = queue.Queue(), False
        self.tick()
        self.root.after(8000, self.auto_fetch)

    # ------------------------------------------------ 从官网自动更新
    def auto_fetch(self):
        if self.set.get("auto_fetch", True):
            last = float(self.state.get("last_fetch", 0))
            if time.time() - last >= float(self.set.get("fetch_hours", 12)) * 3600:
                self.fetch_now(quiet=True)
        self.root.after(10 * 60 * 1000, self.auto_fetch)

    def fetch_now(self, quiet=False):
        if self.fetching:
            return
        self.fetching = True

        def work():
            try:
                import wuwa_fetch
                r = wuwa_fetch.fetch_and_update(self.P["events"])
            except Exception as ex:
                r = {"ok": False, "error": f"访问官网失败：{ex}"}
            self.fetch_q.put((r, quiet))

        threading.Thread(target=work, daemon=True).start()
        if not quiet:
            self.toast("正在从官网更新…")

    def poll_fetch(self):
        try:
            r, quiet = self.fetch_q.get_nowait()
        except queue.Empty:
            return
        self.fetching = False
        if r.get("ok"):
            self.state["last_fetch"] = time.time()
            self.save_state()
            ch = r.get("changes") or []
            if ch:
                self.toast("官网更新：" + "；".join(ch[:4]) + (f" 等 {len(ch)} 项" if len(ch) > 4 else ""), 9000)
            elif not quiet:
                self.toast(f"已是最新（{r['article']['title']}）")
        elif not quiet:
            self.toast(r.get("error", "更新失败"), 6000)

    def toast(self, msg, ms=4000):
        T, S = self.T, self.S
        t = tk.Toplevel(self.root)
        t.overrideredirect(True)
        t.attributes("-topmost", True)
        t.configure(bg=T["ACC"])
        tk.Label(t, text=msg, bg=T["BUBBLE"], fg=T["FG"], font=self.F(10, "normal", UI_FONT), padx=int(14 * S),
                 pady=int(8 * S), wraplength=int(360 * S), justify="left").pack(padx=1, pady=1)
        t.update_idletasks()
        t.geometry(f"+{self.cv.winfo_rootx()}+{max(0, self.cv.winfo_rooty() - t.winfo_reqheight() - int(6 * S))}")
        t.after(ms, t.destroy)

    # ------------------------------------------------ 配置
    def reload(self):
        changed = False
        for attr, mattr, path in (("cfg", "cfg_mtime", self.P["events"]), ("set", "set_mtime", self.P["settings"])):
            try:
                m = os.path.getmtime(path)
            except OSError:
                m = 0
            if m != getattr(self, mattr):
                setattr(self, mattr, m)
                if attr == "cfg":
                    self.cfg = core.load_json(path, self.cfg or {"items": []})
                else:
                    self.set = core.load_settings(path)
                    changed = True
        return changed

    def save_settings(self):
        core.save_json(self.P["settings"], self.set)
        self.set_mtime = os.path.getmtime(self.P["settings"])

    def save_state(self):
        try:
            core.save_json(self.P["state"], self.state)
        except Exception:
            pass

    def apply_look(self):
        s = self.set
        self.S = self.dpi * max(0.6, min(2.0, float(s.get("scale", 1.0))))
        self.fs = max(0.6, min(2.0, float(s.get("scale", 1.0))))
        self.T = palette(s.get("accent", "#D97757"), s.get("mode", "light"), s.get("wallpaper", "#FEFEFB"))
        self.W = int(440 * self.S)
        self.root.configure(bg=self.T["KEY"])
        self.root.attributes("-transparentcolor", self.T["KEY"])
        self.cv.configure(bg=self.T["KEY"], width=self.W)
        self.avatar = self.load_avatar()

    def F(self, size, weight="normal", fam="Segoe UI"):
        return (fam, max(6, int(round(size * self.fs))), weight)

    def load_avatar(self):
        a = self.set.get("avatar", "")
        if a == "none":
            return None
        path = a if a else os.path.join(HERE, "assets", "avatar.png")
        target = int(118 * self.S)
        key = (path, target)
        if key in self.avatar_cache:
            return self.avatar_cache[key]
        try:
            img = tk.PhotoImage(file=path)
            h = img.height()
            # Tk 只能按整数比例缩放：找一个最接近目标高度的 zoom/subsample 组合
            best = min(((z, sub) for z in range(1, 5) for sub in range(1, 13)),
                       key=lambda zs: abs(h * zs[0] / zs[1] - target))
            if best != (1, 1):
                img = img.zoom(best[0]).subsample(best[1])
        except Exception:
            img = None
        self.avatar_cache[key] = img
        return img

    # ------------------------------------------------ 贴到桌面层
    def embed(self):
        host = u32.FindWindowExW(desktop_host(), None, "SHELLDLL_DefView", None) and desktop_host()
        if host and u32.GetAncestor(self.hwnd, 2) != host:
            u32.SetParent(self.hwnd, host)
            self.move(*self.pos)
        self.root.after(5000 if not host else 30000, self.embed)

    def move(self, x, y):
        u32.SetWindowPos(self.hwnd, 0, int(x), int(y), 0, 0, 0x0001 | 0x0004 | 0x0010)

    def default_pos(self):
        return [int(self.root.winfo_screenwidth() * 0.075), int(self.root.winfo_screenheight() * 0.5)]

    def reset_pos(self):
        self.pos = self.default_pos()
        self.move(*self.pos)
        self.state["pos"] = self.pos
        self.save_state()

    # ------------------------------------------------ 拖动（默认锁定）
    def cursor(self):
        p = wintypes.POINT()
        u32.GetCursorPos(ctypes.byref(p))
        return p.x, p.y

    def locked(self):
        return self.state.get("locked", True)

    def toggle_lock(self):
        self.state["locked"] = not self.locked()
        self.save_state()

    def drag_start(self, e):
        self._off = None
        if not self.locked():
            cx, cy = self.cursor()
            self._off = (cx - self.pos[0], cy - self.pos[1])

    def drag_move(self, e):
        if self.locked() or not getattr(self, "_off", None):
            return
        cx, cy = self.cursor()
        self.pos = [cx - self._off[0], cy - self._off[1]]
        self.move(*self.pos)

    def drag_end(self, e):
        if self.locked() or not getattr(self, "_off", None):
            return
        self.state["pos"] = self.pos
        self.save_state()

    # ------------------------------------------------ 滚轮
    def wheel(self, e):
        if self.win_set is not None and str(e.widget).startswith(str(self.win_set)):
            return
        n = len(self.cfg.get("items", []))
        mx = max(0, n - int(self.set.get("max_rows", 9)))
        new = max(0, min(mx, self.scroll + (-1 if e.delta > 0 else 1)))
        if new != self.scroll:
            self.scroll = new
            self.close_pop()
            self.draw()

    # ------------------------------------------------ 右键菜单
    def row_at(self, y):
        return next((r for r in self.rows if r["y0"] <= y < r["y1"]), None)

    def menu(self, e):
        self.close_pop()
        m = tk.Menu(self.root, tearoff=0)
        row = self.row_at(e.y)
        if row and row["key"]:
            done = row["key"] in self.state["done"]
            m.add_command(label=("取消完成" if done else "标记本期已完成") + f"：{row['name']}",
                          command=lambda: self.toggle_done(row["key"]))
            m.add_separator()
        m.add_command(label="从官网更新活动", command=self.fetch_now)
        m.add_command(label="设置…", command=self.open_settings)
        m.add_command(label="编辑活动数据", command=lambda: os.startfile(self.P["events"]))
        m.add_command(label="打开数据文件夹", command=lambda: os.startfile(self.P["dir"]))
        m.add_separator()
        m.add_command(label="解锁位置（可拖动）" if self.locked() else "锁定位置", command=self.toggle_lock)
        m.add_command(label="重置位置", command=self.reset_pos)
        m.add_separator()
        m.add_command(label="退出", command=self.root.destroy)
        m.tk_popup(e.x_root, e.y_root)

    def toggle_done(self, key):
        if key in self.state["done"]:
            del self.state["done"][key]
        else:
            self.state["done"][key] = 1
        self.save_state()
        self.draw()

    # ------------------------------------------------ 设置窗口
    def autostart_on(self):
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
                winreg.QueryValueEx(k, core.APP_NAME)
                return True
        except OSError:
            return False

    def set_autostart(self, on):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
            if on:
                winreg.SetValueEx(k, core.APP_NAME, 0, winreg.REG_SZ, exe_command(self.data_override))
            else:
                try:
                    winreg.DeleteValue(k, core.APP_NAME)
                except OSError:
                    pass

    def open_settings(self):
        if self.win_set is not None and self.win_set.winfo_exists():
            self.win_set.lift()
            return
        T = self.T
        bg, fg = "#fbf8f5", "#3a2a26"
        w = tk.Toplevel(self.root)
        self.win_set = w
        w.title("鸣潮挂件 · 设置")
        w.configure(bg=bg)
        w.resizable(False, False)
        w.attributes("-topmost", True)
        try:
            w.iconbitmap(os.path.join(HERE, "assets", "icon.ico"))
        except Exception:
            pass
        pad = int(14 * self.dpi)
        font, bold = (UI_FONT, 10), (UI_FONT, 10, "bold")
        body = tk.Frame(w, bg=bg, padx=pad, pady=pad)
        body.pack(fill="both")

        def section(text):
            tk.Label(body, text=text, bg=bg, fg=T["ACC"] if self.set["mode"] == "light" else "#b05a3c",
                     font=bold, anchor="w").pack(fill="x", pady=(10, 4))

        def changed():
            self.save_settings()
            self.apply_look()
            self.draw()

        # 主题色
        section("主题色")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x")
        cur = tk.StringVar(value=self.set["accent"].upper())

        def pick(c):
            self.set["accent"] = c
            cur.set(c.upper())
            changed()
            refresh_swatches()

        sw = []
        for name, c in core.ACCENT_PRESETS:
            b = tk.Canvas(row, width=int(28 * self.dpi), height=int(28 * self.dpi), bg=bg, highlightthickness=0,
                          cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda _e, c=c: pick(c))
            sw.append((b, c, name))

        def refresh_swatches():
            r = int(12 * self.dpi)
            for b, c, name in sw:
                b.delete("all")
                m = int(14 * self.dpi)
                if c.upper() == self.set["accent"].upper():
                    b.create_oval(m - r - 2, m - r - 2, m + r + 2, m + r + 2, outline=fg, width=2)
                b.create_oval(m - r + 2, m - r + 2, m + r - 2, m + r - 2, fill=c, outline="")

        refresh_swatches()

        def custom():
            c = colorchooser.askcolor(color=self.set["accent"], parent=w, title="自定义主题色")[1]
            if c:
                pick(c)

        tk.Button(row, text="自定义…", command=custom, font=font, relief="groove", bg=bg, fg=fg).pack(side="left", padx=8)
        tk.Label(row, textvariable=cur, bg=bg, fg="#8a7a74", font=(UI_FONT, 9)).pack(side="left")

        # 壁纸
        section("壁纸")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x")
        mode = tk.StringVar(value=self.set["mode"])

        def set_mode():
            self.set["mode"] = mode.get()
            if mode.get() == "dark" and sum(_rgb(self.set["wallpaper"])) > 400:
                self.set["wallpaper"] = "#0B0B10"
            if mode.get() == "light" and sum(_rgb(self.set["wallpaper"])) < 120:
                self.set["wallpaper"] = "#FEFEFB"
            changed()

        for v, t in (("light", "浅色壁纸"), ("dark", "深色壁纸")):
            tk.Radiobutton(row, text=t, value=v, variable=mode, command=set_mode, bg=bg, fg=fg, font=font,
                           activebackground=bg, selectcolor=bg).pack(side="left", padx=(0, 10))

        def pick_wall():
            c = colorchooser.askcolor(color=self.set["wallpaper"], parent=w, title="挂件所在位置的壁纸底色")[1]
            if c:
                self.set["wallpaper"] = c
                changed()

        tk.Button(row, text="壁纸底色…", command=pick_wall, font=font, relief="groove", bg=bg, fg=fg).pack(side="left")
        tk.Label(body, text="底色越接近挂件所在位置的壁纸颜色，文字边缘越干净。", bg=bg, fg="#8a7a74",
                 font=(UI_FONT, 8), anchor="w").pack(fill="x")

        # 外观
        section("外观")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x")
        tk.Label(row, text="缩放", bg=bg, fg=fg, font=font).pack(side="left")
        sc = tk.Scale(row, from_=70, to=160, resolution=10, orient="horizontal", length=int(160 * self.dpi),
                      bg=bg, fg=fg, highlightthickness=0, troughcolor="#eadfd8", showvalue=True, font=(UI_FONT, 8))
        sc.set(int(round(float(self.set["scale"]) * 100)))
        sc.pack(side="left", padx=6)
        sc.bind("<ButtonRelease-1>", lambda _e: (self.set.__setitem__("scale", sc.get() / 100), changed()))
        tk.Label(row, text="%", bg=bg, fg=fg, font=font).pack(side="left")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text="一屏显示", bg=bg, fg=fg, font=font).pack(side="left")
        rows_v = tk.IntVar(value=int(self.set["max_rows"]))
        tk.Spinbox(row, from_=3, to=30, width=4, textvariable=rows_v, font=font,
                   command=lambda: (self.set.__setitem__("max_rows", rows_v.get()), changed())).pack(side="left", padx=6)
        tk.Label(row, text="行（多了用滚轮翻）", bg=bg, fg=fg, font=font).pack(side="left")

        def check(text, key, parent=None):
            v = tk.BooleanVar(value=bool(self.set.get(key)))
            tk.Checkbutton(parent or body, text=text, variable=v, bg=bg, fg=fg, font=font, activebackground=bg,
                           selectcolor=bg, anchor="w",
                           command=lambda: (self.set.__setitem__(key, v.get()), changed())).pack(
                side="left" if parent else None, fill=None if parent else "x", anchor="w")

        check("显示时钟和日期", "show_clock")

        # 提醒
        section("到期提醒")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x")
        check("头像对话框提醒", "remind", row)
        tk.Label(row, text="  剩", bg=bg, fg=fg, font=font).pack(side="left")
        days_v = tk.IntVar(value=int(self.set["remind_days"]))
        tk.Spinbox(row, from_=1, to=30, width=3, textvariable=days_v, font=font,
                   command=lambda: (self.set.__setitem__("remind_days", days_v.get()), changed())).pack(side="left", padx=4)
        tk.Label(row, text="天内提醒", bg=bg, fg=fg, font=font).pack(side="left")
        check("变红报警时响一声", "sound")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x", pady=(4, 0))
        tk.Label(row, text="头像", bg=bg, fg=fg, font=font).pack(side="left")

        def av(v):
            self.set["avatar"] = v
            changed()

        def av_pick():
            f = filedialog.askopenfilename(parent=w, title="选择头像（PNG / GIF，透明背景效果最好）",
                                           filetypes=[("图片", "*.png *.gif")])
            if f:
                av(f)

        for t, cmd in (("选择图片…", av_pick), ("恢复默认", lambda: av("")), ("不显示", lambda: av("none"))):
            tk.Button(row, text=t, command=cmd, font=font, relief="groove", bg=bg, fg=fg).pack(side="left", padx=4)

        # 数据
        section("活动数据")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x")
        check("自动从官网公告更新，每", "auto_fetch", row)
        hrs_v = tk.IntVar(value=int(self.set.get("fetch_hours", 12)))
        tk.Spinbox(row, from_=1, to=168, width=4, textvariable=hrs_v, font=font,
                   command=lambda: (self.set.__setitem__("fetch_hours", hrs_v.get()), changed())).pack(side="left", padx=4)
        tk.Label(row, text="小时", bg=bg, fg=fg, font=font).pack(side="left")
        tk.Button(row, text="立即更新", command=self.fetch_now, font=font, relief="groove", bg=bg, fg=fg).pack(side="left", padx=8)
        tk.Label(body, text="自动更新版本、活动时间和卡池；星声奖励公告里没有，可以自己填或交给 AI。", bg=bg,
                 fg="#8a7a74", font=(UI_FONT, 8), anchor="w").pack(fill="x")

        # 系统
        section("系统")
        auto = tk.BooleanVar(value=self.autostart_on())
        tk.Checkbutton(body, text="开机自动启动", variable=auto, bg=bg, fg=fg, font=font, activebackground=bg,
                       selectcolor=bg, anchor="w", command=lambda: self.set_autostart(auto.get())).pack(fill="x")
        row = tk.Frame(body, bg=bg)
        row.pack(fill="x", pady=(6, 0))
        for t, cmd in (("编辑活动数据", lambda: os.startfile(self.P["events"])),
                       ("打开数据文件夹", lambda: os.startfile(self.P["dir"])),
                       ("恢复默认设置", lambda: self.reset_settings(w))):
            tk.Button(row, text=t, command=cmd, font=font, relief="groove", bg=bg, fg=fg).pack(side="left", padx=(0, 6))
        tk.Label(body, text=f"鸣潮桌面挂件 v{core.VERSION}　·　数据：{self.P['dir']}", bg=bg, fg="#a09088",
                 font=(UI_FONT, 8), anchor="w").pack(fill="x", pady=(12, 0))
        w.update_idletasks()
        x = min(self.cv.winfo_rootx() + self.W + 10, self.root.winfo_screenwidth() - w.winfo_reqwidth() - 10)
        y = max(0, min(self.cv.winfo_rooty(), self.root.winfo_screenheight() - w.winfo_reqheight() - 60))
        w.geometry(f"+{x}+{y}")
        w.protocol("WM_DELETE_WINDOW", lambda: (w.destroy(), setattr(self, "win_set", None)))

    def reset_settings(self, w):
        self.set = dict(core.DEFAULT_SETTINGS)
        self.save_settings()
        self.apply_look()
        self.draw()
        w.destroy()
        self.win_set = None
        self.open_settings()

    # ------------------------------------------------ 悬停详情
    def hover(self, e):
        row = self.row_at(e.y)
        k = id(row["item"]) if row else None
        if k == self.hover_key:
            return
        self.hover_key = k
        self.close_pop()
        if row:
            self.hover_job = self.root.after(250, lambda: self.detail(row))

    def hover_leave(self):
        x, y = self.cursor()
        rx, ry = self.cv.winfo_rootx(), self.cv.winfo_rooty()
        if not (rx <= x < rx + self.cv.winfo_width() and ry <= y < ry + self.cv.winfo_height()):
            self.hover_key = None
            self.close_pop()

    def close_pop(self):
        if self.hover_job:
            self.root.after_cancel(self.hover_job)
            self.hover_job = None
        if self.pop is not None:
            try:
                self.pop.destroy()
            except Exception:
                pass
            self.pop = None

    def detail(self, row):
        self.hover_job = None
        it, T, S = row["item"], self.T, self.S
        bg = T["BUBBLE"]
        pool = it.get("kind") == "pool"
        p = tk.Toplevel(self.root)
        self.pop = p
        p.overrideredirect(True)
        p.attributes("-topmost", True)
        p.configure(bg=T["POOL"] if pool else T["ACC"])
        box = tk.Frame(p, bg=bg, padx=int(16 * S), pady=int(12 * S))
        box.pack(padx=max(1, round(S)), pady=max(1, round(S)))
        tk.Label(box, text=it.get("name", "?"), bg=bg, fg=T["ACC"], font=self.F(13, "bold", UI_FONT),
                 anchor="w").pack(fill="x")
        c = core.cycle(it, core.now())
        if c:
            s, en = (d.astimezone() for d in c)
            when = f"{s:%m/%d %H:%M} ～ {en:%m/%d %H:%M}（本地时间）"
        else:
            when = "时间未设置"
        tk.Label(box, text=when, bg=bg, fg=T["SUB"], font=self.F(9, "normal", UI_FONT), anchor="w").pack(fill="x", pady=(2, 8))
        tk.Label(box, text="UP / 内容" if pool else "奖励", bg=bg, fg=T["FG"], font=self.F(10, "bold", UI_FONT),
                 anchor="w").pack(fill="x")
        rewards = it.get("rewards") or []
        for r in rewards or ["还没填"]:
            tk.Label(box, text=f"・{r}", bg=bg, fg=T["FG"] if rewards else T["DIM"], font=self.F(10, "normal", UI_FONT),
                     anchor="w", justify="left", wraplength=int(320 * S)).pack(fill="x")
        if it.get("note"):
            tk.Label(box, text=it["note"], bg=bg, fg=T["SUB"], font=self.F(9, "normal", UI_FONT),
                     anchor="w", justify="left", wraplength=int(320 * S)).pack(fill="x", pady=(8, 0))
        p.update_idletasks()
        x = self.cv.winfo_rootx() + self.W + int(8 * S)
        if x + p.winfo_reqwidth() > self.root.winfo_screenwidth():
            x = self.cv.winfo_rootx() - p.winfo_reqwidth() - int(8 * S)
        y = self.cv.winfo_rooty() + int(row["y0"]) - int(10 * S)
        y = max(0, min(y, self.root.winfo_screenheight() - p.winfo_reqheight() - int(48 * S)))
        p.geometry(f"+{x}+{y}")
        p.after(30000, lambda: p.winfo_exists() and self.close_pop())

    # ------------------------------------------------ 绘制
    def text(self, x, y, s, font, fill, anchor="w", **kw):
        if self.T["SHADOW"]:
            o = max(1, round(self.S))
            self.cv.create_text(x + o, y + o, text=s, font=font, fill=self.T["SHADOW"], anchor=anchor, **kw)
        return self.cv.create_text(x, y, text=s, font=font, fill=fill, anchor=anchor, **kw)

    def draw(self):
        S, W, cv, T, F = self.S, self.W, self.cv, self.T, self.F
        FG, SUB, DIM, TRACK, ACC = T["FG"], T["SUB"], T["DIM"], T["TRACK"], T["ACC"]
        COL = {"ok": T["OK"], "upcoming": SUB, "warn": T["WARN"], "alarm": T["ALARM"],
               "done": DIM, "ended": DIM, "unset": DIM}
        t = core.now()
        done = self.state["done"]
        cv.delete("all")
        cv.create_rectangle(0, 0, W, int(cv.cget("height")), fill=T["HIT"], outline="")
        SB = int(10 * S)
        R = W - SB - int(4 * S)
        L = int(4 * S)
        y = 4 * S
        if self.set.get("show_clock", True):
            cid = cv.create_text(L, 52 * S, text=t.strftime("%H:%M"), font=F(46, "normal", CLOCK_FONT), fill=ACC, anchor="w")
            dx = cv.bbox(cid)[2] + int(18 * S)
            self.text(dx, 40 * S, f"{t.month}月{t.day}日", F(17, "normal", HAND_FONT), FG, "w")
            self.text(dx, 68 * S, f"{WEEK[t.weekday()]}曜日  ·  {t.year}", F(11, "normal", HAND_FONT), SUB, "w")
            y = 104 * S
        else:
            y = 14 * S

        # ---- 版本主轴 ----
        name_x, bar_x0, bar_x1 = L, int(150 * S), R - int(122 * S)
        ver = self.cfg.get("version") or {}
        try:
            a0, a1 = core.parse_time(ver["start"]), core.parse_time(ver["end"])
            has_ver = a1 > a0
        except Exception:
            has_ver = False
        if not has_ver:
            a0 = t - timedelta(days=1)
            a1 = a0 + timedelta(days=21)
        span = a1 - a0

        def X(d):
            return bar_x0 + (bar_x1 - bar_x0) * max(0.0, min(1.0, (d - a0) / span))

        cv.create_line(L, y, L + 36 * S, y, fill=ACC, width=max(2, round(2 * S)))
        title = f"Ver.{ver['name']}" if has_ver and ver.get("name") else "W U T H E R I N G   W A V E S"
        tid = self.text(L + 46 * S, y, title, F(11 if has_ver else 8, "normal", CLOCK_FONT if has_ver else "Segoe UI"), ACC, "w")
        if has_ver and ver.get("title"):
            self.text(cv.bbox(tid)[2] + int(8 * S), y + 1 * S, f"「{ver['title']}」", F(10, "normal", UI_FONT), FG, "w")
        if has_ver:
            lv = a1 - t
            self.text(R, y, ("版本剩余 " + core.fmt_left(lv)) if lv.total_seconds() > 0 else "版本已结束",
                      F(9, "normal", UI_FONT), SUB, "e")
        ay = y + 22 * S
        cv.create_line(bar_x0, ay, bar_x1, ay, fill=DIM, width=max(1, round(S)))
        ticks = [a0, a1]
        d = a0.astimezone()
        d = (d + timedelta(days=(7 - d.weekday()) % 7 or 7)).replace(hour=0, minute=0, second=0, microsecond=0)
        while d < a1:
            if (d - a0) > timedelta(days=2) and (a1 - d) > timedelta(days=2):
                ticks.append(d)
            d += timedelta(days=7)
        labeled = [X(a0), X(a1)]
        for d in ticks:
            x = X(d)
            big = d in (a0, a1)
            cv.create_line(x, ay - (4 if big else 2) * S, x, ay + (4 if big else 2) * S, fill=ACC if big else DIM,
                           width=max(1, round(S)))
            if not big and min(abs(x - lx) for lx in labeled) < 30 * S:
                continue
            if not big:
                labeled.append(x)
            lt = d.astimezone()
            self.text(x, ay - 9 * S, f"{lt.month}/{lt.day}", F(7, "normal", "Segoe UI"), ACC if big else DIM,
                      "w" if d == a0 else ("e" if d == a1 else "center"))
        self.text(name_x, ay, "活动 / 卡池", F(8, "normal", UI_FONT), DIM, "w")

        # ---- 活动行 ----
        items = core.sort_items(self.cfg.get("items", []), t, done)
        vis = int(self.set.get("max_rows", 9))
        self.scroll = max(0, min(self.scroll, max(0, len(items) - vis)))
        shown = items[self.scroll:self.scroll + vis]
        top, rh, bw = ay + 8 * S, 26 * S, max(3, int(5 * S))
        self.rows = []
        sound, expiring = False, []
        rdays = timedelta(days=float(self.set.get("remind_days", 7)))
        for it in items:
            c = core.cycle(it, t)
            if not c or not (c[0] <= t < c[1]):
                continue
            k = core.item_key(it, c[1])
            if k in done:
                continue
            if it.get("type") != "weekly" and not it.get("no_remind") and c[1] - t <= rdays:
                expiring.append((it, c[1] - t))
            if c[1] - t <= timedelta(hours=float(it.get("alarm_h", 24))) and k not in self.state["alarmed"]:
                self.state["alarmed"][k] = 1
                sound = True
        for i, it in enumerate(shown):
            y0 = top + i * rh
            yc = y0 + rh / 2
            name = it.get("name", it.get("id", "?"))
            pool = it.get("kind") == "pool"
            st, left_txt = core.status_of(it, t, done)
            c = core.cycle(it, t)
            cv.create_line(bar_x0, yc, bar_x1, yc, fill=TRACK, width=bw, capstyle="round")
            key = core.item_key(it, c[1]) if c else None
            if c:
                s, e = c
                bx0, bx1, px = X(s), X(e), X(t)
                col = T["POOL"] if (pool and st in ("ok", "upcoming")) else COL[st]
                if st == "alarm" and self.blink:
                    col = T["ALARM_DIM"]
                if bx1 > px:
                    cv.create_line(max(bx0, px), yc, bx1, yc, fill=col, width=bw, capstyle="round")
                if px > bx0:
                    cv.create_line(bx0, yc, min(px, bx1), yc, fill=T["PAST"], width=bw, capstyle="round")
                if e > a1:
                    cv.create_text(bar_x1 + 5 * S, yc, text="›", font=F(10, "bold"), fill=DIM, anchor="w")
            if st in ("done", "ended", "unset"):
                ncol = DIM
            elif st == "alarm":
                ncol = T["ALARM"]
            else:
                ncol = T["POOL"] if pool else FG
            self.text(name_x, yc, ("✦ " if pool else "") + name, F(10, "normal", UI_FONT), ncol, "w")
            self.text(R, yc, left_txt, F(10, "bold" if st == "alarm" else "normal", UI_FONT),
                      SUB if st in ("ok", "upcoming") else COL[st], "e")
            self.rows.append({"y0": y0, "y1": y0 + rh, "key": key, "name": name, "item": it})
        rows_h = rh * max(1, len(shown))
        if not shown:
            self.text(name_x, top + rh / 2, "还没有活动数据：右键 → 编辑活动数据", F(10, "normal", UI_FONT), DIM, "w")
        nx = X(t)
        cv.create_line(nx, ay - 3 * S, nx, top + rows_h - 2 * S, fill=ACC, width=max(1, round(1.5 * S)))
        if len(items) > vis:
            sx = W - SB / 2
            lw = max(2, int(3 * S))
            cv.create_line(sx, top + 3 * S, sx, top + rows_h - 3 * S, fill=TRACK, width=lw, capstyle="round")
            th = max(rows_h * vis / len(items), 18 * S)
            ty = top + 3 * S + (rows_h - 6 * S - th) * self.scroll / (len(items) - vis)
            cv.create_line(sx, ty, sx, ty + th, fill=ACC, width=lw, capstyle="round")
            if self.scroll + vis < len(items):
                self.text(R, top + rows_h + 6 * S, f"滚轮查看更多（还有 {len(items) - vis - self.scroll} 项）",
                          F(7, "normal", UI_FONT), DIM, "e")
        h = top + rows_h + 14 * S

        # ---- 到期提醒 ----
        if expiring and self.set.get("remind", True):
            expiring.sort(key=lambda x: x[1])
            lines = self.set.get("remind_lines") or core.DEFAULT_SETTINGS["remind_lines"]
            k = int(time.time() // 6)
            it, left = expiring[k % len(expiring)]
            try:
                line = lines[(k // len(expiring)) % len(lines)].format(n=it.get("name", "?"), l=core.fmt_left(left))
            except Exception:
                line = f"「{it.get('name', '?')}」只剩 {core.fmt_left(left)} 了"
            if len(expiring) > 1:
                line += f"\n（{int(rdays.days)} 天内到期：{len(expiring)} 项）"
            av = self.avatar
            ih = av.height() if av else int(70 * S)
            iw = av.width() if av else 0
            by = h + 4 * S
            if av:
                cv.create_image(R + SB, by + ih, image=av, anchor="se")
            bx0, bx1 = L + 6 * S, R + SB - iw - (10 * S if av else 0)
            tid = cv.create_text(bx0 + 14 * S, 0, text=line, font=F(10, "normal", UI_FONT), fill=FG, anchor="nw",
                                 width=bx1 - bx0 - 28 * S)
            th = cv.bbox(tid)[3] - cv.bbox(tid)[1]
            bh = th + 22 * S
            byc = by + ih * 0.45
            b0, b1 = byc - bh / 2, byc + bh / 2
            r = 10 * S
            pts = [bx0 + r, b0, bx1 - r, b0, bx1, b0, bx1, b0 + r]
            if av:
                pts += [bx1, byc - 6 * S, bx1 + 12 * S, byc, bx1, byc + 6 * S]
            pts += [bx1, b1 - r, bx1, b1, bx1 - r, b1, bx0 + r, b1, bx0, b1, bx0, b1 - r, bx0, b0 + r, bx0, b0]
            cv.create_polygon(pts, smooth=True, fill=T["BUBBLE"], outline=T["BUBBLE_LINE"], width=max(1, round(1.2 * S)))
            cv.coords(tid, bx0 + 14 * S, b0 + 11 * S)
            cv.tag_raise(tid)
            h = max(by + ih, b1) + 6 * S
        h = int(h)
        if int(cv.cget("height")) != h:
            cv.configure(height=h)
        if sound:
            self.save_state()
            if self.set.get("sound", True):
                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)

    def tick(self):
        self.poll_fetch()
        if self.reload():
            self.apply_look()
        self.blink = not self.blink
        try:
            self.draw()
        except Exception as ex:   # 数据写坏了也别崩，显示错误提示
            self.cv.delete("all")
            self.cv.create_rectangle(0, 0, self.W, 60, fill=self.T["HIT"], outline="")
            self.cv.create_text(8, 30, text=f"数据有误：{ex}", anchor="w", fill=self.T["ALARM"], font=self.F(9, "normal", UI_FONT))
        self.root.after(1000, self.tick)


def single_instance(data_dir):
    """同一个数据目录只允许开一个挂件。"""
    name = "Local\\WuWaWidget_" + "".join(ch for ch in os.path.abspath(data_dir).lower() if ch.isalnum())[-60:]
    h = ctypes.windll.kernel32.CreateMutexW(None, False, name)
    return h and ctypes.windll.kernel32.GetLastError() != 183   # ERROR_ALREADY_EXISTS


def main():
    d, _ = core.parse_data_arg(sys.argv[1:])
    if not single_instance(core.data_dir(d)):
        return
    App(d).root.mainloop()


if __name__ == "__main__":
    main()
