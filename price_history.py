"""Small, bounded pull of Digikala's public 30-day price history."""
import datetime as dt
from concurrent.futures import ThreadPoolExecutor
import json
import re
import statistics
import time
from pathlib import Path
from collector import get, number

ROOT = Path(__file__).parent
HISTORY_FILE = ROOT / 'docs' / 'price-history.json'
DEALS_FILE = ROOT / 'docs' / 'deals.json'
API = 'https://api.digikala.com/v1/product/{}/price-chart/'
MAX_REQUESTS = 400
BUDGET_SECONDS = 1080
WORKERS = 6
MAX_FAILURES = 40
RECHECK_HOURS = 30
RETRY_HOURS = 1

def utcnow():
    return dt.datetime.now(dt.timezone.utc)

def age_hours(stamp, now):
    try:
        age = (now-dt.datetime.fromisoformat(stamp)).total_seconds()/3600
        return age if age >= 0 else float('inf')
    except (ValueError,TypeError):
        return float('inf')

def jalali_day(day):
    gy, gm, gd = day.year, day.month, day.day
    offsets = (0,31,59,90,120,151,181,212,243,273,304,334)
    gy2 = gy+1 if gm > 2 else gy
    n = 355666 + 365*gy + (gy2+3)//4 - (gy2+99)//100 + (gy2+399)//400 + gd + offsets[gm-1]
    jy = -1595 + 33*(n//12053)
    n %= 12053
    jy += 4*(n//1461)
    n %= 1461
    if n > 365:
        jy += (n-1)//365
        n = (n-1)%365
    jm, jd = (1+n//31, 1+n%31) if n < 186 else (7+(n-186)//30, 1+(n-186)%30)
    return f'{jy:04d}/{jm:02d}/{jd:02d}'


def summarize(data, now=None):
    now = now or utcnow()
    today = dt.date.fromisoformat(data['today'])
    if abs((now.date()-today).days) > 1:
        raise ValueError('Chart date is stale or future')
    days = [today-dt.timedelta(days=i) for i in range(1,31)]
    accepted = {d.strftime('%Y/%m/%d'): d for d in days}
    accepted.update({jalali_day(d): d for d in days})
    charts = data.get('price_chart')
    if not isinstance(charts, list):
        raise ValueError('Invalid chart schema')
    summaries = []

    for series in charts:
        observations, conflicts = {}, set()
        for point in series.get('history', []):
            if not isinstance(point, dict) or point.get('is_marketable') is not True:
                continue
            day = accepted.get(str(point.get('day', '')).replace('-', '/'))
            raw = point.get('selling_price')
            if day is None or not str(raw).isdigit() or number(raw) < 10:
                continue
            price = number(raw)
            if day in observations and observations[day] != price:
                conflicts.add(day)
            observations[day] = price

        samples = [v for k,v in observations.items() if k not in conflicts]
        if len(samples) >= 14:
            summaries.append({
                'days': len(samples),
                'median': round(statistics.median(samples)/10),
                'min': min(samples)//10,
                'title': str(series.get('title') or '')[:80]
            })

    base = {'schema': 2, 'series_count': len(charts), 'chart_date': today.isoformat()}
    if not charts or len(summaries) != len(charts):
        return {**base, 'status': 'insufficient'}

    best = min(summaries, key=lambda x: x['median'])
    return {**base, 'status': 'ok', 'median': best['median'],
            'min': min(x['min'] for x in summaries),
            'days': best['days'], 'variant': best['title']}


def load_entries():
    try:
        obj=json.loads(HISTORY_FILE.read_text(encoding='utf-8'))
        if not isinstance(obj, dict) or not isinstance(obj.get('entries'), dict):
            raise ValueError('Invalid history cache')
        return obj['entries']
    except FileNotFoundError:
        return {}

def save_entries(entries):
    payload={'source':'digikala-price-chart','entries':entries}
    tmp=HISTORY_FILE.with_suffix('.tmp')
    tmp.write_text(json.dumps(payload,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    tmp.replace(HISTORY_FILE)

def refresh():
    data=json.loads(DEALS_FILE.read_text(encoding='utf-8'))
    deals=data.get('items',[])
    if not deals:
        return
    entries=load_entries()
    now=utcnow()
    # Keep a rolling cache for current and recently seen products.
    entries={k:v for k,v in entries.items() if isinstance(v,dict) and age_hours(v.get('checked_at'),now)<168}
    due=[]
    for p in deals:
        pid=number(p.get('id'))
        if pid<=0: continue
        entry=entries.get(str(pid),{})
        age=age_hours(entry.get('checked_at'),now)
        retry=RETRY_HOURS if entry.get('status')=='unavailable' else RETRY_HOURS*2 if entry.get('status')=='insufficient' else RECHECK_HOURS
        if age_hours(entry.get('failed_at'),now) < RETRY_HOURS:
            continue
        if entry.get('schema') != 2 or age >= retry:
            due.append((pid,age,number(p.get('discount'))))
    due.sort(key=lambda t:(-t[1],-t[2],t[0]))
    deadline=time.monotonic()+BUDGET_SECONDS
    failures=0
    queue=[pid for pid,_,_ in due[:MAX_REQUESTS]]
    fetch=lambda pid: get(API.format(pid), _deadline=deadline)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        for i in range(0,len(queue),WORKERS*4):
            if time.monotonic()>=deadline-2 or failures>=MAX_FAILURES:
                break
            jobs=[(pid,pool.submit(fetch,pid)) for pid in queue[i:i+WORKERS*4]]
            for pid,job in jobs:
                checked=utcnow()
                try:
                    result=summarize(job.result(),checked)
                    failures=0
                except Exception as exc:
                    print(f'History {pid}: {type(exc).__name__}',flush=True)
                    old=entries.get(str(pid),{})
                    failures+=1
                    if old.get('status')=='ok':
                        entries[str(pid)]={**old,'failed_at':checked.isoformat()}
                        continue
                    result={'status':'unavailable','schema':2,'failed_at':checked.isoformat()}
                entries[str(pid)]={**result,'checked_at':checked.isoformat()}
            save_entries(entries)
    save_entries(entries)
    print(f'History cache: {len(entries)} entries; outstanding: {len(due)} before run',flush=True)

if __name__=='__main__':
    refresh()
