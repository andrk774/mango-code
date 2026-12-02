"""Configure a worker's OpenAI-compatible model; prompts never echo API keys."""
import argparse
import getpass
import math
import os
import sys
from pathlib import Path
from urllib.parse import urlsplit


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file',type=Path,default=Path(__file__).resolve().parents[1]/'.env')
    args=parser.parse_args()
    endpoint=input('API endpoint [https://api.openai.com/v1]: ').strip() or 'https://api.openai.com/v1'
    parsed=urlsplit(endpoint)
    if parsed.scheme!='https' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        parser.error('Use an HTTPS endpoint without credentials/query/fragment')
    model=input('Model identifier: ').strip()
    incoming=float(input('Input price ceiling USD per million tokens: '))
    outgoing=float(input('Output price ceiling USD per million tokens: '))
    if not model or not all(math.isfinite(v) and v>=0 for v in (incoming,outgoing)):
        parser.error('Model and finite nonnegative prices required')
    key=getpass.getpass('API key (hidden): ').strip()
    updates={'MODEL_ENDPOINT':endpoint.rstrip('/'),'MODEL_NAME':model,'MODEL_API_KEY':key,
             'MODEL_INPUT_USD_PER_MILLION':str(incoming),'MODEL_OUTPUT_USD_PER_MILLION':str(outgoing),
             'MODEL_CONFIGURED':'true'}
    if not key or any('\n' in value or '\r' in value or '\x00' in value for value in updates.values()):
        parser.error('Empty key or invalid control character')
    # Keep values compatible with Compose and the worker's plain env-file loader.
    if any(any(char in value for char in ("'", '"', '$', '#', ' ')) for value in updates.values()):
        parser.error('Quoted or expanded values require operator-managed environment configuration')
    if os.name == 'nt':
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
        from mango.model_secret import save_key
        location=args.env_file.resolve().parent/'.runtime/private/model-key.dpapi'
        save_key(location,key)
        updates.pop('MODEL_API_KEY')
        updates['MODEL_API_KEY_DPAPI']=str(location)
    original=args.env_file.read_text(encoding='utf-8') if args.env_file.exists() else ''
    removed=set(updates)|{'MODEL_API_KEY','MODEL_API_KEY_DPAPI'}
    lines=[line for line in original.splitlines() if line.split('=',1)[0] not in removed]
    lines.extend(name+'='+value for name,value in updates.items())
    temporary=args.env_file.with_name(args.env_file.name+'.model-tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    try:
        with os.fdopen(fd,'w',encoding='utf-8',newline='\n') as stream:
            stream.write('\n'.join(lines)+'\n')
        os.replace(temporary,args.env_file)
    finally:
        if temporary.exists(): temporary.unlink()
    print('Configuration saved privately. Restart API and worker. No model request was sent.')


if __name__=='__main__': main()
