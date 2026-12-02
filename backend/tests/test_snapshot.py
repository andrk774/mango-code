import base64
import pytest
from mango.snapshot import snapshot

class Source:
    token=''
    def __init__(self,mode='100644',content=b'print(1)',truncated=False):
        self.mode,self.content,self.truncated=mode,content,truncated
    async def request(self,method,path,**kwargs):
        if '/trees/' in path:
            return {'truncated':self.truncated,'tree':[{'type':'blob','path':'app.py','mode':self.mode,'sha':'b'*40}]}
        return {'content':base64.b64encode(self.content).decode()}

@pytest.mark.asyncio
async def test_snapshot_exact_content():
    assert await snapshot(Source(),'a/b','a'*40)=={'app.py':'print(1)'}

@pytest.mark.asyncio
@pytest.mark.parametrize('source',[Source(mode='120000'),Source(content=b'version https://git-lfs.github.com/spec/v1'),Source(truncated=True),Source(content=b'password=private')])
async def test_snapshot_rejects_unsupported_content(source):
    with pytest.raises(ValueError):
        await snapshot(source,'a/b','a'*40)

@pytest.mark.asyncio
async def test_snapshot_preserves_binary_and_executable_files():
    from mango.snapshot_entries import unpack, text_files, overlay
    binary=await snapshot(Source(content=b'\x89PNG\x00\xff'),'a/b','a'*40)
    assert unpack(binary['app.py'])==(b'\x89PNG\x00\xff',0o644)
    assert text_files(binary)=={}
    executable=await snapshot(Source(mode='100755'),'a/b','a'*40)
    assert unpack(executable['app.py'])==(b'print(1)',0o755)
    assert text_files(executable)=={'app.py':'print(1)'}
    assert unpack(overlay(executable,{'app.py':'print(2)'})['app.py'])==(b'print(2)',0o755)
