"""JSON snapshot entries with exact binary bytes and a bounded regular-file mode."""
import base64


def unpack(value):
    if isinstance(value,str):
        return value.encode('utf8'),0o644
    if not isinstance(value,dict) or set(value)!={'base64','mode'} or value['mode'] not in ('100644','100755'):
        raise ValueError('Invalid snapshot entry')
    if not isinstance(value['base64'],str) or len(value['base64'])>1_400_000:
        raise ValueError('Snapshot entry too large')
    raw=base64.b64decode(value['base64'],validate=True)
    if len(raw)>1_000_000:
        raise ValueError('Snapshot file too large')
    return raw,0o755 if value['mode']=='100755' else 0o644


def text_files(files):
    result={}
    for path,value in files.items():
        raw,_=unpack(value)
        try: text=raw.decode('utf8')
        except UnicodeError: continue
        if '\x00' not in text:
            result[path]=text
    return result


def overlay(files, updates):
    merged=dict(files)
    for path,text in updates.items():
        old=files.get(path)
        merged[path]={'base64':base64.b64encode(text.encode()).decode(),'mode':old['mode']} if isinstance(old,dict) else text
    return merged
