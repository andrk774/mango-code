from datetime import date
import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location('image_gate',Path(__file__).parents[1]/'image_security_gate.py')
gate=importlib.util.module_from_spec(spec);spec.loader.exec_module(gate)
ID='sha256:'+'a'*64
def report(**changes):
    v={'VulnerabilityID':'CVE-2025-47273','PkgName':'setuptools','InstalledVersion':'70.3.0','Severity':'HIGH'};v.update(changes)
    return {'SchemaVersion':2,'Metadata':{'ImageID':ID},'Results':[{'Type':'python-pkg','Vulnerabilities':[v]}]}
PROOF={'setuptools_module':False,'package_index_files':[],'vendored_pkg_resources':True,'vendor_declares_70_3_0':True}
NOW=date(2026,12,2)
def test_unproved_or_present_code_blocks():
    for proof in (None,{},dict(PROOF,setuptools_module=True),dict(PROOF,package_index_files=['package_index.py'])):
        assert not gate.evaluate(report(),ID,proof,NOW)['passed']
def test_only_exact_proved_false_positive_is_allowed():
    assert gate.evaluate(report(),ID,PROOF,NOW)['passed']
    for changes in ({'VulnerabilityID':'new-CVE'},{'InstalledVersion':'70.3.1'},{'PkgName':'other'}):
        assert not gate.evaluate(report(**changes),ID,PROOF,NOW)['passed']
def test_exception_expires():
    assert not gate.evaluate(report(),ID,PROOF,date(2026,12,17))['passed']
def test_identity_and_report_errors_fail_closed():
    with pytest.raises(ValueError):gate.evaluate(report(),'sha256:'+'b'*64,PROOF,NOW)
    with pytest.raises(ValueError):gate.evaluate({'Metadata':{'ImageID':ID}},ID,PROOF,NOW)
def test_backports_require_exact_patch_proof_and_expire():
    vid='GHSA-8r27-mm5g-38ww'; package,version,_,sha=gate.BACKPORTS[vid]
    r=report(VulnerabilityID=vid,PkgName=package,InstalledVersion='v'+version)
    r['Results'][0]['Target']='usr/share/mango-security/bom.cdx.json'
    assert not gate.evaluate(r,ID,today=NOW)['passed']
    assert not gate.evaluate(r,ID,today=NOW,backport_proofs={vid:'bad'})['passed']
    assert gate.evaluate(r,ID,today=NOW,backport_proofs={vid:sha})['passed']
    assert not gate.evaluate(r,ID,today=date(2027,2,1),backport_proofs={vid:sha})['passed']
    r['Results'][0]['Target']='other/unpatched/binary'
    assert not gate.evaluate(r,ID,today=NOW,backport_proofs={vid:sha})['passed']
    r['Results'][0]['Vulnerabilities'][0]['VulnerabilityID']='new-CVE'
    assert not gate.evaluate(r,ID,today=NOW,backport_proofs={vid:sha})['passed']

def test_promzard_needs_a_matching_file_digest_path_and_version():
    vid='CVE-2026-127109'
    key='usr/local/lib/node_modules/npm/node_modules/promzard/package.json'
    r=report(VulnerabilityID=vid,PkgName='promzard',InstalledVersion='4.0.0',PkgPath=key)
    r['Results'][0].update(Type='node-pkg',Target='Node.js')
    now=date(2026,12,24)
    def decision(proof,day=now):
        return gate.evaluate(r,ID,today=day,backport_proofs={vid:proof})['passed']
    assert not decision(None)
    assert not decision('0'*64)
    assert decision(gate.PROMZARD_SHA256)
    assert not decision(gate.PROMZARD_SHA256,date(2027,2,1))
    for field,value in [('PkgPath','tmp/promzard/package.json'),('InstalledVersion','4.0.1'),('VulnerabilityID','another'),('PkgName','other')]:
        v=r['Results'][0]['Vulnerabilities'][0]
        original=v[field]
        v[field]=value
        assert not decision(gate.PROMZARD_SHA256)
        v[field]=original


def test_legacy_jose_proof_no_longer_accepted():
    vid='CVE-2026-116587'
    legacy='c1a58d2f5c3bdfb7172e8e609a0f1b759c774c0965821dea04fce8faa7917bdd'
    r=report(VulnerabilityID=vid,PkgName='github.com/go-jose/go-jose/v3',InstalledVersion='v3.0.5')
    r['Results'][0]['Target']='/usr/bin/caddy'
    assert not gate.evaluate(r,ID,today=NOW,backport_proofs={vid:legacy})['passed']


@pytest.mark.parametrize('kind', ['ar', 'promzard'])
def test_january_review_is_time_limited_and_only_covers_high(kind):
    if kind == 'ar':
        vid = 'GHSA-8r27-mm5g-38ww'
        package, version, target, digest = gate.BACKPORTS[vid]
        r = report(VulnerabilityID=vid, PkgName=package, InstalledVersion='v'+version)
        r['Results'][0].update(Type='gobinary', Target=target)
    else:
        vid, digest = gate.PROMZARD_CVE, gate.PROMZARD_SHA256
        r = report(VulnerabilityID=vid, PkgName='promzard', InstalledVersion='4.0.0',
                   PkgPath=gate.PROMZARD_DIR+'package.json')
        r['Results'][0].update(Type='node-pkg', Target='Node.js')

    def check(day, proof=digest):
        return gate.evaluate(r, ID, today=day, backport_proofs={vid: proof})

    reviewed = date(2027, 1, 2)
    assert not check(reviewed, 'wrong')['passed']
    assert check(reviewed)['passed']
    assert check(reviewed)['backport_review_due'] == '2027-01-31'
    assert check(date(2027, 1, 31))['passed']
    assert not check(date(2027, 2, 1))['passed']
    r['Results'][0]['Vulnerabilities'][0]['Severity'] = 'CRITICAL'
    assert not check(reviewed)['passed']
