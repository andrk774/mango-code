"""Fail on HIGH/CRITICAL; verify one known component-name false positive.

No wildcard CVE suppression, --ignore-unfixed or trusted image tags. The report
and runtime probe must refer to the same immutable image ID. Raw findings stay.
"""
import argparse
from datetime import date
import json
import re
import subprocess
from pathlib import Path

# Recheck upstream releases and both source fixes before accepting a new window.
BACKPORT_REVIEW_DUE = date(2027, 1, 31)
BACKPORTS={
 'GHSA-8r27-mm5g-38ww':('github.com/blakesmith/ar','0.0.0-20190502131153-809d4375e1fb','/app/gitea/gitea','7b78a0b74b53fd3f2104ae0b9ed3733ce348b107faa34db1fc849ee65cf692fb'),
}

# This digest is for the patched file, not the version or a label.
PROMZARD_SHA256='dbce65b4068cd5c93b10f44c90d03c6e3bf4f8261faaec8596a55478f2cdf770'
PROMZARD_DIR='usr/local/lib/node_modules/npm/node_modules/promzard/'
PROMZARD_CVE='CVE-2026-127109'

PROBE = r'''
import importlib.util,json,pathlib,zipfile
root=pathlib.Path('/usr/local/lib/python3.12')
hits=[str(p) for p in root.rglob('package_index.py')]
for p in root.rglob('*.whl'):
    with zipfile.ZipFile(p) as z:
        hits.extend(str(p)+':'+n for n in z.namelist() if n.endswith('package_index.py'))
vendor=root/'site-packages/pip/_vendor/vendor.txt'
data=vendor.read_text() if vendor.exists() else ''
print(json.dumps({'setuptools_module':importlib.util.find_spec('setuptools') is not None,
 'package_index_files':hits,'vendored_pkg_resources':(root/'site-packages/pip/_vendor/pkg_resources/__init__.py').is_file(),
 'vendor_declares_70_3_0':'setuptools==70.3.0' in data}))
'''

def evaluate(report, image_id, proof=None, today=None, backport_proofs=None):
    today = today or date.today()
    if report.get('Metadata', {}).get('ImageID') != image_id:
        raise ValueError('Trivy report does not match inspected immutable image')
    if report.get('SchemaVersion') != 2 or not isinstance(report.get('Results'), list) or not report['Results']:
        raise ValueError('Incomplete Trivy report')
    within_review = today <= BACKPORT_REVIEW_DUE
    blocked=[]; excluded=[]; backported=[]
    for section in report['Results']:
        for v in section.get('Vulnerabilities') or []:
            if v.get('Severity') not in ('HIGH','CRITICAL'): continue
            false_positive=(
                v.get('VulnerabilityID')=='CVE-2025-47273'
                and v.get('PkgName')=='setuptools' and v.get('InstalledVersion')=='70.3.0'
                and section.get('Type')=='python-pkg'
                and today <= date(2026,12,16)
                and proof == {'setuptools_module':False,'package_index_files':[],
                              'vendored_pkg_resources':True,'vendor_declares_70_3_0':True})
            item={k:v.get(k) for k in ('VulnerabilityID','PkgName','InstalledVersion','Severity')}
            patch=BACKPORTS.get(v.get('VulnerabilityID'))
            fixed=bool(patch and within_review and v.get('Severity')=='HIGH' and v.get('PkgName')==patch[0]
                and v.get('InstalledVersion','').removeprefix('v')==patch[1]
                and section.get('Target','').lstrip('/') in (patch[2].lstrip('/'),'usr/share/mango-security/bom.cdx.json')
                and (backport_proofs or {}).get(v['VulnerabilityID'])==patch[3])
            if (within_review and v.get('Severity')=='HIGH' and v.get('VulnerabilityID')==PROMZARD_CVE
                    and v.get('PkgName')=='promzard' and v.get('InstalledVersion')=='4.0.0'
                    and section.get('Type')=='node-pkg' and section.get('Target')=='Node.js'
                    and v.get('PkgPath')==PROMZARD_DIR+'package.json'
                    and (backport_proofs or {}).get(PROMZARD_CVE)==PROMZARD_SHA256):
                fixed=True
            (excluded if false_positive else backported if fixed else blocked).append(item)
    return {'passed':not blocked,'blocked':blocked,'verified_false_positives':excluded,
            'verified_backports':backported,'backport_proofs':backport_proofs or {},
            'probe':proof,'exception_expires':'2026-12-16','backport_review_due':BACKPORT_REVIEW_DUE.isoformat(),'image_id':image_id}

def main():
    p=argparse.ArgumentParser();p.add_argument('report');p.add_argument('image');p.add_argument('--output',required=True);p.add_argument('--docker',default='docker');a=p.parse_args()
    image_id=subprocess.check_output([a.docker,'image','inspect','--format','{{.Id}}',a.image],text=True).strip()
    if not re.fullmatch(r'sha256:[0-9a-f]{64}',image_id):raise ValueError('Invalid image ID')
    report=json.loads(Path(a.report).read_text(encoding='utf-8-sig'))
    matches=[v for s in report.get('Results',[]) for v in s.get('Vulnerabilities') or [] if v.get('VulnerabilityID')=='CVE-2025-47273' and v.get('PkgName')=='setuptools' and v.get('InstalledVersion')=='70.3.0']
    proof=None
    if matches:
        result=subprocess.run([a.docker,'run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65534:65534','--memory','128m','--pids-limit','32','--entrypoint','python',image_id,'-I','-c',PROBE],capture_output=True,text=True,timeout=60)
        if result.returncode==0:proof=json.loads(result.stdout)
    backport_proofs={}
    present={v.get('VulnerabilityID') for s in report.get('Results',[]) for v in s.get('Vulnerabilities') or []}
    if PROMZARD_CVE in present:
        target='/'+PROMZARD_DIR+'lib/index.js'
        result=subprocess.run([a.docker,'run','--rm','--pull','never','--network','none',
            '--read-only','--cap-drop','ALL','--security-opt','no-new-privileges',
            '--user','65534:65534','--entrypoint','sha256sum',image_id,target],
            capture_output=True,text=True,timeout=30)
        if result.returncode==0 and result.stdout.split()==[PROMZARD_SHA256,target]:
            backport_proofs[PROMZARD_CVE]=PROMZARD_SHA256
    for vid,(_,_,binary,expected_patch) in BACKPORTS.items():
        if vid not in present:continue
        command=[a.docker,'run','--rm','--pull','never','--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--user','65534:65534','--entrypoint']
        actual=subprocess.run(command+['sha256sum',image_id,binary,'/usr/share/mango-security/source.patch'],capture_output=True,text=True,timeout=30)
        recorded=subprocess.run(command+['cat',image_id,'/usr/share/mango-security/attestation.sha256'],capture_output=True,text=True,timeout=30)
        if actual.returncode==recorded.returncode==0 and actual.stdout==recorded.stdout:
            lines=actual.stdout.splitlines()
            if len(lines)==2 and lines[1].split()[0]==expected_patch:backport_proofs[vid]=expected_patch
    decision=evaluate(report,image_id,proof,backport_proofs=backport_proofs)
    Path(a.output).write_text(json.dumps(decision,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'passed':decision['passed'],'blocked':len(decision['blocked']),'verified_false_positives':len(decision['verified_false_positives']),'verified_backports':len(decision['verified_backports'])}))
    raise SystemExit(0 if decision['passed'] else 1)

if __name__=='__main__': main()
