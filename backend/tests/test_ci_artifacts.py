import base64
import json
import os
import unittest
from unittest.mock import patch
from mango.sandbox import Sandbox, parse_artifacts

class ArtifactValidationTests(unittest.TestCase):
    def test_limits_names_and_untrusted_metadata(self):
        artifact={'name':'report.txt','base64':base64.b64encode(b'ok').decode(),'size':999,'passed':True}
        self.assertEqual(parse_artifacts('MARK'+json.dumps([artifact]),'MARK'),[{'name':'report.txt','base64':'b2s=','size':2}])
        for name,content in [('../escape',b'ok'),('big',b'x'*16385)]:
            self.assertEqual(parse_artifacts('MARK'+json.dumps([{'name':name,'base64':base64.b64encode(content).decode()}]),'MARK'),[])
        self.assertEqual(parse_artifacts('MARK'+json.dumps([artifact]*9),'MARK'),[])
        self.assertEqual(parse_artifacts('bad json','MARK'),[])

    def test_images_are_operator_configured_immutable_and_allowlisted(self):
        with self.assertRaises(ValueError):Sandbox(runtime='arbitrary')
        with self.assertRaises(ValueError):Sandbox(image='python:latest')
        with patch.dict(os.environ,{'MANGO_CI_NODE_IMAGE':'sha256:'+'a'*64}):
            self.assertEqual(Sandbox(runtime='node').image,'sha256:'+'a'*64)

@unittest.skipUnless(os.getenv('RUN_DOCKER_TESTS')=='1','Requires real Docker')
class ArtifactIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_artifacts_bounds_symlinks_and_nonzero_exit(self):
        source="""from pathlib import Path
p=Path('.mango-artifacts');p.mkdir()
(p/'report.txt').write_text('report-ok')
(p/'huge.txt').write_bytes(b'x'*17000)
(p/'secret.txt').symlink_to('/etc/passwd')
print('x'*70000)
raise SystemExit(3)
"""
        result=await Sandbox(timeout=20).run({'test.py':source},['python','test.py'],'a'*40)
        self.assertFalse(result['passed'])
        self.assertEqual(result['exit_code'],3)
        self.assertTrue(result['log_truncated'])
        self.assertEqual([a['name'] for a in result['artifacts']],['report.txt'])

    async def test_configured_runtimes(self):
        for runtime,files,command in [
            ('node',{'test.js':'console.log("node-ok")'},['node','test.js']),
            ('go',{'main.go':'package main\nimport "fmt"\nfunc main(){fmt.Println("go-ok")}'},['go','run','main.go'])]:
            if not os.getenv('MANGO_CI_'+runtime.upper()+'_IMAGE'):
                self.skipTest('Trusted runtime images not configured')
            result=await Sandbox(runtime=runtime,timeout=120).run(files,command,'b'*40)
            self.assertTrue(result['passed'],result['log'])
            self.assertIn(runtime+'-ok',result['log'])

    async def test_npm_patched_archive_libraries_offline(self):
        if not os.getenv('MANGO_CI_NODE_IMAGE'):
            self.skipTest('Trusted Node image not configured')
        source = '''import subprocess
for args in [
 ['npm','pack','./vendor','--ignore-scripts','--offline'],
 ['npm','install','./mango-fixture-lib-1.0.0.tgz','--ignore-scripts','--offline','--no-package-lock'],
 ['npm','test','--offline']
]:
 subprocess.run(args,check=True,timeout=35)
'''
        files={
            'check.py':source,
            'package.json':json.dumps({'name':'mango-fixture-app','version':'1.0.0','scripts':{'test':'node test.js'}}),
            'test.js':'if(require("mango-fixture-lib")!==42)throw Error("wrong module");console.log("npm-offline-ok");',
            'vendor/package.json':json.dumps({'name':'mango-fixture-lib','version':'1.0.0','main':'index.js'}),
            'vendor/index.js':'module.exports=42;'
        }
        result=await Sandbox(runtime='node',timeout=115).run(files,['python','check.py'],'c'*40)
        self.assertTrue(result['passed'],result['log'])
        self.assertIn('npm-offline-ok',result['log'])
