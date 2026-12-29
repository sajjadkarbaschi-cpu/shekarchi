import datetime as dt
import unittest
import os
import subprocess
import tempfile
from pathlib import Path
from collector import choose_snapshot, scan, CAT
from scripts.wait_for_artifact import matching_id, wait
from price_history import summarize, jalali_day

class ReliabilityTests(unittest.TestCase):
    def test_preserve_last_good(self):
        old = {'status':'ok','updated_at':'old','items':[{'id':1}]}
        result = choose_snapshot(old, [], 0, 0, ['API failed'], [], 'new')
        self.assertEqual(result['status'], 'stale')
        self.assertEqual(result['updated_at'], 'old')
        self.assertEqual(result['items'], old['items'])

    def test_optional_failure_updates(self):
        result = choose_snapshot({}, [{'id':2}], 2, 1, [], ['category failed'], 'new')
        self.assertTrue(result['complete_main'])
        self.assertEqual(result['updated_at'], 'new')
        self.assertEqual(result['status'], 'partial')

    def test_jalali_conversion(self):
        self.assertEqual(jalali_day(dt.date(2024,3,20)), '1403/01/01')

    def test_history(self):
        now = dt.datetime(2026,12,28,tzinfo=dt.timezone.utc)
        rows = [
            {'day':jalali_day(now.date()-dt.timedelta(days=i)),
             'selling_price':1000000,'is_marketable':True}
            for i in range(1,16)
        ]
        rows += [
            {'day':'2000/01/01','selling_price':1,'is_marketable':True},
            {'day':jalali_day(now.date()),'selling_price':1,'is_marketable':True}
        ]
        data = {'today':'2026-12-28','price_chart':[{'history':rows}]}
        result = summarize(data,now)
        self.assertEqual(result['status'],'ok')
        self.assertEqual(result['median'],100000)
        self.assertEqual(result['days'],15)

    def test_insufficient_history(self):
        now = dt.datetime(2026,12,28,tzinfo=dt.timezone.utc)
        data = {'today':'2026-12-28','price_chart':[{'history':[]}]}
        self.assertEqual(summarize(data,now)['status'],'insufficient')

def product(pid, discount=70):
    return {'id':pid,'status':'marketable','title':str(pid),
            'price':{'discount_percent':discount,'selling_price':1000,'rrp_price':4000}}


def page(n, products, total=2):
    return {'widgets':[{'type':'vertical_product_listing','data':{
        'pager':{'current_page':n,'total_pages':total,'total_items':4,'total_slots':2},
        'sort':{'default':26},
        'widgets':[{'type':'product','data':p} for p in products]
    }}]}


class CollectorTests(unittest.TestCase):
    def fake_fetch(self, repeated=False):
        calls=[]
        def fetch(url, **kwargs):
            if url == CAT:
                return [{'id':1, 'title':'دسته', 'max_discount':80}]
            if 'carousel' in kwargs:
                return {'data':{'products':[]}}
            if 'category_ids' in kwargs:
                return page(1,[product(1),product(2)],1)
            n=kwargs['page']
            calls.append(n)
            if n==1:
                return page(1,[product(1),product(2)])
            if repeated or calls.count(2)==1:
                return page(2,[product(2),product(3)])
            return page(2,[product(3),product(4,50)])
        return fetch,calls

    def test_overlap_retries_and_recovers(self):
        fetch,calls=self.fake_fetch()
        previous={'items':[{'id':i,'category':'دسته'} for i in range(1,5)]}
        items,_,_,errors,warnings=scan(60,fetch,previous)
        self.assertEqual(calls,[1,2,2])
        self.assertFalse(errors)
        self.assertFalse(warnings)
        self.assertEqual({p['id'] for p in items},{1,2,3})

    def test_persistent_overlap_is_critical(self):
        fetch,calls=self.fake_fetch(True)
        items,_,_,errors,_=scan(60,fetch)
        self.assertEqual(calls,[1,2,2,2])
        self.assertTrue(errors)
        old={'items':[{'id':99}],'status':'ok','updated_at':'old'}
        outcome=choose_snapshot(old,items,3,1,errors,[],'new')
        self.assertEqual(outcome['items'],old['items'])
        self.assertEqual(outcome['status'],'stale')

    def test_missing_pager_not_fresh(self):
        def fetch(url, **kwargs):
            d=page(1,[product(1)])
            del d['widgets'][0]['data']['pager']['total_pages']
            return d
        self.assertTrue(scan(60,fetch)[3])

    def test_partial_snapshot_not_erased(self):
        old={'items':[{'id':99}],'status':'partial','updated_at':'old'}
        result=choose_snapshot(old,[],0,0,['timeout'],[],'new')
        self.assertEqual(result['items'],old['items'])


