"""Generate crawlable static HTML from the same snapshot used by the dashboard."""
import html
import json
import shutil
from pathlib import Path
from urllib.parse import urlparse

ROOT=Path(__file__).parent
SOURCE=ROOT/'docs'
OUT=ROOT/'_site'
BASE='https://sajjadkarbaschi-cpu.github.io/shekarchi/'

def esc(value):
    return html.escape(str(value),quote=True)

def fmt(value):
    return f'{int(value):,}'.translate(str.maketrans('0123456789,','۰۱۲۳۴۵۶۷۸۹٬'))

def static_cards(deals):
    cards=[]
    for item in deals.get('items',[])[:40]:
        try:
            pid=int(item['id']); now=int(item['now']); old=int(item['old']); off=int(item['discount'])
            if pid<=0 or not 60<=off<=100 or not 0<now<old:
                continue
            title=esc(item['title'])
            img=item.get('image','')
            photo=f'<img src="{esc(img)}" alt="{title}" loading="lazy">' if isinstance(img,str) and urlparse(img).scheme=='https' else ''
            cards.append(f'<article class="card"><div class="photo">{photo}</div><span class="pct">{fmt(off)}٪</span><div class="body"><h2>{title}</h2><del>{fmt(old)} تومان</del><strong>{fmt(now)} تومان</strong><small>قیمت و تخفیف اعلام‌شده در آخرین دریافت</small><a class="buy" href="https://www.digikala.com/product/dkp-{pid}/">مشاهده محصول در دیجی‌کالا</a></div></article>')
        except (ValueError,TypeError,KeyError):
            continue
    return '\n'.join(cards)

def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    shutil.copytree(SOURCE,OUT)
    data=json.loads((SOURCE/'deals.json').read_text(encoding='utf-8'))
    template=(SOURCE/'index.html').read_text(encoding='utf-8')
    rendered=template.replace('<!-- SEO_ITEMS -->',static_cards(data))
    (OUT/'index.html').write_text(rendered,encoding='utf-8')
    urls=[BASE,BASE+'guide/']
    (OUT/'sitemap.xml').write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'+''.join(f'<url><loc>{esc(u)}</loc></url>\n' for u in urls)+'</urlset>\n',encoding='utf-8')
    print('Built crawlable site:',len(data.get('items',[])),'deals in feed.')

if __name__=='__main__':
    build()
