"""Tenant-bound Microsoft OpenID Connect login for the packaged INVY app."""
import base64
import hashlib
import json
import os
import secrets
import time
import uuid
from functools import wraps
from urllib.parse import urlencode, urlsplit

import jwt
import requests
from flask import abort, flash, redirect, render_template, request, session, url_for
from sqlalchemy import func, text
from models import User, db

PUBLIC = {'microsoft_login_start', 'microsoft_login_callback'}


def safe_next(value):
    value = value or '/'
    return value if value.startswith('/') and not value.startswith('//') and '\\' not in value and not any(ord(c) < 32 for c in value) else '/'


class MicrosoftProvider:
    def __init__(self, tenant, client, secret, callback):
        self.tenant = str(uuid.UUID(tenant))
        self.client, self.secret, self.callback = client, secret, callback
        self.authority = 'https://login.microsoftonline.com/' + self.tenant
        self.keys = jwt.PyJWKClient(self.authority + '/discovery/v2.0/keys', timeout=15)

    def start(self, attempt):
        challenge = base64.urlsafe_b64encode(hashlib.sha256(attempt['verifier'].encode()).digest()).decode().rstrip('=')
        return self.authority + '/oauth2/v2.0/authorize?' + urlencode(dict(
            client_id=self.client, response_type='code', redirect_uri=self.callback,
            response_mode='query', scope='openid profile email', state=attempt['state'],
            nonce=attempt['nonce'], code_challenge=challenge, code_challenge_method='S256'))

    def finish(self, code, attempt):
        response = requests.post(self.authority + '/oauth2/v2.0/token', data=dict(
            client_id=self.client, client_secret=self.secret, grant_type='authorization_code',
            code=code, redirect_uri=self.callback, code_verifier=attempt['verifier']), timeout=20)
        response.raise_for_status()
        token = response.json()['id_token']
        claims = jwt.decode(token, self.keys.get_signing_key_from_jwt(token).key,
            algorithms=['RS256'], audience=self.client, issuer=self.authority + '/v2.0',
            options={'require': ['exp', 'iat', 'nbf', 'iss', 'aud', 'sub', 'tid', 'oid', 'nonce']})
        if claims['tid'] != self.tenant or not secrets.compare_digest(claims['nonce'], attempt['nonce']):
            raise ValueError('Invalid identity')
        oid = str(uuid.UUID(claims['oid']))
        # Resolve the verified object ID rather than trusting token email hints.
        response = requests.post(self.authority + '/oauth2/v2.0/token', data=dict(
            client_id=self.client, client_secret=self.secret, grant_type='client_credentials',
            scope='https://graph.microsoft.com/.default'), timeout=20)
        response.raise_for_status()
        response = requests.get('https://graph.microsoft.com/v1.0/users/' + oid,
            params={'$select': 'id,displayName,mail,userPrincipalName,accountEnabled,userType'},
            headers={'Authorization': 'Bearer ' + response.json()['access_token']}, timeout=20)
        response.raise_for_status()
        user = response.json()
        if user.get('id') != oid or user.get('accountEnabled') is not True or user.get('userType') != 'Member':
            raise ValueError('Account not permitted')
        return user


