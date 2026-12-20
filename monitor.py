"""Maintain a compact public Codex reset timeline. Python 3.9+, no dependencies."""
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

FEED = "https://didcodexreset.com/openapi/v1/records?pageSize=10"
STATE = Path("timeline.json")
CST = timezone(timedelta(hours=8))
TYPES = {"global": "额度重置", "banked": "发放重置券", "global_and_banked": "重置并发券"}
MAX_DAILY = 5


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def request_json(url, body=None):
    request = Request(url, data=body, headers={"User-Agent": "codex-reset-notifier/1.0",
                                               "Accept": "application/json"})
    with build_opener(NoRedirect).open(request, timeout=18) as response:
        return json.loads(response.read(512_000))


def feed():
    for attempt in range(3):
        try:
            payload = request_json(FEED)
            items = payload["data"]["items"]
            if payload.get("ok") is not True or not isinstance(items, list) or not items:
                raise ValueError("Unavailable feed")
            return items
        except HTTPError as err:
            if err.code < 500 or attempt == 2:
                raise
        except (OSError, ValueError, KeyError, TypeError):
            if attempt == 2:
                raise
        time.sleep(2 ** (attempt + 1))


def local_time(value):
    if not value:
        return None
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Ambiguous timestamp")
    return stamp.astimezone(CST)


def event(item, now):
    source = item.get("source") or {}
    if source.get("origin") != "x" or str(source.get("handle")).lower() != "thsottiaux":
        return None
    post = str(source.get("postId") or item["id"])
    if not re.fullmatch(r"[0-9]{1,24}", post):
        return None
    identity = item.get("signalId") or post
    if not re.fullmatch(r"[A-Za-z0-9_:-]{1,100}", identity):
        raise ValueError("Bad event id")
    kind, category = item["kind"], item["resetType"]
    if kind not in ("reset_scheduled", "reset_completed") or category not in TYPES:
        return None
    announced = local_time(item.get("announcedAt"))
    if not announced:
        return None
    planned = kind == "reset_scheduled"
    timing = ""
    if planned:
        if item.get("scheduleState") in ("elapsed", "fulfilled") or item.get("completedAt"):
            return None
        if item.get("scheduleBasis") != "explicit":
            return None
        window = item.get("scheduleWindow") or {}
        end = local_time(window.get("endAt"))
        target = local_time(item.get("effectiveAt"))
        if end and end <= now:
            return None
        if not end and target and item.get("schedulePrecision") == "datetime" and target <= now:
            return None
        if item.get("scheduleTimingSource") != "fallback":
            if item.get("scheduleConstraint") == "deadline" and (end or target):
                timing = (end or target).strftime("%m/%d %H:%M") + "前"
            elif item.get("schedulePrecision") == "datetime" and target:
                timing = target.strftime("%m/%d %H:%M")
            elif end and window.get("startAt"):
                timing = local_time(window["startAt"]).strftime("%m/%d %H:%M") + "–" + end.strftime("%m/%d %H:%M")
    # Keep schedule and completion distinct even when they share one source identity.
    key = "|".join([identity, kind, category, timing])
    return {"key": key, "post": post, "kind": kind, "type": category,
            "announced": announced.isoformat(), "timing": timing}


def message(events):
    lines = []
    for row in events:
        planned = row["kind"] == "reset_scheduled"
        title = ("预告" + TYPES[row["type"]] if planned else
                 {"global": "已宣布重置完成", "banked": "已宣布发放重置券",
                  "global_and_banked": "已宣布重置并发券"}[row["type"]])
        if row["timing"]:
            title += " " + row["timing"]
        when = local_time(row["announced"]).strftime("%m/%d %H:%M")
        lines.append((title, f"**{title}**\n\n[{when} · Tibo 原帖](https://x.com/thsottiaux/status/{row['post']})"))
    summary = lines[-1][0]
    if len(lines) > 1:
        summary += f" 等{len(lines)}条"
    body = "\n\n".join(line for _, line in lines)
    return ("Codex " + summary)[:32], body + "\n\n均为北京时间。公开公告由 Did Codex Reset 收录，实际到账请看个人用量页。"


def notify(key, title, body):
    if not re.fullmatch(r"SCT[A-Za-z0-9_-]{8,160}", key):
        return False
    form = urlencode({"title": title, "desp": body, "channel": "9"}).encode()
    try:
        result = request_json(f"https://sctapi.ftqq.com/{key}.send", form)
        return result.get("code") == 0 and (result.get("data") or {}).get("errno", 0) == 0
    except Exception:
        # HTTP errors can contain the entire credential-bearing URL.
        return False


def update(state, items, now, key, test=False, send=notify):
    rows = {}
    for item in items:
        row = event(item, now)
        if row:
            rows[row["key"]] = row
    if not rows:
        raise ValueError("Feed has no recognizable Tibo records")
    ordered = sorted(rows.values(), key=lambda r: r["announced"])
    state["timeline"] = list(reversed(ordered))
    state["checked_week"] = now.strftime("%G-W%V")
    seen = state.get("cursor", [])
    ready = state.get("ready", False)
    pending = [r for r in ordered if r["key"] not in seen and
               (local_time(r["announced"]) >= now - timedelta(hours=24)
                or (r["kind"] == "reset_scheduled" and r["timing"]))]
    print(f"Tracked {len(ordered)} public events. Latest post: {ordered[-1]['post']}.")
    if not ready:
        pending = []
    if not key:
        print("Waiting for SERVERCHAN_SENDKEY. No messages sent.")
        state["ready"] = False
    elif pending or not ready or test:
        day = now.date().isoformat()
        if state.get("day") != day:
            state.update(day=day, calls=0)
        if state["calls"] >= MAX_DAILY:
            print("Daily request cap reached. New events remain pending.")
            return False
        if pending:
            title, body = message(pending)
        else:
            title = "Codex 重置提醒 · 测试消息"
            body = "微信推送测试。后续仅提醒 Tibo 的新预告、重置完成和重置券。此消息不代表发生了重置。"
        state["calls"] += 1
        if not send(key, title, body):
            print("ServerChan request failed. Check the Turbo key and channel. Cursor unchanged.")
            return False
        state["ready"] = True
        print("ServerChan accepted " + ("a reset alert." if pending else "a test message."))
    else:
        print("No new public reset announcement.")
    state["cursor"] = list(dict.fromkeys([*seen, *rows]))[-200:]
    return True


def main():
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    ok = update(state, feed(), datetime.now(CST), os.getenv("SERVERCHAN_SENDKEY", "").strip(),
                os.getenv("SEND_TEST") == "true")
    output = json.dumps(state, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if not STATE.exists() or STATE.read_text() != output:
        STATE.write_text(output)
    return 0 if ok else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(f"Monitor stopped ({type(exc).__name__}). Check feed and timeline format.")
        sys.exit(1)
