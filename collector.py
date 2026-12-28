#!/usr/bin/env python3
import argparse, datetime, http.cookiejar, json, time
from pathlib import Path
from urllib.request import build_opener, HTTPCookieProcessor, Request
from urllib.parse import urlencode, urlparse

BASE='https://api.digikala.com/amazing/v1/page/0'
SITE='https://www.digikala.com'
CAT='https://api.digikala.com/amazing/v1/categories'
SHELVES=['running_out_incredible_products','lightening_deal_products','fresh_incredible_products','deal_of_the_day_products']
OPENER=build_opener(HTTPCookieProcessor(http.cookiejar.CookieJar()))

def get(url, **params):
    if params: url += '?' + urlencode(params)
    time.sleep(1.0)
    req=Request(url, headers={'Accept':'application/json','Referer':SITE+'/incredible-offers/','User-Agent':'DigikalaLocalDashboard/1.0'})
    with OPENER.open(req, timeout=25) as r:
        obj=json.load(r)
    if not isinstance(obj,dict) or obj.get('status',200)!=200 or 'data' not in obj:
        raise ValueError('پاسخ غیرمنتظره API')
    return obj['data']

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
    if p.get('status')!='marketable' or p.get('show_add_to_cart') is False or not (pid and now>0 and old>now and minimum<=discount<=100): return None
    if price.get('is_incredible') is False: return None
    img=p.get('image') or (p.get('images') or {}).get('main') or ''
    if isinstance(img,dict): img=img.get('url') or ''
    if isinstance(img,list): img=img[0] if img else ''
    if not isinstance(img,str) or urlparse(img).scheme!='https': img=''
    return dict(id=pid,title=str(p.get('title_fa') or p.get('title') or 'کالا'),discount=discount,now=now//10,old=old//10,image=img,url=f'{SITE}/product/dkp-{pid}/')

def scan(minimum, fetch=get):
    found={}; inspected=set(); notes=[]; pages=0
    def collect(products, category_name=None):
        for p in products:
            if not isinstance(p,dict): continue
            pid=number(p.get('id'))
            if pid: inspected.add(pid)
            c=card(p,minimum)
            if c:
                if pid not in found or c['discount']>found[pid]['discount']:
                    c['category']=category_name or found.get(pid,{}).get('category','سایر')
                    found[pid]=c
                elif category_name: found[pid]['category']=category_name
    def walk(category=0, category_name=None):
        nonlocal pages
        page=1; last=None; previous_max=101; ordered=True
        while True:
            params={'no_widgets':1,'page':page,'sort':26}
            if category: params['category_ids']=category
            d=listing(fetch(BASE,**params)); pager=d['pager']; products=rows(d)
            current=number(pager.get('current_page')); total=number(pager.get('total_pages')); items=number(pager.get('total_items')); slots=number(pager.get('total_slots')) or 20
            if current!=page or total<0 or (not products and items>0): raise ValueError(f'صفحه {page} ناقص یا تکراری است')
            ids=tuple(p.get('id') for p in products)
            if ids and ids==last: raise ValueError('API صفحه تکراری فرستاد')
            last=ids; pages+=1; collect(products,category_name)
            ds=[number((p.get('price') or {}).get('discount_percent')) for p in products]
            ordered=ordered and d.get('sort',{}).get('default')==26 and bool(ds) and all(0<=v<=100 for v in ds) and ds==sorted(ds,reverse=True) and ds[0]<=previous_max
            if ds: previous_max=ds[-1]
            print(f'صفحه {page}/{max(total,1)} | دسته {category or "همه"} | {len(found)} تخفیف',flush=True)
            if ordered and ds and max(ds)<minimum: return False
            if page>=max(total,1): return items>total*slots if items else False
            page+=1
            if page>500: raise ValueError('تعداد صفحات غیرمنتظره است')
    try:
        capped=walk()
        categories=fetch(CAT)
        if not isinstance(categories,list) or not any(isinstance(c,dict) and number(c.get('id'))>0 for c in categories): raise ValueError('دسته‌بندی‌ها دریافت نشدند')
        for c in categories:
            if not isinstance(c,dict): continue
            cid=number(c.get('id'))
            if cid and (c.get('max_discount') is None or number(c.get('max_discount'))>=minimum):
                if walk(cid,str(c.get('title') or cid)): notes.append('سقف صفحات دسته '+str(c.get('title') or cid))
    except Exception as e:
        notes.append('فهرست اصلی کامل نشد: '+str(e))
    for shelf in SHELVES:
        try:
            data=fetch(BASE,carousel=shelf)
            if not isinstance(data,dict) or not isinstance(data.get('data'),dict): raise ValueError('ساختار بخش تغییر کرده')
            products=data['data'].get('products',[])
            if not isinstance(products,list): raise ValueError('فهرست نامعتبر')
            collect(products)
        except Exception as e: notes.append(shelf+': '+str(e))
    return sorted(found.values(),key=lambda x:(-x['discount'],x['now'])),len(inspected),pages,notes


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--probe', action='store_true')
    args = parser.parse_args()
    if args.probe:
        d=listing(get(BASE,no_widgets=1,page=1,sort=26))
        print('LIVE',d['pager'],len(rows(d)), 'eligible:',sum(card(p,60) is not None for p in rows(d)))
        return
    path=Path(__file__).parent/'docs'/'deals.json'
    previous=json.loads(path.read_text()) if path.exists() else {}
    stamp=datetime.datetime.now(datetime.timezone.utc).isoformat()
    items,inspected,pages,notes=scan(60)
    if notes and previous.get('updated_at') and previous.get('status') in ('ok','stale'):
        output={**previous,'status':'stale','attempted_at':stamp,'error':'آخرین دریافت کامل نشد؛ اطلاعات آخرین اجرای موفق نمایش داده می‌شود.'}
    else:
        output={'items':items,'inspected':inspected,'pages':pages,'updated_at':stamp if pages else None,'attempted_at':stamp,'status':'partial' if notes else 'ok','error':'دریافت ناقص است؛ ممکن است برخی محصولات نمایش داده نشوند.' if notes else ''}
    path.write_text(json.dumps(output,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print('Snapshot:',output['status'],len(output.get('items',[])))
if __name__=='__main__': main()
