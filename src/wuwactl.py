"""wuwactl —— 鸣潮桌面挂件的命令行接口（给 AI 助手和脚本用）。

所有修改都会：校验数据 → 备份为 events.bak.json → 原子写入。挂件每秒检查文件变化，改完自动刷新。
输出默认是 JSON（加 --text 变成人能读的表格）。退出码：0 成功，1 参数/数据错误，2 校验失败。

示例：
  wuwactl list                         列出全部条目（含当前状态、剩余时间）
  wuwactl list --expiring 7            只列 7 天内结束的
  wuwactl get sola2                    看一条
  wuwactl upsert --json "{...}"        新增或按 id 覆盖一条（也可 --file item.json，或从标准输入读）
  wuwactl patch sola2 --json "{\"rewards\": [\"1200 星声\"]}"   只改部分字段
  wuwactl remove lahailuo              删除一条
  wuwactl prune --days 3               删除已结束超过 3 天的一次性活动
  wuwactl set-version --name 3.9 --title "xxx" --start 2026-12-22T11:00+08:00 --end 2027-02-01T04:00+08:00
  wuwactl done sola2 / undone sola2    标记 / 取消「本期已完成」
  wuwactl fetch [--dry-run]            从官网「版本内容说明」自动更新版本、活动、卡池（不覆盖已填的奖励）
  wuwactl validate                     校验 events.json
  wuwactl settings                     看设置；wuwactl settings accent "#D97757" 改设置
  wuwactl paths                        数据文件在哪
  wuwactl schema                       打印数据格式说明
全局参数：--data <目录> 指定数据目录（默认 %APPDATA%\\WuWaWidget，或环境变量 WUWA_WIDGET_DATA）
"""
import json
import sys
from datetime import timedelta

import wuwa_core as core

SCHEMA = {
    "events.json": {
        "version": {"name": "版本号，如 3.8", "title": "版本名", "start": "开服时间 ISO", "end": "结束时间 ISO"},
        "items[]": {
            "id": "唯一 id（英文/数字）",
            "name": "显示名",
            "type": "once=一次性活动/卡池 | weekly=每周重置 | periodic=固定周期（深塔、海墟等）",
            "start / end": "type=once 时必填，ISO 时间；不写时区按 +08:00（国服服务器时间）",
            "weekday / time / tz": "type=weekly：周几(0=周一) / 'HH:MM' / '+08:00'",
            "anchor / period_days": "type=periodic：任意一次刷新时刻 / 周期天数",
            "kind": "可选，'pool' 表示卡池（橙色 ✦ 显示）",
            "rewards": "字符串数组，显示在悬停详情里（建议只写星声，如 '400 星声'）",
            "note": "备注，显示在悬停详情里",
            "warn_h / alarm_h": "剩余多少小时变黄 / 变红并响一声（默认 72 / 24）",
            "no_remind": "true = 不参与头像气泡提醒",
        },
    },
    "settings.json": {k: v for k, v in core.DEFAULT_SETTINGS.items()},
}


def out(obj, text=False):
    if text and isinstance(obj, list):
        for r in obj:
            print(f"{r.get('id', ''):<14}{r.get('status', ''):<9}{r.get('left', ''):<14}{r.get('name', '')}")
        return
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def fail(msg, code=1):
    print(json.dumps({"ok": False, "error": msg}, ensure_ascii=False), file=sys.stderr)
    sys.exit(code)


def read_payload(args):
    if "--json" in args:
        return json.loads(args[args.index("--json") + 1])
    if "--file" in args:
        with open(args[args.index("--file") + 1], encoding="utf-8-sig") as f:
            return json.load(f)
    if not sys.stdin.isatty():
        return json.load(sys.stdin)
    fail("需要 --json '<对象>' 或 --file <路径>，或从标准输入传 JSON")


def opt(args, name, default=None):
    return args[args.index(name) + 1] if name in args else default


def write_events(P, data):
    errs = core.validate_events(data)
    if errs:
        fail({"validation": errs}, 2)
    core.save_json(P["events"], data, backup=True)


def describe(it, t, done):
    st, left = core.status_of(it, t, done)
    c = core.cycle(it, t)
    d = {"id": it.get("id"), "name": it.get("name"), "status": st, "left": left}
    if c:
        d["start"], d["end"] = c[0].isoformat(), c[1].isoformat()
    for k in ("kind", "rewards", "note"):
        if it.get(k):
            d[k] = it[k]
    return d


