"""Read a Windows current-user DPAPI secret without persisting decrypted bytes."""
import ctypes
import os
from pathlib import Path
import uuid


def save_key(location, key):
    """Write current-user DPAPI ciphertext in PowerShell-compatible hex format."""
    if os.name != 'nt':
        raise RuntimeError('DPAPI requires Windows')
    class Blob(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('data',ctypes.POINTER(ctypes.c_ubyte))]
    raw=key.encode('utf-16-le')
    buffer=ctypes.create_string_buffer(raw)
    source=Blob(len(raw),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)))
    output=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True).CryptProtectData
    crypt.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(Blob)]
    crypt.restype=ctypes.c_int
    free=ctypes.WinDLL('kernel32').LocalFree
    free.argtypes=[ctypes.c_void_p];free.restype=ctypes.c_void_p
    try:
        if not crypt(ctypes.byref(source),None,None,None,None,1,ctypes.byref(output)):
            raise RuntimeError('Cannot protect model key for this Windows user')
        encrypted=ctypes.string_at(output.data,output.size).hex()
    finally:
        ctypes.memset(buffer,0,len(raw))
        if output.data:free(output.data)
    location=Path(location)
    location.parent.mkdir(parents=True,exist_ok=True)
    temporary=location.with_name(location.name+'.'+uuid.uuid4().hex+'.tmp')
    try:
        with open(temporary,'x',encoding='ascii') as stream:
            stream.write(encrypted)
        os.replace(temporary,location)
    finally:
        temporary.unlink(missing_ok=True)


def load_key():
    if os.getenv('MODEL_API_KEY'):
        return os.environ['MODEL_API_KEY']
    location=os.getenv('MODEL_API_KEY_DPAPI')
    if not location:
        return ''
    if os.name!='nt':
        raise RuntimeError('DPAPI model key requires the configured Windows user')
    text=Path(location).read_text(encoding='ascii').strip()
    if len(text)>65536:
        raise RuntimeError('Invalid encrypted model key')
    encrypted=bytes.fromhex(text)
    class Blob(ctypes.Structure):
        _fields_=[('size',ctypes.c_uint32),('data',ctypes.POINTER(ctypes.c_ubyte))]
    buffer=ctypes.create_string_buffer(encrypted)
    source=Blob(len(encrypted),ctypes.cast(buffer,ctypes.POINTER(ctypes.c_ubyte)))
    output=Blob()
    crypt=ctypes.WinDLL('crypt32',use_last_error=True).CryptUnprotectData
    crypt.argtypes=[ctypes.POINTER(Blob),ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_uint32,ctypes.POINTER(Blob)]
    crypt.restype=ctypes.c_int
    free=ctypes.WinDLL('kernel32').LocalFree
    free.argtypes=[ctypes.c_void_p];free.restype=ctypes.c_void_p
    if not crypt(ctypes.byref(source),None,None,None,None,1,ctypes.byref(output)):
        raise RuntimeError('Cannot unlock model key for this Windows user')
    try:
        return ctypes.string_at(output.data,output.size).decode('utf-16-le')
    finally:
        ctypes.memset(output.data,0,output.size)
        free(output.data)
