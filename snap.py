#!/usr/bin/env python3
"""Fetch plan and snapshot tools for the full (internal) online dashboard.

The internal page runs the Claude dashboard's own code (dash/*.js) on a snapshot of the
same connector answers the Claude dashboard reads live. A scheduled run makes the calls
listed by `plan`, saves each answer to raw/mcp/<name>.json, and build.py packs them.

  python3 snap.py plan [--all]     list the calls for this run, one JSON object per line:
                                   {"name", "server", "tool", "args"}. Without --all the slow
                                   (organic) part is listed only at 9:xx and 21:xx Beijing time
                                   or when the cache has no copy of it.
  python3 snap.py save NAME FILE   copy a saved tool result (or a file holding the answer text) to raw/mcp/NAME.json
  python3 snap.py next NAME        for paged video lists (posts_e / posts_b / posts_s): print the
                                   args for the next page as one JSON line, or "done"
  python3 snap.py check            list the answers in raw/mcp and any that look broken
"""
import datetime as dt, json, os, sys

ROOT = os.path.dirname(os.path.abspath(__file__))
MCP = os.path.join(ROOT, 'raw', 'mcp')
BJ = dt.timezone(dt.timedelta(hours=8))
ADVS = ["7705972729509888021", "7704658722307686406", "7706210582677684242"]
MAIN = "7706210582677684242"
TT = "TikTok for Business"
WS = "Windsor.ai for Social Media"

M_CAMPAIGNS = ["campaign_name", "objective_type", "campaign_budget", "spend", "impressions", "clicks", "ctr", "cpc", "cpm", "video_play_actions",
               "engaged_view", "video_views_p100", "average_video_play", "likes", "comments", "shares", "follows", "profile_visits",
               "total_landing_page_view", "web_event_add_to_cart", "checkout", "complete_payment", "total_purchase_value"]
M_ADS = ["ad_name", "campaign_id", "campaign_name", "adgroup_id", "adgroup_name", "spend", "impressions", "reach", "frequency", "clicks", "ctr", "cpm",
         "video_play_actions", "video_watched_2s", "video_watched_6s", "video_views_p100", "average_video_play", "likes", "comments", "shares",
         "follows", "profile_visits", "total_landing_page_view"]


def report(level, dims, metrics, start, end, rtype="BASIC"):
    return {"advertiser_ids": ADVS, "data_level": level, "dimensions": dims, "start_date": start, "end_date": end,
            "metrics": metrics, "page_size": 1000, "report_type": rtype}


POSTS = {
    "posts_e": "c570b86e-75c0-5cc2-978a-fa4a66ca504a",
    "posts_b": "f7091c6e-2b55-54b8-a363-e8f844ebea6c",
    "posts_s": "dc9399c9-f0e9-5bc5-bb06-a8e320528ea4",
}


def posts_args(identity, cursor=None):
    p = {"advertiser_id": MAIN, "count": 20, "identity_authorized_bc_id": "7704658779513651206", "identity_id": identity, "identity_type": "BC_AUTH_TT"}
    if cursor: p["cursor"] = cursor
    return {"tool_name": "identity_video_get", "params": p}


def windsor(connector, fields, preset=None, frm=None, to=None):
    a = {"connector": connector, "fields": fields}
    if preset: a["date_preset"] = preset
    else: a["date_from"], a["date_to"] = frm, to
    return a


def days(today):
    t = dt.date.fromisoformat(today)
    f = lambda n: (t + dt.timedelta(days=n)).isoformat()
    y = f(-1)
    presets = [(today, today), (y, y), (f(-6), today), (f(-13), today), (f(-29), today), (today[:8] + '01', today)]
    seen, out = set(), []
    for p in presets:
        if p not in seen: seen.add(p); out.append(p)
    return {"T": today, "Y": y, "T29": f(-29), "presets": out}


