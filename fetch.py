import requests
import json
import re
import time
from datetime import datetime, date, timedelta

SUPABASE_URL = "https://au7f2dhyaiv4.meoo.zone/sb-api/rest/v1/daily_data"
SUPABASE_KEY = "eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJvbGUiOiJhbm9uIiwiaWF0IjoxNzgyODk1Mzc1LCJleHAiOjEzMjkzNTM1Mzc1fQ.LsWoyeGCwcQxNxTRLudvjBHWyk4lfHbQbDpN0-NV020"
MAX_RETRIES = 3
RETRY_DELAY = 30

# 标签=市场参考阶段，窗口=实际抓取时间（延迟以等数据稳定）
TIME_SLOTS = {
    "09:25": (1*60+26, 1*60+33),   # 9:26抓 → 标签显示09:25（集合竞价结束）
    "11:30": (3*60+31, 3*60+37),   # 11:31抓 → 标签显示11:30（上午收盘）
    "15:00": (7*60+1,  7*60+7),    # 15:01抓 → 标签显示15:00（全天收盘）
}

HEADERS = {
    "User-Agent": "Mozilla/5.0",
    "Referer": "https://quote.eastmoney.com/",
}

def retry_fetch(fn, name):
    for attempt in range(1, MAX_RETRIES+1):
        try:
            result = fn()
            if result != "fail" and result != ("fail","fail"):
                return result
            if attempt < MAX_RETRIES:
                print(f"  [{name}] retry {attempt}/{MAX_RETRIES}...")
                time.sleep(RETRY_DELAY)
        except Exception as e:
            if attempt < MAX_RETRIES:
                print(f"  [{name}] error, retry {attempt}/{MAX_RETRIES}...")
                time.sleep(RETRY_DELAY)
    print(f"  [{name}] all retries failed")
    return "fail"

def is_trading_day(check_date=None):
    if check_date is None:
        check_date = date.today()
    if check_date.weekday() >= 5:
        return False
    holidays = {
        date(2026,1,1),date(2026,1,2),date(2026,1,3),
        date(2026,2,16),date(2026,2,17),date(2026,2,18),date(2026,2,19),date(2026,2,20),date(2026,2,21),date(2026,2,22),
        date(2026,4,5),date(2026,4,6),
        date(2026,5,1),date(2026,5,2),date(2026,5,3),date(2026,5,4),date(2026,5,5),
        date(2026,6,19),date(2026,6,20),date(2026,6,21),
        date(2026,9,25),date(2026,9,26),date(2026,9,27),
        date(2026,10,1),date(2026,10,2),date(2026,10,3),date(2026,10,4),date(2026,10,5),date(2026,10,6),date(2026,10,7),date(2026,10,8),
    }
    return check_date not in holidays

def get_total_turnover():
    total = 0
    url = "https://hq.sinajs.cn/list=s_sh000001,s_sz399001"
    r = requests.get(url, headers={"Referer": "https://finance.sina.com.cn/"}, timeout=10)
    r.encoding = "gbk"
    for line in r.text.strip().split("\n"):
        if not line.strip(): continue
        match = re.search(r'"([^"]*)"', line)
        if match:
            parts = match.group(1).split(",")
            if len(parts) >= 6:
                total += float(parts[-1]) / 10000
    return round(total, 2) if total > 0 else "fail"

def get_sh_rising_count():
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {"pn":"1","pz":"1","po":"0","np":"1","fltt":"2","invt":"2","fs":"m:1+t:2,m:0+t:6,m:0+t:80","fields":"f3","fid":"f3"}
    r = requests.get(url, params=params, headers=HEADERS, timeout=15)
    data = r.json()
    return data["data"].get("total","fail") if data.get("data") else "fail"

def is_main_board_10cm(code, name):
    c = str(code)
    n = str(name).upper() if name else ""
    if c.startswith("8"): return False
    if c.startswith("300") or c.startswith("301"): return False
    if c.startswith("688"): return False
    if "ST" in n: return False
    return c.startswith("60") or c.startswith("00")