class ArtifactTests(unittest.TestCase):
    def test_exact_name_id_and_expiry(self):
        artifact={'id':18112233929,'name':'github-pages-1','size_in_bytes':37632,'expired':False}
        payload={'artifacts':[dict(artifact,expired=True),artifact]}
        self.assertEqual(matching_id(payload,'github-pages-1','18112233929'),18112233929)
        self.assertIsNone(matching_id(payload,'github-pages-2'))
        self.assertIsNone(matching_id(payload,'github-pages-1','123'))
        self.assertIsNone(matching_id({'artifacts':[dict(artifact,size_in_bytes=0)]},'github-pages-1'))

    def test_wait_retries(self):
        responses=iter([{'artifacts':[]},{'artifacts':[{'name':'github-pages-1',
                     'id':42,'size_in_bytes':10,'expired':False}]}])
        delays=[]
        self.assertEqual(wait(lambda:next(responses),'github-pages-1',pause=delays.append),42)
        self.assertEqual(delays,[10])

    def test_wait_fails_when_missing(self):
        with self.assertRaises(RuntimeError):
            wait(lambda:{'artifacts':[]},'github-pages-1',attempts=2,pause=lambda x:None)


class MoreHistoryTests(unittest.TestCase):
    def test_conflicting_days_not_counted(self):
        now=dt.datetime(2026,12,29,tzinfo=dt.timezone.utc)
        rows=[{'day':jalali_day(now.date()-dt.timedelta(days=i)),
                'selling_price':100000,'is_marketable':True} for i in range(1,15)]
        rows.append(dict(rows[0],selling_price=150000))
        self.assertEqual(summarize({'today':'2026-12-29','price_chart':[{'history':rows}]},now)['status'],'insufficient')

    def test_multi_series_not_single(self):
        now=dt.datetime(2026,12,29,tzinfo=dt.timezone.utc)
        rows=[{'day':jalali_day(now.date()-dt.timedelta(days=i)),
                'selling_price':100000,'is_marketable':True} for i in range(1,16)]
        result=summarize({'today':'2026-12-29','price_chart':[{'history':rows},{'history':rows}]},now)
        self.assertEqual(result['series_count'],2)
        self.assertEqual(result['status'],'ok')

    def test_stale_chart_rejected(self):
        now=dt.datetime(2026,12,29,tzinfo=dt.timezone.utc)
        with self.assertRaises(ValueError):
            summarize({'today':'2026-12-25','price_chart':[]},now)


class SnapshotGitTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.remote=self.root/'remote.git'
        self.local=self.root/'local'
        self.other=self.root/'other'
        self.script=Path(__file__).resolve().parents[1]/'scripts/save_snapshot.sh'
        self.git(self.root,'init','--bare','--initial-branch=main',str(self.remote))
        self.git(self.root,'clone',str(self.remote),str(self.local))
        self.configure(self.local)
        (self.local/'docs').mkdir()
        for f in ('deals.json','price-history.json'):
            (self.local/'docs'/f).write_text('{}')
        self.git(self.local,'add','.')
        self.git(self.local,'commit','-m','initial')
        self.git(self.local,'push','origin','main')
        self.git(self.root,'clone',str(self.remote),str(self.other))
        self.configure(self.other)

    def git(self, cwd, *args):
        return subprocess.check_output(['git',*args],cwd=cwd,stderr=subprocess.STDOUT,text=True).strip()

    def configure(self, cwd):
        self.git(cwd,'config','user.name','Test')
        self.git(cwd,'config','user.email','test@example.invalid')

    def save(self):
        output=self.root/'output'
        env={**os.environ,'GITHUB_OUTPUT':str(output)}
        proc=subprocess.run(['bash',str(self.script)],cwd=self.local,env=env,
                            capture_output=True,text=True)
        return proc, output.read_text() if output.exists() else ''

    def test_normal_snapshot_push(self):
        (self.local/'docs/deals.json').write_text('{"items":[1]}')
        proc,output=self.save()
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertIn('publish=true', output)
        self.assertEqual(self.git(self.remote,'rev-parse','main'),self.git(self.local,'rev-parse','HEAD'))

    def test_newer_revision_is_not_overwritten(self):
        (self.other/'readme').write_text('new source')
        self.git(self.other,'add','readme')
        self.git(self.other,'commit','-m','new code')
        self.git(self.other,'push','origin','main')
        (self.local/'docs/deals.json').write_text('{"older":true}')
        proc,output=self.save()
        self.assertEqual(proc.returncode,0,proc.stderr)
        self.assertIn('publish=false',output)
        self.assertEqual(self.git(self.remote,'rev-parse','main'),self.git(self.other,'rev-parse','HEAD'))

    def test_unrelated_push_failure_remains_failure(self):
        hook=self.remote/'hooks/pre-receive'
        hook.write_text('#!/bin/sh\nexit 1\n')
        hook.chmod(0o755)
        (self.local/'docs/deals.json').write_text('{"items":[2]}')
        proc,output=self.save()
        self.assertNotEqual(proc.returncode,0)
        self.assertNotIn('publish=true',output)


if __name__ == '__main__':
    unittest.main()