def calls(today):
    d = days(today)
    T, Y = d["T"], d["Y"]
    fast, slow = [], []
    add = lambda lst, name, server, tool, args: lst.append({"name": name, "server": server, "tool": tool, "args": args})
    add(fast, "accounts", TT, "advertiser_info_get", {"advertiser_ids": ADVS, "fields": ["advertiser_id", "name", "status", "balance", "currency", "timezone", "display_timezone"]})
    # one campaign x day report (30 days) serves the campaigns, daily and month-to-date datasets;
    # age and country by day likewise; the page adds the days up for each date range
    add(fast, "cday", TT, "report_integrated_get", report("AUCTION_CAMPAIGN", ["campaign_id", "stat_time_day"], M_CAMPAIGNS, d["T29"], T))
    for s, e in d["presets"]:
        add(fast, "ads__%s__%s" % (s, e), TT, "report_integrated_get", report("AUCTION_AD", ["ad_id"], M_ADS, s, e))
    add(fast, "age_day", TT, "report_integrated_get",
        report("AUCTION_CAMPAIGN", ["campaign_id", "age", "gender", "stat_time_day"], ["campaign_name", "spend", "impressions", "clicks", "video_play_actions", "engaged_view", "follows"], d["T29"], T, "AUDIENCE"))
    add(fast, "country_day", TT, "report_integrated_get",
        report("AUCTION_CAMPAIGN", ["campaign_id", "country_code", "stat_time_day"], ["campaign_name", "spend", "impressions", "video_play_actions", "engaged_view", "follows"], d["T29"], T, "AUDIENCE"))
    for e in (T, Y):
        add(fast, "hourly__%s" % e, TT, "report_integrated_get",
            report("AUCTION_CAMPAIGN", ["campaign_id", "stat_time_hour"], ["campaign_name", "spend", "impressions", "video_play_actions", "follows"], e, e))
    add(fast, "st_campaigns", TT, "tool_execute", {"tool_name": "campaign_get", "params": {"advertiser_id": MAIN, "page_size": 1000,
        "fields": ["campaign_id", "campaign_name", "operation_status", "secondary_status", "budget", "budget_mode", "objective_type", "campaign_automation_type"]}})
    add(fast, "st_adgroups", TT, "tool_execute", {"tool_name": "adgroup_get", "params": {"advertiser_id": MAIN, "page_size": 1000,
        "fields": ["adgroup_id", "adgroup_name", "campaign_id", "operation_status", "secondary_status", "optimization_goal", "bid_type", "budget", "budget_mode", "campaign_automation_type"]}})
    add(fast, "st_ads", TT, "tool_execute", {"tool_name": "ad_get", "params": {"advertiser_id": MAIN, "page_size": 1000,
        "fields": ["ad_id", "ad_name", "adgroup_id", "campaign_id", "operation_status", "secondary_status", "tiktok_item_id", "create_time"]}})
    # slow-changing part
    add(slow, "identities", TT, "tool_execute", {"tool_name": "identity_get", "params": {"advertiser_id": MAIN, "page_size": 100}})
    add(slow, "organic", WS, "get_data", windsor("tiktok_organic", ["date", "account_name", "username", "daily_total_followers_count", "video_views", "profile_views", "likes", "comments", "shares"], frm=d["T29"], to=T))
    add(slow, "videos", WS, "get_data", windsor("tiktok_organic", ["video_id", "video_thumbnail_url", "video_caption", "video_create_datetime", "video_views_count", "username",
                                                                      "video_likes", "video_comments", "video_shares", "video_new_followers"], "last_59dT"))
    add(slow, "tt_comments", WS, "get_data", windsor("tiktok_organic", ["username", "comment_id", "comment_parent_id", "comment_text", "comment_username", "comment_video_id", "comment_likes", "comment_visibility", "date"], "last_59dT"))
    add(slow, "yt_daily", WS, "get_data", windsor("youtube", ["date", "account_name", "views", "likes", "comments", "shares", "subscribers_gained_channel", "subscribers_lost_channel", "estimated_minutes_watched"], "last_29dT"))
    add(slow, "yt_channels", WS, "get_data", windsor("youtube", ["account_name", "subscriber_count", "video_count", "view_count"], "last_7d"))
    add(slow, "yt_videos", WS, "get_data", windsor("youtube", ["account_name", "video", "video_title", "published_at", "video_view_count", "video_like_count", "video_comment_count", "videourl"], "last_29dT"))
    add(slow, "fb_daily", WS, "get_data", windsor("facebook_organic", ["date", "account_name", "page_follows", "page_daily_follows", "page_impressions", "page_post_engagements", "page_video_views", "page_views_total"], "last_29dT"))
    add(slow, "yt_posts", WS, "get_data", windsor("youtube", ["account_name", "video", "video_title", "published_at"], frm="2026-11-01", to=T))
    add(slow, "fb_posts_all", WS, "get_data", windsor("facebook_organic", ["account_name", "post_id", "post_created_time"], frm="2026-11-01", to=T))
    add(slow, "fb_posts", WS, "get_data", windsor("facebook_organic", ["account_name", "post_id", "post_created_time", "post_message_oneline", "post_impressions", "post_engagements", "permalink_url"], "last_29dT"))
    return fast, slow


