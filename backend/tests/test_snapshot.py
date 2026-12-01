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
@pytest.mark.parametrize('source',[Source(mode='120000'),Source(content=b'\x00'),Source(truncated=True),Source(content=b'password=private')])
async def test_snapshot_rejects_unsupported_content(source):
    with pytest.raises(ValueError):
        await snapshot(source,'a/b','a'*40)
