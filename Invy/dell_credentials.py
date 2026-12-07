"""Load Dell credentials protected by Windows DPAPI for the current user.

The private store lives outside OneDrive and Git. No network or database access.
Importing this module does not read credentials or change the environment.
"""
import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile
import warnings

_ENTROPY = b'RFM.Invy.DellCredentials.v1'
_KEYS = {'client_id': 'DELL_API_CLIENT_ID', 'client_secret': 'DELL_API_CLIENT_SECRET'}


class _Blob(ctypes.Structure):
    _fields_ = [('size', wintypes.DWORD), ('data', ctypes.POINTER(ctypes.c_ubyte))]


def credential_path():
    return Path(os.environ['LOCALAPPDATA']) / 'RFM' / 'Invy' / 'dell-credentials.dpapi'


def _crypt(data, decrypt=False):
    if os.name != 'nt':
        raise RuntimeError('Windows DPAPI is required.')
    if not isinstance(data, bytes) or not data or len(data) > 65536:
        raise ValueError('Invalid protected credential payload.')
    crypt32 = ctypes.WinDLL('crypt32', use_last_error=True)
    kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
    blob_pointer = ctypes.POINTER(_Blob)
    crypt32.CryptProtectData.argtypes = [blob_pointer, wintypes.LPCWSTR, blob_pointer,
                                       ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, blob_pointer]
    crypt32.CryptUnprotectData.argtypes = [blob_pointer, ctypes.c_void_p, blob_pointer,
                                         ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, blob_pointer]
    crypt32.CryptProtectData.restype = crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    source_buffer = ctypes.create_string_buffer(data)
    entropy_buffer = ctypes.create_string_buffer(_ENTROPY)
    source = _Blob(len(data), ctypes.cast(source_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    entropy = _Blob(len(_ENTROPY), ctypes.cast(entropy_buffer, ctypes.POINTER(ctypes.c_ubyte)))
    output = _Blob()
    function = crypt32.CryptUnprotectData if decrypt else crypt32.CryptProtectData
    description = None if decrypt else 'Invy Dell credentials'
    if not function(ctypes.byref(source), description, ctypes.byref(entropy), None,
                    None, 1, ctypes.byref(output)):  # CRYPTPROTECT_UI_FORBIDDEN; current user scope
        raise RuntimeError('Windows could not process the protected Dell credentials.')
    try:
        return ctypes.string_at(output.data, output.size)
    finally:
        ctypes.memset(output.data, 0, output.size)
        kernel32.LocalFree(ctypes.cast(output.data, ctypes.c_void_p))


def _validate(payload):
    if not isinstance(payload, dict) or set(payload) != {'version', *_KEYS}:
        raise ValueError('Invalid Dell credential structure.')
    if type(payload['version']) is not int or payload['version'] != 1:
        raise ValueError('Unsupported Dell credential version.')
    for key in _KEYS:
        value = payload[key]
        if not isinstance(value, str) or not value or len(value) > 512 or any(ord(c) < 32 for c in value):
            raise ValueError('Invalid Dell credential value.')
    return payload


def read_credentials(path=None):
    path = Path(path) if path is not None else credential_path()
    if path.stat().st_size > 65536:
        raise ValueError('Invalid protected credential size.')
    return _validate(json.loads(_crypt(path.read_bytes(), decrypt=True)))


def save_credentials(client_id, client_secret, path=None):
    payload = _validate({'version': 1, 'client_id': client_id, 'client_secret': client_secret})
    protected = _crypt(json.dumps(payload, ensure_ascii=False).encode('utf-8'))
    path = Path(path) if path is not None else credential_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.dell-', delete=False) as output:
            temporary = Path(output.name)
            output.write(protected)  # Only ciphertext ever reaches the filesystem.
            output.flush()
            os.fsync(output.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()
    return path


def load_dell_credentials(path=None, environ=None):
    """Populate the existing client's environment before dotenv/core imports.

    An absent store preserves compatibility. An unreadable store disables only
    Dell; no credential values or exception payloads are included in warnings.
    """
    target = os.environ if environ is None else environ
    try:
        location = Path(path) if path is not None else credential_path()
        if not location.is_file():
            return False
        payload = read_credentials(location)
        target.update({env_key: payload[key] for key, env_key in _KEYS.items()})
        return True
    except (OSError, ValueError, RuntimeError, KeyError):
        target['DELL_API_ENABLED'] = 'false'
        warnings.warn('Dell credentials could not be loaded from the protected Windows store.',
                      RuntimeWarning, stacklevel=2)
        return False


if __name__ == '__main__':
    import argparse
    import getpass
    parser = argparse.ArgumentParser(description='Manage the private Windows Dell credential store.')
    parser.add_argument('action', choices=['configure', 'check'])
    action = parser.parse_args().action
    if action == 'configure':
        identifier = getpass.getpass('Dell Client ID (hidden): ')
        secret = getpass.getpass('Dell Client Secret (hidden): ')
        save_credentials(identifier, secret)
        del identifier, secret
        print('Dell credentials saved in the protected Windows store. Restart Invy to load them.')
    else:
        try:
            read_credentials()
        except (OSError, ValueError, RuntimeError, KeyError):
            parser.exit(1, 'Dell credentials are absent or unavailable for this Windows user.\n')
        print('Protected Dell credentials are available. No values displayed.')
