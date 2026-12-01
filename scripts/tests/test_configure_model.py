import importlib.util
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
