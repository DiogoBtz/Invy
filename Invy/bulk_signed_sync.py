"""Archive completed envelopes from the authorized bulk batch, without resending."""
import base64
import json
import logging
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

import requests
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

ROOT = Path(__file__).resolve().parent
BATCH = ROOT.parent / 'output/docusign/lote_rfm_preparado.json'
DEST = ROOT / 'Termos Assinados/Responsabilidade'
STATE = ROOT / 'instance/docusign_bulk_archive.json'
LOG = logging.getLogger('invy.bulk_signed_sync')


def authenticate():
    host = os.environ['DOCUSIGN_AUTH_SERVER'].removeprefix('https://').rstrip('/')
    if host not in ('account.docusign.com', 'account-d.docusign.com'):
        raise ValueError('Invalid OAuth host')
    path = Path(os.environ['DOCUSIGN_PRIVATE_KEY_PATH'])
    if not path.is_absolute():
        path = ROOT / path
    key = serialization.load_pem_private_key(path.read_bytes(), password=None)
    encode = lambda data: base64.urlsafe_b64encode(data).rstrip(b'=')
    now = int(time.time())
    claims = dict(iss=os.environ['DOCUSIGN_INTEGRATION_KEY'], sub=os.environ['DOCUSIGN_USER_ID'],
                  aud=host, iat=now, exp=now+300, scope='signature impersonation')
    data = encode(json.dumps(dict(alg='RS256', typ='JWT')).encode()) + b'.' + encode(json.dumps(claims).encode())
    assertion = (data+b'.'+encode(key.sign(data, padding.PKCS1v15(), hashes.SHA256()))).decode()
    response = requests.post('https://'+host+'/oauth/token', data={
        'grant_type': 'urn:ietf:params:oauth:grant-type:jwt-bearer', 'assertion': assertion}, timeout=30)
    response.raise_for_status()
    token = response.json()['access_token']
    session = requests.Session()
    session.headers.update(Authorization='Bearer '+token)
    response = session.get('https://'+host+'/oauth/userinfo', timeout=30)
    response.raise_for_status()
    account = next(x for x in response.json()['accounts'] if x['account_id']==os.environ['DOCUSIGN_ACCOUNT_ID'])
    base = account['base_uri'].rstrip('/')
    if not urlparse(base).hostname.endswith('.docusign.net'):
        raise ValueError('Invalid API host')
    return session, base+'/restapi/v2.1/accounts/'+account['account_id']


def get_json(session, url):
    response = session.get(url, timeout=45)
    response.raise_for_status()
    return response.json()


def save_pdf(session, url, path):
    response = session.get(url, timeout=60)
    response.raise_for_status()
    if not response.content.startswith(b'%PDF-'):
        raise ValueError('DocuSign returned a non-PDF document')
    temporary = path.with_suffix('.pdf.part')
    temporary.write_bytes(response.content)
    temporary.replace(path)


def sync_once():
    if not BATCH.is_file():
        return {'skipped': 'No prepared batch'}
    batch = json.loads(BATCH.read_text(encoding='utf-8-sig'))
    if not batch.get('sent') or not batch.get('batchId'):
        return {'skipped': 'Batch not sent'}
    STATE.parent.mkdir(parents=True, exist_ok=True)
    DEST.mkdir(parents=True, exist_ok=True)
    # One archive writer across manual runs and web server processes.
    import msvcrt
    with (STATE.parent/'docusign_bulk_archive.lock').open('a+b') as lock:
        lock.seek(0, 2)
        if lock.tell() == 0:
            lock.write(b'0'); lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return {'skipped': 'Archive already running'}
        try:
            return _sync(batch)
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def _sync(batch):
    state = json.loads(STATE.read_text(encoding='utf-8')) if STATE.exists() else {'envelopes': {}}
    result = dict(checked=0, completed=0, saved=0, errors=[])
    session, api = authenticate()
    try:
        url = api+'/bulk_send_batch/'+batch['batchId']+'/envelopes?count=100&start_position=0'
        seen = set()
        while url:
            if url in seen:
                raise ValueError('Repeated pagination URI')
            seen.add(url)
            data = get_json(session, url)
            for envelope in data.get('envelopes', []):
                result['checked'] += 1
                eid = envelope['envelopeId']
                if not re.fullmatch(r'[a-fA-F0-9-]{36}', eid):
                    raise ValueError('Invalid envelope ID')
                if envelope.get('status') != 'completed':
                    continue
                result['completed'] += 1
                saved = state['envelopes'].get(eid, {})
                if saved and all((DEST/saved.get(key,'missing')).is_file() for key in ('pdf','certificate')):
                    continue
                try:
                    recipients = get_json(session, api+'/envelopes/'+eid+'/recipients')
                    signer = next(iter(recipients.get('signers', [])), {})
                    name = unicodedata.normalize('NFKD', signer.get('name') or 'Responsavel').encode('ascii','ignore').decode()
                    name = re.sub(r'[^A-Za-z0-9_-]+', '_', name).strip('_')[:100] or 'Responsavel'
                    stamp = re.sub(r'[^0-9]', '', envelope.get('completedDateTime',''))[:14] or time.strftime('%Y%m%d%H%M%S', time.gmtime())
                    prefix = stamp+'_'+name+'_'+eid
                    pdf = DEST/(prefix+'_assinado.pdf')
                    certificate = DEST/(prefix+'_certificado.pdf')
                    save_pdf(session, api+'/envelopes/'+eid+'/documents/combined?certificate=true', pdf)
                    save_pdf(session, api+'/envelopes/'+eid+'/documents/certificate', certificate)
                    state['envelopes'][eid] = dict(pdf=pdf.name, certificate=certificate.name, batchId=batch['batchId'])
                    result['saved'] += 1
                    temporary = STATE.with_suffix('.json.part')
                    temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
                    temporary.replace(STATE)
                except Exception as error:
                    result['errors'].append({'envelopeId':eid,'type':type(error).__name__})
            next_uri = data.get('nextUri')
            if next_uri:
                if not next_uri.startswith('/bulk_send_batch/'+batch['batchId']+'/envelopes'):
                    raise ValueError('Invalid pagination URI')
                url = api+next_uri
            else:
                url = None
    finally:
        session.close()
    state['lastRun'] = dict(timestamp=time.time(), **result)
    temporary = STATE.with_suffix('.json.part')
    temporary.write_text(json.dumps(state,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.replace(STATE)
    return result


def install_bulk_signed_sync(app):
    if app.testing or app.extensions.get('bulk_signed_sync'):
        return
    if os.environ.get('DOCUSIGN_AUTO_SYNC_ENABLED','true').lower() not in ('true','1','yes'):
        return
    interval = max(300,int(os.environ.get('DOCUSIGN_AUTO_SYNC_MINUTES','10'))*60)
    def worker():
        while True:
            try:
                with app.app_context():
                    result = sync_once()
                LOG.info('Bulk archive checked=%s completed=%s saved=%s errors=%s',
                         result.get('checked'),result.get('completed'),result.get('saved'),len(result.get('errors',[])))
            except Exception as error:
                LOG.error('Bulk archive failed (%s)',type(error).__name__)
            time.sleep(interval)
    thread = threading.Thread(target=worker,name='docusign-bulk-archive',daemon=True)
    app.extensions['bulk_signed_sync'] = thread
    thread.start()
