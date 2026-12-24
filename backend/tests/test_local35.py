import asyncio
import pytest
from pydantic import ValidationError
from mango.main import NewTask
from mango.execution import execute_task

def test_local_budget(monkeypatch):
    data=dict(repo="o/repo",branch="main",kind="question",prompt="test",files=["code.py"])
    monkeypatch.setenv("MODEL_PROVIDER","local")
    assert NewTask(**data).budget == 0
    with pytest.raises(ValidationError): NewTask(**data,budget=-1)
    monkeypatch.setenv("MODEL_PROVIDER","openai")
    for d in [data,dict(data,budget=0)]:
        with pytest.raises(ValidationError): NewTask(**d)
    assert NewTask(**data,budget=.5).budget == .5
    assert NewTask(**dict(data,kind="ci")).budget == 0
    with pytest.raises(ValueError,match="локальную"):
        asyncio.run(execute_task(dict(data,budget=0,source_sha='a'*40),None,None))
