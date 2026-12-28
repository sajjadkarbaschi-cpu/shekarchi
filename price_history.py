"""Small, bounded pull of Digikala's public 30-day price history."""
import datetime as dt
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
MAX_REQUESTS = 24
BUDGET_SECONDS = 100
RECHECK_HOURS = 30
RETRY_HOURS = 6

def utcnow():
    return dt.datetime.now(dt.timezone.utc)

def age_hours(stamp, now):
    try:
        return max(0, (now-dt.datetime.fromisoformat(stamp)).total_seconds()/3600)
    except (ValueError,TypeError):
        return float('inf')

def summarize(data, now=None):
    now = now or utcnow()
    today = dt.date.fromisoformat(data['today'])
    if abs((now.date()-today).days)>2:
        raise ValueError('chart date is stale')
    charts = data.get('price_chart')
    if not isinstance(charts,list):
        raise ValueError('chart schema changed')
    summaries = []
    for series in charts:
        observations = {}
        for point in series.get('history', []):
            if not isinstance(point,dict) or point.get('is_marketable') is not True:
                continue
            day = str(point.get('day',''))
            price = number(point.get('selling_price'))
            if re.fullmatch(r'\d{4}/\d{2}/\d{2}',day) and price >= 10:
                observations[day] = price
        samples = [v for _,v in sorted(observations.items())[-30:]]
        if len(samples) >= 14:
            summaries.append({
                'days':len(samples),
                'median':round(statistics.median(samples)/10),
                'min':min(samples)//10,
                'title':str(series.get('title') or '')[:80],
            })
    if not charts or len(summaries)!=len(charts):
        return {'status':'insufficient','series_count':len(charts),'chart_date':today.isoformat()}
    # Multiple color/size series are not assumed to be the same offer. An
    # approximate conservative baseline uses the smallest typical price,
    # but is not eligible for the "meaningful drop" filter.
    baseline=min(summaries,key=lambda s:s['median'])
    return {'status':'ok','series_count':len(charts),'chart_date':today.isoformat(),
            'median':baseline['median'],'min':min(s['min'] for s in summaries),
            'days':baseline['days'],'variant':baseline['title']}

def load_entries():
    try:
        obj=json.loads(HISTORY_FILE.read_text(encoding='utf-8'))
        return obj.get('entries',{}) if isinstance(obj,dict) else {}
    except (OSError,ValueError):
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
        if age>=retry:
            due.append((pid,age,number(p.get('discount'))))
    due.sort(key=lambda t:(-t[1],-t[2],t[0]))
    started=time.monotonic()
    failures=0
    for pid,_,_ in due[:MAX_REQUESTS]:
        if time.monotonic()-started>=BUDGET_SECONDS or failures>=2:
            break
        checked=utcnow()
        try:
            result=summarize(get(API.format(pid)),checked)
            failures=0
        except Exception as exc:
            print(f'History {pid}: {type(exc).__name__}',flush=True)
            result={'status':'unavailable'}
            failures+=1
        entries[str(pid)]={**result,'checked_at':checked.isoformat()}
        save_entries(entries)
    save_entries(entries)
    print(f'History cache: {len(entries)} entries; outstanding: {len(due)} before run',flush=True)

if __name__=='__main__':
    refresh()