def main(argv):
    ddir, args = core.parse_data_arg(argv)
    text = "--text" in args
    args = [a for a in args if a != "--text"]
    if not args or args[0] in ("-h", "--help", "help"):
        print(__doc__)
        return
    P = core.ensure_data(ddir)
    data = core.load_json(P["events"], {"items": []})
    state = core.load_json(P["state"], {})
    done = state.get("done", {})
    t = core.now()
    cmd, rest = args[0], args[1:]
    items = data.setdefault("items", [])
    find = lambda i: next((x for x in items if x.get("id") == i), None)

    if cmd == "paths":
        out(P)
    elif cmd == "schema":
        out(SCHEMA)
    elif cmd == "validate":
        errs = core.validate_events(data)
        out({"ok": not errs, "errors": errs})
        sys.exit(0 if not errs else 2)
    elif cmd == "list":
        rows = [describe(it, t, done) for it in core.sort_items(items, t, done)]
        if "--expiring" in rest:
            lim = timedelta(days=float(opt(rest, "--expiring")))
            rows = [r for r in rows if r["status"] in ("ok", "warn", "alarm") and "end" in r
                    and core.parse_time(r["end"]) - t <= lim]
        if data.get("version") and not text:
            out({"version": data["version"], "now": t.isoformat(), "items": rows})
        else:
            out(rows, text)
    elif cmd == "get":
        it = find(rest[0]) if rest else None
        if not it:
            fail(f"没有 id={rest[0] if rest else ''} 的条目")
        out({"raw": it, "status": describe(it, t, done)})
    elif cmd == "upsert":
        new = read_payload(rest)
        new_list = new if isinstance(new, list) else [new]
        for n in new_list:
            old = find(n.get("id"))
            if old:
                items[items.index(old)] = n
            else:
                items.append(n)
        write_events(P, data)
        out({"ok": True, "upserted": [n.get("id") for n in new_list]})
    elif cmd == "patch":
        it = find(rest[0]) if rest else None
        if not it:
            fail(f"没有 id={rest[0] if rest else ''} 的条目")
        it.update(read_payload(rest[1:]))
        write_events(P, data)
        out({"ok": True, "patched": it})
    elif cmd == "remove":
        ids = set(rest)
        before = len(items)
        data["items"] = [x for x in items if x.get("id") not in ids]
        write_events(P, data)
        out({"ok": True, "removed": before - len(data["items"])})
    elif cmd == "prune":
        days = float(opt(rest, "--days", 3))
        keep, gone = [], []
        for it in items:
            c = core.cycle(it, t)
            if it.get("type") == "once" and c and t - c[1] > timedelta(days=days):
                gone.append(it.get("id"))
            else:
                keep.append(it)
        data["items"] = keep
        write_events(P, data)
        out({"ok": True, "removed": gone})
    elif cmd == "set-version":
        v = data.get("version") or {}
        for k in ("name", "title", "start", "end"):
            if f"--{k}" in rest:
                v[k] = opt(rest, f"--{k}")
        data["version"] = v
        write_events(P, data)
        out({"ok": True, "version": v})
    elif cmd in ("done", "undone"):
        it = find(rest[0]) if rest else None
        c = core.cycle(it, t) if it else None
        if not c:
            fail("找不到这个条目，或者它没有设置时间")
        k = core.item_key(it, c[1])
        state.setdefault("done", {})
        if cmd == "done":
            state["done"][k] = 1
        else:
            state["done"].pop(k, None)
        core.save_json(P["state"], state)
        out({"ok": True, cmd: k})
    elif cmd == "fetch":
        import wuwa_fetch
        try:
            r = wuwa_fetch.fetch_and_update(P["events"], dry_run="--dry-run" in rest)
        except Exception as ex:
            fail(f"访问官网失败：{ex}")
        out(r)
        if not r.get("ok"):
            sys.exit(2)
    elif cmd == "settings":
        s = core.load_settings(P["settings"])
        if len(rest) >= 2:
            key, val = rest[0], rest[1]
            if key not in core.DEFAULT_SETTINGS:
                fail(f"未知设置项 {key}，可用：{', '.join(core.DEFAULT_SETTINGS)}")
            try:
                val = json.loads(val)
            except Exception:
                pass
            s[key] = val
            core.save_json(P["settings"], s)
        out(s)
    else:
        fail(f"未知命令 {cmd}，运行 wuwactl --help 查看用法")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