def answer_of(text):
    """A saved tool result is either the answer itself or the MCP content list [{type:text,text:...}]."""
    v = json.loads(text)
    if isinstance(v, list) and v and isinstance(v[0], dict) and v[0].get("type") == "text":
        v = json.loads("".join(x.get("text", "") for x in v if x.get("type") == "text"))
    if isinstance(v, dict) and "result" in v and isinstance(v["result"], (dict, str)) and "code" not in v and "status" not in v:
        v = v["result"] if isinstance(v["result"], dict) else json.loads(v["result"])
    return v


def ok(name, a):
    if not isinstance(a, dict): return "not a JSON object"
    if "code" in a and a.get("code") != 0: return "TikTok code %s: %s" % (a.get("code"), str(a.get("message"))[:120])
    if "status" in a and a.get("status") != "done": return "Windsor status %s" % a.get("status")
    if "code" not in a and "status" not in a: return "neither a TikTok nor a Windsor answer"
    return ""


def bj_day_of_id(i):
    try: return dt.datetime.fromtimestamp(int(i) >> 32, BJ).strftime("%Y-%m-%d")
    except Exception: return ""


def main():
    a = sys.argv[1:]
    if not a: sys.exit(__doc__)
    if a[0] == "plan":
        now = dt.datetime.now(BJ)
        fast, slow = calls(now.strftime("%Y-%m-%d"))
        cached = set()
        cp = os.path.join(ROOT, "state", "snap_index.json")
        if os.path.exists(cp): cached = set(json.load(open(cp)).get("slow", []))
        want_slow = "--all" in a or now.hour in (9, 21) or not {c["name"] for c in slow} <= cached
        for c in fast + (slow if want_slow else []):
            print(json.dumps(c, ensure_ascii=False))
    elif a[0] == "save":
        name, src = a[1], a[2]
        ans = answer_of(open(src, encoding="utf-8").read())
        os.makedirs(MCP, exist_ok=True)
        json.dump(ans, open(os.path.join(MCP, name + ".json"), "w", encoding="utf-8"), ensure_ascii=False)
        bad = ok(name, ans)
        print(("saved %s" % name) + (" (WARNING: %s)" % bad if bad else ""))
    elif a[0] == "next":
        # paged TikTok reports: NAME.json is page 1, NAME.p2.json page 2, ...
        name = a[1]
        plan = {c["name"]: c for c in calls(dt.datetime.now(BJ).strftime("%Y-%m-%d"))[0]}
        if name not in plan: sys.exit("unknown report " + name)
        n = 1
        while os.path.exists(os.path.join(MCP, "%s.p%d.json" % (name, n + 1))): n += 1
        p = os.path.join(MCP, name + (".json" if n == 1 else ".p%d.json" % n))
        if not os.path.exists(p): sys.exit("page 1 of %s is not saved yet" % name)
        info = (json.load(open(p, encoding="utf-8")).get("data") or {}).get("page_info") or {}
        if int(info.get("total_page") or 1) <= n: print("done"); return
        args = dict(plan[name]["args"]); args["page"] = n + 1
        print(json.dumps({"name": "%s.p%d" % (name, n + 1), "args": args}, ensure_ascii=False))
    elif a[0] == "check":
        if not os.path.isdir(MCP): sys.exit("raw/mcp is empty")
        for f in sorted(os.listdir(MCP)):
            try:
                bad = ok(f, json.load(open(os.path.join(MCP, f), encoding="utf-8")))
            except Exception as e:
                bad = "unreadable: %s" % e
            print(("BAD  " if bad else "ok   ") + f[:-5] + ("  " + bad if bad else ""))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
