import importlib.util
import os
from pathlib import Path
import tempfile
from unittest.mock import patch


def test_openai_default_preserves_existing_secrets_and_never_echoes_key(capsys):
    source=Path(__file__).resolve().parents[1]/'configure_model.py'
    spec=importlib.util.spec_from_file_location('configure_model',source)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with tempfile.TemporaryDirectory() as directory:
        target=Path(directory)/'.env'
        target.write_text('OTHER_SECRET=preserve\nMODEL_NAME=previous\n',encoding='utf-8')
        with patch('sys.argv',['configure_model','--env-file',str(target)]), patch('builtins.input',side_effect=['','example-model','1','2']), patch('getpass.getpass',return_value='test-only-key'):
            module.main()
        content=target.read_text()
        assert 'OTHER_SECRET=preserve' in content
        assert 'MODEL_ENDPOINT=https://api.openai.com/v1' in content
        assert content.count('MODEL_NAME=')==1
        assert 'MODEL_CONFIGURED=true' in content
        assert 'test-only-key' not in capsys.readouterr().out
        if os.name=='nt':
            from mango.model_secret import load_key
            assert 'test-only-key' not in content
            assert 'MODEL_API_KEY=' not in content
            encrypted=Path(directory)/'.runtime/private/model-key.dpapi'
            assert 'test-only-key' not in encrypted.read_text()
            with patch.dict(os.environ,{'MODEL_API_KEY':'','MODEL_API_KEY_DPAPI':str(encrypted)}):
                assert load_key()=='test-only-key'


def test_local_configuration_removes_cloud_credentials_without_requesting_a_key(tmp_path):
    source=Path(__file__).resolve().parents[1]/'configure_model.py'
    spec=importlib.util.spec_from_file_location('configure_model',source)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    target=tmp_path/'.env'
    target.write_text('MODEL_API_KEY=previous\nMODEL_API_KEY_DPAPI=old\nOTHER=preserve\n')
    with patch('sys.argv',['configure_model','--provider','local','--env-file',str(target)]), patch('builtins.input',side_effect=['','local-model']), patch('getpass.getpass',side_effect=AssertionError('No key prompt')):
        module.main()
    content=target.read_text()
    assert 'previous' not in content and 'MODEL_API_KEY_DPAPI' not in content
    assert 'MODEL_PROVIDER=local' in content and 'MODEL_ENDPOINT=http://127.0.0.1:11434/v1' in content
    assert 'OTHER=preserve' in content
