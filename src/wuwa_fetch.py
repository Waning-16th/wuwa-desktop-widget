"""从鸣潮国服官网公告自动更新活动数据（不需要 AI）。

官网有公开的 JSON 接口，「X.X 版本内容说明」文章是规整的文字：
    [活动名]活动类型
    活动介绍……
    ✦活动时间：2026年12月3日10:00 ~ 2026年12月17日03:59（服务器时间）
这里把它解析成 events.json 的条目，并且：
- 已有条目按名字合并：只更新时间，用户或 AI 填的 rewards / note 保留；
- 版本主轴：开服时间取「更新维护时间」的结束时刻，结束时间取「将于 X.X 版本结束时关闭」那一节；
- 卡池：文字里只有卡池名，没有时间（时间表是图片）。上半卡池按「版本开服 ~ 版本中段第一个 10:00 开启的活动」推算，
  并在备注里注明「推算」；下半卡池阵容公告里没有，只放一个占位。
星声数量公告里也没有，留给用户 / AI 补（rewards 字段不会被覆盖）。
只用标准库。
"""
import hashlib
import html
import json
import re
import time
import urllib.request
from datetime import datetime, timedelta, timezone

import wuwa_core as core

BASE = "https://media-cdn-mingchao.kurogame.com/akiwebsite/website2.0/json/G152/zh"
MENU = BASE + "/ArticleMenu.json"
ARTICLE = BASE + "/article/{}.json"
CST = timezone(timedelta(hours=8))
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) WuWaDesktopWidget"}


def get_json(url, timeout=15, tries=3):
    err = None
    for k in range(tries):          # 官网 CDN 偶尔超时，重试几次
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8-sig"))
        except Exception as ex:
            err = ex
            time.sleep(2 * (k + 1))
    raise err


def walk_articles(x):
    if isinstance(x, dict):
        if "articleTitle" in x and "articleId" in x:
            yield x
        for v in x.values():
            yield from walk_articles(v)
    elif isinstance(x, list):
        for v in x:
            yield from walk_articles(v)


def article_text(aid):
    d = get_json(ARTICLE.format(aid))
    s = d.get("articleContent") or ""
    t = html.unescape(re.sub(r"<[^>]+>", "\n", s))
    return [l.strip() for l in t.split("\n") if l.strip()]


T_RE = r"(\d{4})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2}):(\d{2})"


def parse_t(m):
    y, mo, d, h, mi = (int(x) for x in m)
    return datetime(y, mo, d, h, mi, tzinfo=CST)


def norm(name):
    """比较名字时去掉括号里的补充说明和空白：「昔梦赠礼（七日签到）」== 「昔梦赠礼」。"""
    return re.sub(r"[（(].*?[)）]|\s", "", name or "")


def slug(name):
    return "o_" + hashlib.md5(name.encode("utf-8")).hexdigest()[:8]


def parse_version_article(title, lines):
    """解析一篇「版本内容说明」。返回 {version, items, pools}。"""
    out = {"version": {}, "items": [], "pool_names": []}
    m = re.search(r"「(.+?)」\s*(\d+\.\d+)\s*版本", title)
    if m:
        out["version"]["title"], out["version"]["name"] = m.group(1), m.group(2)
    text = "\n".join(lines)
    # 开服：更新维护时间 A ~ B，取 B
    m = re.search(r"更新维护时间[：:]?\s*\n?\s*" + T_RE + r"\s*[~～-]\s*" + T_RE, text)
    start = parse_t(m.groups()[5:10]) if m else None
    if start:
        out["version"]["start"] = start.isoformat()
    # 版本结束：「预定将于X.X版本结束时关闭」那一节里的时间
    m = re.search(r"版本结束时关闭[\s\S]{0,300}?" + T_RE, text)
    if m:
        out["version"]["end"] = parse_t(m.groups()[-5:]).isoformat()
    # 活动：往上找最近的 [名称]类型 行
    for i, l in enumerate(lines):
        mm = re.match(r"✦(活动时间|开放时间)[：:]\s*(.+)", l)
        if not mm or "永久" in mm.group(2):
            continue
        span = mm.group(2)
        ts = re.findall(T_RE, span)
        if not ts:
            continue
        end = parse_t(ts[-1])
        if len(ts) >= 2:
            st = parse_t(ts[0])
        elif "版本更新后" in span and start:
            st = start
        else:
            continue
        name, kind = None, ""
        for j in range(i - 1, max(-1, i - 8), -1):
            h = re.match(r"\[(.+?)\]\s*(.*)", lines[j])
            if h:
                name, kind = h.group(1), h.group(2)
                break
        if not name:
            continue
        out["items"].append({"name": name, "kind_text": kind, "start": st.isoformat(), "end": end.isoformat()})
    # 卡池名：※可通过[XXX]角色活动唤取获得 / 「XXX」武器活动唤取
    for l in lines:
        m = re.search(r"可通过[\[「](.+?)[\]」]\s*(角色|武器)活动唤取", l)
        if m:
            out["pool_names"].append((m.group(1), m.group(2)))
    # 新角色名
    out["new_chars"] = re.findall(r"5星共鸣者「(.+?)」", text)
    return out


def latest_version_article(menu):
    arts = sorted(walk_articles(menu), key=lambda a: int(a.get("articleId", 0)), reverse=True)
    for a in arts:
        if "版本内容说明" in a.get("articleTitle", ""):
            return a
    return None