def install_microsoft_login(app, provider=None):
    if 'microsoft_login_start' in app.view_functions:
        return
    enabled = os.getenv('INVY_MICROSOFT_LOGIN_ENABLED', 'false').lower() == 'true'
    if not enabled and provider is None:
        return
    tenant = os.environ['MS_GRAPH_TENANT_ID']
    callback = os.getenv('INVY_MICROSOFT_REDIRECT_URI', 'https://invy.rfm.com.br/auth/microsoft/callback')
    if urlsplit(callback).scheme != 'https':
        raise ValueError('Microsoft callback must use HTTPS')
    provider = provider or MicrosoftProvider(tenant, os.environ['MS_GRAPH_CLIENT_ID'], os.environ['MS_GRAPH_CLIENT_SECRET'], callback)
    password_enabled = os.getenv('INVY_PASSWORD_LOGIN_ENABLED', 'false').lower() == 'true'
    app.config.update(INVY_MICROSOFT_LOGIN_ENABLED=True, INVY_PASSWORD_LOGIN_ENABLED=password_enabled)
    with app.app_context(), db.engine.begin() as conn:
        conn.execute(text('''CREATE TABLE IF NOT EXISTS microsoft_login_identities (
            tenant TEXT NOT NULL, object_id TEXT NOT NULL, user_id INTEGER NOT NULL UNIQUE,
            PRIMARY KEY (tenant, object_id), FOREIGN KEY(user_id) REFERENCES users(id))'''))
        conn.execute(text('''CREATE TABLE IF NOT EXISTS microsoft_login_attempts (
            state_hash TEXT PRIMARY KEY, expires INTEGER NOT NULL)'''))

    # Exempt only the OIDC GET endpoints from the existing login gate.
    hooks = app.before_request_funcs.get(None, [])
    for index, hook in enumerate(hooks):
        if getattr(hook, '__name__', '') == 'require_login_for_app':
            @wraps(hook)
            def gate(original=hook):
                return None if request.endpoint in PUBLIC else original()
            hooks[index] = gate

    @app.before_request
    def microsoft_only_access():
        if not password_enabled:
            if request.endpoint in {'forgot_password', 'reset_password'} or (request.endpoint == 'login' and request.method == 'POST'):
                abort(403)
            if session.get('user_id') and not session.get('_microsoft_oid'):
                session.clear()
                if request.endpoint not in PUBLIC | {'login', 'static'}:
                    return redirect(url_for('login'))

    # Run before the compiled hooks can cache a password-authenticated user.
    hooks.remove(microsoft_only_access)
    hooks.insert(0, microsoft_only_access)

    @app.get('/auth/microsoft')
    def microsoft_login_start():
        attempt = dict(state=secrets.token_urlsafe(32), nonce=secrets.token_urlsafe(32),
            verifier=secrets.token_urlsafe(48), expires=int(time.time()) + 600,
            next=safe_next(request.args.get('next')))
        session['_microsoft_attempt'] = attempt
        with db.engine.begin() as conn:
            conn.execute(text('DELETE FROM microsoft_login_attempts WHERE expires < :now'), {'now': int(time.time())})
            conn.execute(text('INSERT INTO microsoft_login_attempts VALUES (:state, :expires)'),
                {'state': hashlib.sha256(attempt['state'].encode()).hexdigest(), 'expires': attempt['expires']})
        # The public reverse proxy rewrites external Location headers. A same-origin
        # transition page preserves the tenant-bound Microsoft authorization URL.
        return render_template('microsoft_login_redirect.html', authorization_url=provider.start(attempt))

    @app.get('/auth/microsoft/callback')
    def microsoft_login_callback():
        attempt = session.pop('_microsoft_attempt', None)
        try:
            if not attempt or attempt['expires'] < time.time() or not secrets.compare_digest(request.args.get('state', ''), attempt['state']):
                raise ValueError('Invalid login attempt')
            with db.engine.begin() as conn:
                consumed = conn.execute(text('DELETE FROM microsoft_login_attempts WHERE state_hash=:state AND expires>=:now'),
                    {'state': hashlib.sha256(attempt['state'].encode()).hexdigest(), 'now': int(time.time())}).rowcount
            if consumed != 1 or request.args.get('error') or not request.args.get('code'):
                raise ValueError('Canceled or expired login')
            identity = provider.finish(request.args['code'], attempt)
            oid = str(uuid.UUID(identity['id']))
            approval = app.extensions.get('microsoft_access_approval')
            if approval and not approval(identity):
                session.pop('user_id', None)
                session.pop('_microsoft_oid', None)
                flash('Sua solicitação de acesso foi registrada. Aguarde a liberação pelo administrador do INVY.', 'warning')
                return redirect(url_for('login'))
            bound = db.session.execute(text('SELECT user_id FROM microsoft_login_identities WHERE tenant=:tenant AND object_id=:oid'),
                {'tenant': tenant, 'oid': oid}).scalar()
            user = db.session.get(User, bound) if bound else None
            bootstrap = oid == os.getenv('INVY_MICROSOFT_ADMIN_OBJECT_ID', '')
            if not bound:
                emails = {identity.get('mail', '').strip().lower() if identity.get('mail') else '', identity.get('userPrincipalName', '').strip().lower()}
                emails.discard('')
                candidates = User.query.filter(func.lower(func.trim(User.email)).in_(emails)).all() if emails else []
                if len(candidates) > 1:
                    raise ValueError('Ambiguous user')
                user = candidates[0] if candidates else None
                if user is None and bootstrap:
                    user = User(username='m365-' + oid, email=identity['userPrincipalName'], full_name=identity['displayName'],
                        active=True, is_admin=True, can_view=True, can_create=True, can_edit=True, can_delete=True)
                    user.set_password(secrets.token_urlsafe(48))
                    db.session.add(user)
                    db.session.flush()
                if user is None or not user.active:
                    raise ValueError('No active INVY account')
                db.session.execute(text('INSERT INTO microsoft_login_identities VALUES (:tenant,:oid,:uid)'),
                    {'tenant': tenant, 'oid': oid, 'uid': user.id})
            if not user or not user.active:
                raise ValueError('Disabled account')
            if bootstrap:
                user.is_admin = True
            db.session.commit()
            uid = user.id
            session.clear()
            session['user_id'] = uid
            session['_microsoft_oid'] = oid
            session.permanent = True
            recovery = app.extensions.get('password_recovery')
            if recovery:
                session['_recovery_version'] = recovery['store'].version(uid)
            return redirect(safe_next(attempt['next']))
        except Exception as exc:
            db.session.rollback()
            # Never log authorization codes, tokens or provider response bodies.
            app.logger.warning('Microsoft login rejected (%s)', type(exc).__name__)
            flash('Não foi possível entrar. Use sua conta corporativa ativa e autorizada no INVY. Se persistir, contate a TI.', 'warning')
            return redirect(url_for('login'))

    @app.after_request
    def microsoft_login_headers(response):
        if request.endpoint in PUBLIC | {'login'}:
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Referrer-Policy'] = 'no-referrer'
        return response
