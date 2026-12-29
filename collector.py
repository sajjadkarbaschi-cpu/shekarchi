#!/usr/bin/env python3
import argparse, datetime, http.cookiejar, json, time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.parse import urlencode, urlparse

BASE='https://api.digikala.com/amazing/v1/page/0'
SITE='https://www.digikala.com'
CAT='https://api.digikala.com/amazing/v1/categories'
SHELVES=['running_out_incredible_products','lightening_deal_products','fresh_incredible_products','deal_of_the_day_products']
OPENER=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(url, _deadline=None, **params):
    if params:
        url += '?' + urlencode(params)
    req = Request(url, headers={
        'Accept': 'application/json',
        'Referer': SITE+'/incredible-offers/',
        'User-Agent': 'DigikalaLocalDashboard/1.0'
    })
    for attempt in range(2):
        remaining = 20 if _deadline is None else _deadline-time.monotonic()
        if remaining <= 1:
            raise TimeoutError('Request budget exhausted')
        time.sleep(1)
        try:
            with OPENER.open(req, timeout=min(15, max(1, remaining-1))) as r:
                obj = json.load(r)
            if not isinstance(obj, dict) or obj.get('status', 200) != 200 or 'data' not in obj:
                raise ValueError('Unexpected API response')
            return obj['data']
        except Exception as exc:
            if isinstance(exc, HTTPError) and exc.code not in (408, 429, 500, 502, 503, 504):
                raise
            if attempt:
                raise
            delay = 2
            if isinstance(exc, HTTPError) and exc.code == 429:
                retry = exc.headers.get('Retry-After', '5')
                delay = int(retry) if retry.isdigit() else 5
                if delay > 15:
                    raise
                delay = max(delay, 5)
            if _deadline is not None and time.monotonic()+delay+1 >= _deadline:
                raise
            time.sleep(delay)

def listing(data):
    d=next((w.get('data') for w in data.get('widgets',[]) if w.get('type')=='vertical_product_listing'),None)
    if not isinstance(d,dict) or not isinstance(d.get('pager'),dict) or not isinstance(d.get('widgets'),list):
        raise ValueError('ساختار فهرست API تغییر کرده است')
    return d

def rows(d):
    return [w['data'] for w in d['widgets'] if w.get('type')=='product' and isinstance(w.get('data'),dict)]

def number(v):
    try: return int(v)
    except (ValueError,TypeError): return 0