def merge(data, parsed, now=None):
    """把解析结果合并进 events.json 数据。返回变更说明列表。"""
    now = now or core.now()
    changes = []
    items = data.setdefault("items", [])
    by_name = {norm(it.get("name", "")): it for it in items}
    by_id = {it.get("id"): it for it in items}

    v = parsed["version"]
    if v.get("name") and v.get("start"):
        cur = data.get("version") or {}
        if cur.get("name") != v["name"]:
            nv = {"name": v["name"], "title": v.get("title", ""), "start": v["start"]}
            nv["end"] = v.get("end") or (core.parse_time(v["start"]) + timedelta(days=42)).isoformat()
            data["version"] = nv
            changes.append(f"版本更新为 {v['name']}「{v.get('title', '')}」")
        elif v.get("end") and cur.get("end") != v["end"]:
            cur["end"] = v["end"]
            changes.append(f"版本结束时间更新为 {v['end']}")

    for p in parsed["items"]:
        it = by_name.get(norm(p["name"]))
        if it is None:
            it = {"id": slug(p["name"]), "name": p["name"], "type": "once", "source": "official",
                  "warn_h": 72, "alarm_h": 24, "rewards": ["星声：待确认"]}
            if p["kind_text"]:
                it["note"] = p["kind_text"]
            if it["id"] in by_id:
                continue
            items.append(it)
            by_name[norm(p["name"])] = it
            changes.append(f"新增：{p['name']}")
        if it.get("type", "once") == "once" and (it.get("start") != p["start"] or it.get("end") != p["end"]):
            if it.get("start") or it.get("end"):
                changes.append(f"时间更新：{p['name']}")
            it["start"], it["end"] = p["start"], p["end"]

    # 卡池：上半按「开服 ~ 版本中段第一个 10:00 开启的活动」推算
    ver = data.get("version") or {}
    if parsed["pool_names"] and ver.get("start") and ver.get("name") == v.get("name"):
        vs = core.parse_time(ver["start"])
        ve = core.parse_time(ver["end"])
        mids = sorted(core.parse_time(p["start"]) for p in parsed["items"]
                      if core.parse_time(p["start"]) > vs + timedelta(days=7)
                      and core.parse_time(p["start"]).astimezone(CST).hour == 10)
        half = mids[0] if mids else vs + (ve - vs) / 2
        chars = parsed.get("new_chars") or []
        up = [n for n, k in parsed["pool_names"] if k == "角色"]
        wp = [n for n, k in parsed["pool_names"] if k == "武器"]
        pid1, pid2 = f"pool_{ver['name']}_1", f"pool_{ver['name']}_2"
        has_pool = any(x.get("kind") == "pool" and vs <= core.parse_time(x.get("start", "1970-01-01T00:00+00:00")) < ve
                       for x in items if x.get("type") == "once")
        if pid1 not in by_id and not has_pool:
            items.append({"id": pid1, "kind": "pool", "type": "once", "source": "official",
                          "name": "上半卡池：" + ("、".join(chars) if chars else (up[0] if up else "新角色")),
                          "start": vs.isoformat(), "end": (half - timedelta(minutes=1)).isoformat(),
                          "warn_h": 72, "alarm_h": 24,
                          "rewards": [f"角色池「{n}」" for n in up] + [f"武器池「{n}」" for n in wp],
                          "note": "结束时间按版本中段活动开启时间推算，以游戏内为准。"})
            changes.append("新增：上半卡池")
        if pid2 not in by_id and not has_pool:
            items.append({"id": pid2, "kind": "pool", "type": "once", "source": "official",
                          "name": "下半卡池", "start": half.isoformat(), "end": ve.isoformat(),
                          "warn_h": 72, "alarm_h": 24, "rewards": ["阵容公告里没写，开池后补"],
                          "note": "开始时间按版本中段活动开启时间推算，以游戏内为准。"})
            changes.append("新增：下半卡池（占位）")

    # 清理：官网来源的一次性活动，结束超过 3 天就删
    keep = []
    for it in items:
        if it.get("source") == "official" and it.get("type") == "once":
            try:
                if now - core.parse_time(it["end"]) > timedelta(days=3):
                    changes.append(f"清理已结束：{it.get('name')}")
                    continue
            except Exception:
                pass
        keep.append(it)
    data["items"] = keep
    return changes


def fetch_and_update(events_path, dry_run=False):
    """完整流程：拉文章列表 → 找最新版本说明 → 解析 → 合并 → 校验 → 写回。返回结果字典。"""
    menu = get_json(MENU)
    a = latest_version_article(menu)
    if not a:
        return {"ok": False, "error": "官网文章列表里没找到「版本内容说明」"}
    lines = article_text(a["articleId"])
    parsed = parse_version_article(a["articleTitle"], lines)
    data = core.load_json(events_path, {"items": []})
    changes = merge(data, parsed)
    errs = core.validate_events(data)
    if errs:
        return {"ok": False, "error": "合并后数据校验失败", "details": errs}
    if changes and not dry_run:
        core.save_json(events_path, data, backup=True)
    return {"ok": True, "article": {"id": a["articleId"], "title": a["articleTitle"]},
            "parsed": {"version": parsed["version"], "activities": len(parsed["items"]),
                       "pools": parsed["pool_names"]},
            "changes": changes, "written": bool(changes) and not dry_run}
