import importlib.util
import os
from pathlib import Path
import subprocess
import uuid
import pytest


@pytest.mark.skipif(os.getenv('RUN_DOCKER_TESTS')!='1',reason='Requires real Docker and configured immutable Python runtime')
def test_configured_runtime_survives_removal_of_mutable_build_tag():
    spec=importlib.util.spec_from_file_location('build_ci_images',Path(__file__).resolve().parents[1]/'build_ci_images.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    docker=os.getenv('DOCKER_BIN','docker');source=os.environ['SANDBOX_IMAGE']
    repository='mango-pin-test-'+uuid.uuid4().hex
    alias=repository+':current';locked=None
    try:
        subprocess.run([docker,'tag',source,alias],check=True,capture_output=True)
        pinned=module.pin(docker,alias);locked=repository+':locked-'+pinned.split(':')[1]
        subprocess.run([docker,'image','rm',alias],check=True,capture_output=True)
        result=subprocess.run([docker,'run','--rm','--pull=never','--network','none',pinned,'python','-c','print("retained")'],check=True,capture_output=True,text=True)
        assert result.stdout.strip()=='retained'
    finally:
        for tag in (alias,locked):
            if tag:subprocess.run([docker,'image','rm',tag],capture_output=True)