def is_new_stock(code):
    try:
        prefix = "1" if str(code).startswith("60") else "0"
        r = requests.get(
            "https://push2.eastmoney.com/api/qt/stock/basic/get",
            params={"fields":"f12,f26","secid":f"{prefix}.{code}"},
            headers=HEADERS, timeout=5
        )
        data = r.json()
        if data.get("data") and data["data"].get("f26"):
            ld = datetime.strptime(str(data["data"]["f26"])[:10],"%Y-%m-%d").date()
            count = 0
            d = ld
            while d <= date.today():
                if d.weekday() < 5: count += 1
                d += timedelta(days=1)
            return count < 5
    except: pass
    return False

def get_limit_up_and_broken():
    url = "https://push2.eastmoney.com/api/qt/clist/get"
    params = {
        "pn":"1","pz":"200","po":"1","np":"1","fltt":"2","invt":"2",
        "fs":"m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23",
        "fields":"f2,f3,f12,f14,f8","fid":"f3"
    }
    r = requests.get(url, params=params, headers=HEADERS, timeout=15)
    data = r.json()
    lu, br = 0, 0
    if data.get("data") and data["data"].get("diff"):
        for s in data["data"]["diff"]:
            code = s.get("f12","")
            name = s.get("f14","")
            pct = s.get("f3",0)
            if pct == "-" or pct is None: continue
            pct = float(pct)
            if not is_main_board_10cm(code, name): continue
            if pct >= 19.0: continue
            if is_new_stock(code): continue
            if pct >= 9.5: lu += 1
            elif pct >= 3.0: br += 1
    return lu, br

def write_to_cloud(time_point, turnover, rising, limit_up, broken):
    today_str = date.today().strftime("%Y-%m-%d")
    h = {
        "apikey":SUPABASE_KEY,
        "Authorization":f"Bearer {SUPABASE_KEY}",
        "Content-Type":"application/json",
        "Prefer":"resolution=merge-duplicates"
    }
    row = {
        "trade_date":today_str,
        "time_point":time_point,
        "total_turnover":str(turnover),
        "rising_count":str(rising),
        "limit_up_count":str(limit_up),
        "broken_count":str(broken) if time_point!="09:25" else "N/A"
    }
    try:
        check = requests.get(SUPABASE_URL, headers=h,
            params={"trade_date":f"eq.{today_str}","time_point":f"eq.{time_point}"}, timeout=10)
        existing = check.json() if check.status_code==200 else []
        if existing:
            resp = requests.patch(f"{SUPABASE_URL}?id=eq.{existing[0]['id']}", headers=h, json=row, timeout=10)
        else:
            resp = requests.post(SUPABASE_URL, headers=h, json=row, timeout=10)
        return resp.status_code in (200,201,204)
    except Exception as e:
        print(f"Write failed: {e}")
        return False

def main():
    now = datetime.now()
    cm = now.hour*60 + now.minute
    tp = None
    for t, (s, e) in TIME_SLOTS.items():
        if s <= cm <= e:
            tp = t
            break
    if not tp:
        print(f"[{now.strftime('%H:%M')}] Not in time window, skip")
        return
    print(f"Time: {tp} Beijing")
    if not is_trading_day():
        print("Not a trading day, skip")
        return

    print("[1/4] Turnover...")
    turnover = retry_fetch(get_total_turnover, "Turnover")
    print(f"  {turnover}")

    print("[2/4] Rising...")
    rising = retry_fetch(get_sh_rising_count, "Rising")
    print(f"  {rising}")

    print("[3/4] Limit-up/Broken...")
    lu, br = retry_fetch(get_limit_up_and_broken, "LimitUp")
    print(f"  LU={lu} BR={br}")

    print("[4/4] Write to cloud...")
    ok = write_to_cloud(tp, turnover, rising, lu, br)
    print(f"  {'OK' if ok else 'FAIL'}")
    print(f"{'='*40}")
    print(f"  {tp} | T={turnover} | R={rising} | LU={lu} | BR={br}")

if __name__ == "__main__":
    main()

