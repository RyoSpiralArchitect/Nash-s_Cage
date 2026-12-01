import copy
import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

def load(name):
    s=importlib.util.spec_from_file_location('followup_'+name,Path(__file__).with_name(name+'.py'))
    m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
r=load('run');a=load('audit')

class HarnessTests(unittest.TestCase):
    def test_json_rejects_duplicate_nonfinite(self):
        for x in ('{"a":1,"a":2}','{"a":NaN}','[1e999]','Infinity'):
            with self.assertRaises(ValueError):r.decode(x)
    def test_plan_exact_schema(self):
        for study in r.STUDIES:
            self.assertEqual(r.plan(study),r.module(study).spec())
            with patch.object(r,'decode',return_value=r.module(study).spec()|{'extra':1}):
                with self.assertRaises(ValueError):r.plan(study)
    def test_output_collision_and_symlink(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve();r.write(p/'x',b'x')
            with self.assertRaises(FileExistsError):r.write(p/'x',b'y')
            (p/'link').symlink_to(p/'x')
            with self.assertRaises(ValueError):r.read(p/'link')
    def test_smoke_independent_recount_and_determinism(self):
        for study in r.STUDIES:
            with tempfile.TemporaryDirectory() as d:
                parent=Path(d).resolve();p=r.plan(study)
                for name in ('one','two'):
                    out=parent/name;out.mkdir();r.write(out/'plan.json',r.encode(p));r.generate(study,'smoke',out,p)
                    self.assertEqual(a.audit(out)['status'],'PASS')
                for name in r.DATA:self.assertEqual(r.sha(parent/'one'/name),r.sha(parent/'two'/name))
    def test_auditor_detects_waiting_floor_and_metric_corruption(self):
        m=r.module(r.STUDIES[0]);w=next(m.worlds())[1];v=m.simulate(w,m.BASE)
        bad=copy.deepcopy(v);next(e for e in bad['events'] if e['kind']=='state')['protected_floor']=0
        with self.assertRaises(AssertionError):a.wait_metrics(w,m.PROFILES[m.BASE],bad)
        self.assertEqual(a.wait_metrics(w,m.PROFILES[m.BASE],v),v['metrics'])
    def test_auditor_detects_capacity_charge_and_timing(self):
        m=r.module(r.STUDIES[1]);w={'B':10,'w':2,'D':7,'L':1,'q':1};v=m.simulate(w,'a0_ready','primary')
        for kind,field,value in (('start','charged',1),('finish','t',0)):
            bad=copy.deepcopy(v);next(e for e in bad['events'] if e['kind']==kind and e.get('phase')=='review')[field]=value
            with self.assertRaises(AssertionError):a.access_metrics(w,m.PROFILES['a0_ready'],bad)
    def test_qualification_gate_requires_full_legacy_and_embedding(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d).resolve()/'reg';p.write_text('engineering',encoding='utf-8')
            good={'format':'components-qualification/v1','status':'PASS','inputs':{},'registration_sha256':r.sha(p),'legacy_worlds':18432,'legacy_profiles_per_world':3,'legacy_self_embedding_pairs':147456}
            r.check_qualification(good,{'inputs':{}},p)
            for k,v in (('legacy_worlds',1),('status','FAIL'),('legacy_profiles_per_world',2),('legacy_self_embedding_pairs',0)):
                with self.assertRaises(ValueError):r.check_qualification(good|{k:v},{'inputs':{}},p)
    def test_invalid_phase(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):r.generate(r.STUDIES[1],'partial',Path(d).resolve(),r.plan(r.STUDIES[1]))
    def test_receipt_and_closure_fail_closed(self):
        study=r.STUDIES[1]
        with tempfile.TemporaryDirectory() as d:
            root=Path(d).resolve();reg=root/'reg';out=root/'out'
            # Engineering fixture: freeze hashes are genuine, Git cleanliness is
            # mocked only here because the source is not yet committed in tests.
            with patch.object(r.subprocess,'check_output',side_effect=['0'*40,'']):r.freeze(study,reg)
            r.run(study,reg/'registration.json','smoke',out)
            self.assertEqual(r.verify(out,True)['status'],'PASS')
            r.write(out/'unexpected',b'bad')
            with self.assertRaises(ValueError):r.verify(out)
            (out/'unexpected').unlink()
            receipt=r.decode(r.read(out/'receipt.json'))
            (out/'summary.json').write_bytes(b'{}')
            with self.assertRaises(ValueError):r.verify(out)
            # Rehashing a false summary cannot make the independent recount pass.
            receipt['outputs']['summary.json']=r.sha(out/'summary.json')
            (out/'receipt.json').write_bytes(r.encode(receipt))
            with self.assertRaises((AssertionError,KeyError)):a.audit(out)
    def test_registration_source_drift(self):
        study=r.STUDIES[1]
        with tempfile.TemporaryDirectory() as d:
            out=Path(d).resolve()/'reg'
            with patch.object(r.subprocess,'check_output',side_effect=['0'*40,'']):r.freeze(study,out)
            with patch.object(r,'inputs',return_value={}):
                with self.assertRaises(ValueError):r.registration(out/'registration.json',study)
    def test_dirty_source_cannot_freeze(self):
        with tempfile.TemporaryDirectory() as d:
            with patch.object(r.subprocess,'check_output',side_effect=['0'*40,'?? source.py']):
                with self.assertRaises(ValueError):r.freeze(r.STUDIES[1],Path(d).resolve()/'reg')
    def test_nested_limits_never_raise_inherited_caps(self):
        with patch.object(r.platform,'system',return_value='Linux'),patch.object(r.resource,'getrlimit',return_value=(256,256)),patch.object(r.resource,'setrlimit') as setlimit:
            r.limits(r.module(r.STUDIES[0]).spec())
            self.assertEqual(len(setlimit.call_args_list),3)
            self.assertTrue(all(call.args[1]==(256,256) for call in setlimit.call_args_list))

if __name__=='__main__':unittest.main()