def card(p, minimum):
    price=p.get('price') or (p.get('default_variant') or {}).get('price') or {}
    discount=number(price.get('discount_percent'))
    now=number(price.get('selling_price')); old=number(price.get('rrp_price')); pid=number(p.get('id'))
    if p.get('status')!='marketable' or p.get('show_add_to_cart') is False or not (pid>0 and now>=10 and old>now and minimum<=discount<=100): return None
    if price.get('is_incredible') is False: return None
    img=p.get('image') or (p.get('images') or {}).get('main') or ''
    if isinstance(img,dict): img=img.get('url') or ''
    if isinstance(img,list): img=img[0] if img else ''
    if not isinstance(img,str) or urlparse(img).scheme!='https': img=''
    return dict(id=pid,title=str(p.get('title_fa') or p.get('title') or 'کالا'),discount=discount,now=now//10,old=old//10,image=img,url=f'{SITE}/product/dkp-{pid}/')

def scan(minimum, fetch=get, previous=None):
    found, inspected = {}, set()
    critical, warnings = [], []
    pages = 0
    known = {
        x['id']: x.get('category', 'سایر')
        for x in (previous or {}).get('items', [])
        if isinstance(x, dict) and 'id' in x
    }

    def call(url, deadline, **params):
        if time.monotonic() >= deadline:
            raise TimeoutError('Scan budget exhausted')
        if fetch is get:
            return fetch(url, _deadline=deadline, **params)
        return fetch(url, **params)

    def collect(products, category=None, enrich=False):
        for product in products:
            pid = number(product.get('id'))
            if pid > 0:
                inspected.add(pid)
            c = card(product, minimum)
            if not c:
                continue
            if enrich:
                if pid in found and category:
                    found[pid]['category'] = category
                continue
            if pid not in found or c['discount'] > found[pid]['discount']:
                c['category'] = category or found.get(pid, {}).get('category') or known.get(pid, 'سایر')
                found[pid] = c
            elif category:
                found[pid]['category'] = category

    def walk(deadline, category=0, title=None, enrich=False):
        nonlocal pages
        seen = set()
        previous_max = 101
        ordered = True
        page = 1
        while page <= 500:
            params = {'no_widgets': 1, 'page': page, 'sort': 26}
            if category:
                params['category_ids'] = category
            # Live listings can shift between page requests. Re-read the same
            # page before abandoning an otherwise healthy scan.
            for page_attempt in range(3):
                d = listing(call(BASE, deadline, **params))
                pager, products = d['pager'], rows(d)
                if any(not str(pager.get(k)).isdigit() for k in ('current_page', 'total_pages', 'total_items')):
                    raise ValueError('Missing or invalid pagination metadata')
                current = number(pager.get('current_page'))
                total = number(pager.get('total_pages'))
                items = number(pager.get('total_items'))
                slots = number(pager.get('total_slots')) or 20
                ids = [number(p.get('id')) for p in products]
                valid_page = current == page and total >= 0 and not (not products and items > 0)
                valid_ids = all(x > 0 for x in ids) and len(set(ids)) == len(ids) and not seen.intersection(ids)
                if valid_page and valid_ids:
                    break
                print(f'Retrying inconsistent page {page}, attempt {page_attempt+1}/3', flush=True)
            else:
                raise ValueError(f'Incomplete or overlapping page {page} after 3 attempts')
            seen.update(ids)
            pages += 1
            collect(products, title, enrich)

            raw = [(p.get('price') or (p.get('default_variant') or {}).get('price') or {}).get('discount_percent') for p in products]
            ds = [number(v) for v in raw]
            valid = all(str(v).isdigit() and 0 <= number(v) <= 100 for v in raw)
            ordered = ordered and d.get('sort', {}).get('default') == 26 and bool(ds) and valid and ds == sorted(ds, reverse=True) and ds[0] <= previous_max
            if ds:
                previous_max = ds[-1]

            print(f'Page {page}/{max(total,1)} category={category} deals={len(found)}', flush=True)

            if ordered and ds and max(ds) < minimum:
                return False
            if page >= max(total, 1):
                return items > total * slots
            page += 1
        raise ValueError('Unexpected page count')

    def categories(deadline):
        data = call(CAT, deadline)
        if not isinstance(data, list) or not any(isinstance(c, dict) and number(c.get('id')) > 0 for c in data):
            raise ValueError('Invalid categories')
        return [c for c in data if isinstance(c, dict) and number(c.get('id')) > 0 and
                (c.get('max_discount') is None or number(c['max_discount']) >= minimum)]

    try:
        capped = walk(time.monotonic()+240)
    except Exception as exc:
        critical.append('Main listing: ' + str(exc))
        capped = None

    if capped is True:
        deadline = time.monotonic()+120
        try:
            for c in categories(deadline):
                if walk(deadline, number(c['id']), str(c.get('title') or c['id'])):
                    critical.append('Category capped: ' + str(c['id']))
        except Exception as exc:
            critical.append('Category coverage: ' + str(exc))

    if not critical:
        for shelf in SHELVES:
            deadline = time.monotonic()+12
            try:
                data = call(BASE, deadline, carousel=shelf)
                products = data['data']['products']
                if not isinstance(products, list):
                    raise ValueError('Invalid shelf products')
                collect(products)
            except Exception as exc:
                warnings.append(shelf + ': ' + str(exc))

    # Categorization is optional when main coverage is complete.
    if capped is False and not critical and any(x['category'] == 'سایر' for x in found.values()):
        deadline = time.monotonic()+45
        try:
            for c in categories(deadline):
                if not any(x['category'] == 'سایر' for x in found.values()):
                    break
                walk(deadline, number(c['id']), str(c.get('title') or c['id']), True)
        except Exception as exc:
            warnings.append('Category enrichment: ' + str(exc))

    return sorted(found.values(), key=lambda x: (-x['discount'], x['now'])), len(inspected), pages, critical, warnings


def choose_snapshot(previous, items, inspected, pages, critical, warnings, stamp):
    healthy = previous.get('updated_at') and (
        previous.get('status') in ('ok', 'stale') or previous.get('complete_main') is True
    )
    if not items and previous.get('items'):
        critical = [*critical, 'Unexpected empty result']

    if critical and (healthy or previous.get('items')):
        return {
            **previous,
            'status': 'stale',
            'attempted_at': stamp,
            'error': 'دریافت جدید ناقص بود؛ آخرین فهرست ثبت‌شده نمایش داده می‌شود و ممکن است قدیمی باشد.'
        }

    return {
        'items': items,
        'inspected': inspected,
        'pages': pages,
        'updated_at': stamp if pages else None,
        'attempted_at': stamp,
        'complete_main': not critical,
        'status': 'partial' if critical or warnings else 'ok',
        'error': (
            'فهرست اصلی ناقص است؛ احتمال کمبود محصولات وجود دارد.' if critical else
            'فهرست اصلی به‌روز است؛ بعضی دسته‌بندی‌ها یا بخش‌های فرعی کامل بررسی نشدند.' if warnings else ''
        )
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    if args.probe:
        d = listing(get(BASE, no_widgets=1, page=1, sort=26))
        print('LIVE', d['pager'], len(rows(d)))
        return

    path = Path(__file__).parent/'docs'/'deals.json'
    previous = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    items, inspected, pages, critical, warnings = scan(60, previous=previous)
    stamp = datetime.datetime.now(datetime.timezone.utc).isoformat()
    output = choose_snapshot(previous, items, inspected, pages, critical, warnings, stamp)

    for note in critical + warnings:
        print('Warning:', note, flush=True)

    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(output, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    tmp.replace(path)
    print('Snapshot:', output['status'], len(output.get('items', [])), flush=True)

if __name__ == '__main__':
    main()
