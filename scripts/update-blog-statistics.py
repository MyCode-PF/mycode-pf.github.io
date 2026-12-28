"""Fetch bounded public blog aggregates only; never logs token or upstream payload."""
import datetime as dt
import json
import os
import re
import sys
import urllib.request
from collections import defaultdict

UTC=dt.timezone.utc
CN=dt.timezone(dt.timedelta(hours=8))
START=dt.datetime(2026,12,28,tzinfo=CN)
ACCOUNT="0cd3af6bb47a1524d148ff0c8bdd1029"
SITE="dfb03bde676f419dbf3e962c8b613741"
HOST="mycode-pf.github.io"
QUERY="""query Blog($a: String!, $f: AccountRumPageloadEventsAdaptiveGroupsFilter_InputObject!) {
  viewer { accounts(filter: {accountTag:$a}) {
    total: rumPageloadEventsAdaptiveGroups(filter:$f,limit:1){count sum{visits}}
    hourly: rumPageloadEventsAdaptiveGroups(filter:$f,limit:800,orderBy:[datetimeHour_ASC]){count sum{visits} dimensions{datetimeHour}}
    pages: rumPageloadEventsAdaptiveGroups(filter:$f,limit:15,orderBy:[count_DESC]){count dimensions{requestPath}}
    sources: rumPageloadEventsAdaptiveGroups(filter:$f,limit:15,orderBy:[sum_visits_DESC]){sum{visits} dimensions{refererHost}}
    devices: rumPageloadEventsAdaptiveGroups(filter:$f,limit:15,orderBy:[count_DESC]){count dimensions{deviceType}}
  } } }"""
def iso(t):
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00","Z")

def num(n):
    return max(0,int(n or 0))

def page_label(path):
    if path=="/": return "首页"
    if path=="/archive/": return "文章归档"
    if path=="/about/": return "关于"
    if path and re.fullmatch(r"/posts/[a-zA-Z0-9_-]{1,100}/",path):return path
    return "其他页面"

def source_label(host):
    if not host: return "直接访问"
    if host.lower()==HOST:return "站内跳转"
    return "其他外部来源"

def device_label(device):
    return {"desktop":"电脑","mobile":"手机","tablet":"平板"}.get(str(device).lower(),"其他设备")

def groups(rows,key,label,metric,total):
    results=defaultdict(int)
    for row in rows:
        v=num(row.get("sum",{}).get("visits") if metric=="visits" else row.get("count"))
        results[label(row.get("dimensions",{}).get(key))]+=v
    missing=total-sum(results.values())
    if missing>0:results["其他"]+=missing
    return [{"label":k,"value":v} for k,v in sorted(results.items(),key=lambda kv:(-kv[1],kv[0])) if v>0]

def get_period(token,now,days):
    first=max(START,now.replace(hour=0,minute=0,second=0,microsecond=0)-dt.timedelta(days=days-1))
    f={"AND":[{"siteTag":SITE},{"requestHost":HOST},{"bot":0},{"datetime_geq":iso(first)},{"datetime_leq":iso(now)}]}
    request=urllib.request.Request("https://api.cloudflare.com/client/v4/graphql",data=json.dumps({"query":QUERY,"variables":{"a":ACCOUNT,"f":f}}).encode(),headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},method="POST")
    with urllib.request.urlopen(request,timeout=45) as res:
        payload=json.load(res)
    if payload.get("errors"):raise RuntimeError("Cloudflare GraphQL returned errors")
    account=payload["data"]["viewer"]["accounts"][0]
    totals=account["total"]
    visits=num(totals[0]["sum"]["visits"]) if totals else 0
    views=num(totals[0]["count"]) if totals else 0
    daily={}
    day=first.date()
    while day<=now.date():
        daily[day.isoformat()]={"day":day.isoformat(),"visits":0,"views":0}
        day+=dt.timedelta(days=1)
    for row in account["hourly"]:
        hour=dt.datetime.fromisoformat(row["dimensions"]["datetimeHour"].replace("Z","+00:00"))
        if hour.tzinfo is None:hour=hour.replace(tzinfo=UTC)
        k=hour.astimezone(CN).date().isoformat()
        if k in daily:
            daily[k]["visits"]+=num(row["sum"]["visits"])
            daily[k]["views"]+=num(row["count"])
    return {"start":first.date().isoformat(),"end":now.date().isoformat(),"visits":visits,"views":views,"daily":list(daily.values()),"pages":groups(account["pages"],"requestPath",page_label,"count",views),"sources":groups(account["sources"],"refererHost",source_label,"visits",visits),"devices":groups(account["devices"],"deviceType",device_label,"count",views)}

def main():
    token=os.environ.get("CF_BLOG_ANALYTICS_TOKEN")
    if not token:raise RuntimeError("Missing analytics secret")
    now=dt.datetime.now(CN)
    result={"updated_at":iso(now),"periods":{str(days):get_period(token,now,days) for days in (1,7,30)}}
    with open(sys.argv[1],"w",encoding="utf-8") as output:json.dump(result,output,ensure_ascii=False,separators=(",",":"))
    print("Public analytics snapshots updated.")

if __name__=="__main__":
    try:main()
    except Exception as exc:
        print("Analytics refresh failed:",type(exc).__name__,file=sys.stderr)
        sys.exit(1)
