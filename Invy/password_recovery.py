"""Password recovery extension for the shipped INVY application."""
import base64
import hashlib
import html
import json
import logging
import os
import queue
import secrets
import sqlite3
import threading
import time
from functools import wraps
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests
from flask import flash, redirect, render_template, request, session, url_for
from sqlalchemy import func
from werkzeug.security import check_password_hash
from models import User, db

LOG = logging.getLogger('invy.password_recovery')
PUBLIC_ENDPOINTS = {'forgot_password', 'reset_password'}
GENERIC_MESSAGE = 'Se o e-mail estiver cadastrado em Usuários e a conta estiver ativa, você receberá um link para redefinir a senha.'
RUNTIME = Path(__file__).resolve().parent

class RecoveryStore:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as con:
            con.executescript('''
                CREATE TABLE IF NOT EXISTS recovery_tokens (
                    token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
                    password_fingerprint TEXT NOT NULL, expires INTEGER NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS recovery_user ON recovery_tokens(user_id);
                CREATE TABLE IF NOT EXISTS recovery_limits (
                    identity TEXT PRIMARY KEY, started INTEGER NOT NULL, attempts INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS recovery_versions (
                    user_id INTEGER PRIMARY KEY, version TEXT NOT NULL
                );
            ''')

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def limit(self, identity, maximum, window=900):
        now = int(time.time())
        identity = hashlib.sha256(identity.encode()).hexdigest()
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            row = con.execute('SELECT started,attempts FROM recovery_limits WHERE identity=?', (identity,)).fetchone()
            if not row or now-row['started'] >= window:
                con.execute('INSERT OR REPLACE INTO recovery_limits VALUES (?,?,?)', (identity, now, 1))
                allowed = True
            else:
                allowed = row['attempts'] < maximum
                con.execute('UPDATE recovery_limits SET attempts=attempts+1 WHERE identity=?', (identity,))
            con.execute('DELETE FROM recovery_limits WHERE started<?', (now-86400,))
            con.execute('DELETE FROM recovery_tokens WHERE expires<?', (now-86400,))
            return allowed

    def issue(self, user_id, password_hash, lifetime):
        token = secrets.token_urlsafe(32)
        fingerprint = hashlib.sha256(password_hash.encode()).hexdigest()
        with self.connect() as con:
            con.execute('INSERT INTO recovery_tokens VALUES (?,?,?,?,0)',
                        (hashlib.sha256(token.encode()).hexdigest(), user_id, fingerprint, int(time.time())+lifetime))
        return token

    def get(self, token):
        with self.connect() as con:
            row = con.execute('SELECT * FROM recovery_tokens WHERE token_hash=? AND consumed=0 AND expires>?',
                              (hashlib.sha256(token.encode()).hexdigest(), int(time.time()))).fetchone()
            return dict(row) if row else None

    def consume(self, token):
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            result = con.execute('UPDATE recovery_tokens SET consumed=1 WHERE token_hash=? AND consumed=0 AND expires>?',
                                 (hashlib.sha256(token.encode()).hexdigest(), int(time.time())))
            return result.rowcount == 1

    def revoke_user(self, user_id):
        with self.connect() as con:
            con.execute('UPDATE recovery_tokens SET consumed=1 WHERE user_id=?', (user_id,))
            con.execute('INSERT OR REPLACE INTO recovery_versions VALUES (?,?)', (user_id, secrets.token_hex(16)))

    def version(self, user_id):
        with self.connect() as con:
            row = con.execute('SELECT version FROM recovery_versions WHERE user_id=?', (user_id,)).fetchone()
            return row['version'] if row else ''

class GraphMailer:
    def __init__(self):
        self.token = None
        self.expires = 0
        self.lock = threading.Lock()

    def ready(self):
        return bool(os.getenv('PASSWORD_RESET_SENDER_EMAIL') and
                    all(os.getenv(k) for k in ('MS_GRAPH_TENANT_ID','MS_GRAPH_CLIENT_ID','MS_GRAPH_CLIENT_SECRET')))

    def authorize(self):
        if not self.ready():
            raise RuntimeError('Password recovery mail is not configured')
        with self.lock:
            if self.token and self.expires > time.time():
                return self.token
            tenant = quote(os.environ['MS_GRAPH_TENANT_ID'], safe='')
            r = requests.post('https://login.microsoftonline.com/'+tenant+'/oauth2/v2.0/token',
                              data=dict(client_id=os.environ['MS_GRAPH_CLIENT_ID'], client_secret=os.environ['MS_GRAPH_CLIENT_SECRET'],
                                        grant_type='client_credentials', scope='https://graph.microsoft.com/.default'), timeout=15)
            r.raise_for_status()
            result = r.json()
            token = result['access_token']
            claims = json.loads(base64.urlsafe_b64decode(token.split('.')[1]+'==='))
            if 'Mail.Send' not in claims.get('roles',[]):
                # Missing-permission results are never cached; admin consent takes effect on the next request.
                raise RuntimeError('Microsoft Graph application permission Mail.Send is missing')
            self.token, self.expires = token, time.time()+min(int(result.get('expires_in',300))-60, 300)
            return token

    def send(self, recipient, link, minutes):
        token = self.authorize()
        sender = quote(os.environ['PASSWORD_RESET_SENDER_EMAIL'], safe='')
        body = ('<p>Olá,</p><p>Recebemos uma solicitação para redefinir sua senha de acesso ao INVY.</p>'
                '<p><a href="'+html.escape(link, quote=True)+'">Redefinir minha senha</a></p>'
                '<p>O link expira em '+str(minutes)+' minutos e só pode ser usado uma vez. '
                'A nova senha deve ter no mínimo 12 caracteres, incluindo letras e números.</p>'
                '<p>Se você não solicitou a alteração, ignore este e-mail. Sua senha permanece a mesma.</p>'
                '<p>Equipe de TI – RFM</p>')
        r = requests.post('https://graph.microsoft.com/v1.0/users/'+sender+'/sendMail',
                          headers={'Authorization':'Bearer '+token},
                          json={'message':{'subject':'INVY - Redefinição de senha','body':{'contentType':'HTML','content':body},
                                           'from':{'emailAddress':{'address':os.environ['PASSWORD_RESET_SENDER_EMAIL'],
                                                                   'name':os.getenv('PASSWORD_RESET_SENDER_NAME','SuporteInvy')}},
                                           'toRecipients':[{'emailAddress':{'address':recipient}}]},'saveToSentItems':True}, timeout=20)
        r.raise_for_status()

def install_password_recovery(app, mailer=None, store_path=None):
    if app.extensions.get('password_recovery'):
        return app
    app.config['PUBLIC_RECOVERY_ENDPOINTS'] = sorted(PUBLIC_ENDPOINTS)
    public_url = os.getenv('PASSWORD_RESET_PUBLIC_URL','https://invy.rfm.com.br').rstrip('/')
    parsed = urlsplit(public_url)
    if parsed.scheme != 'https' or not parsed.netloc or parsed.query or parsed.fragment or parsed.username:
        raise RuntimeError('PASSWORD_RESET_PUBLIC_URL must be a trusted HTTPS base URL')
    store = RecoveryStore(store_path or RUNTIME/'instance/password_recovery.db')
    mailer = mailer or GraphMailer()
    jobs = queue.Queue(maxsize=100)
    lifetime = 900
    def valid_token(token):
        if not 30 <= len(token) <= 128:
            return None, None
        row = store.get(token)
        user = db.session.get(User,row['user_id']) if row else None
        if not user or not user.active or not secrets.compare_digest(
                row['password_fingerprint'], hashlib.sha256(user.password_hash.encode()).hexdigest()):
            return None, None
        return row, user

    def deliver(email):
        with app.app_context():
            users = User.query.filter(func.lower(User.email)==email, User.active.is_(True)).limit(2).all()
            if len(users) != 1:
                return
            user = users[0]
            token = store.issue(user.id, user.password_hash, lifetime)
            link = public_url+'/redefinir-senha/'+token
            try:
                mailer.send(user.email,link,lifetime//60)
            except Exception as exc:
                store.consume(token)
                # Do not log the token, address, password or HTTP request headers.
                LOG.error('Recovery email delivery failed (%s)',type(exc).__name__)

    def worker():
        while True:
            email = jobs.get()
            try:
                deliver(email)
            except Exception as exc:
                LOG.error('Recovery worker failed (%s)',type(exc).__name__)
            finally:
                jobs.task_done()
    if not app.config.get('TESTING'):
        threading.Thread(target=worker,daemon=True,name='invy-password-recovery').start()

    @app.route('/esqueci-minha-senha', methods=['GET','POST'], endpoint='forgot_password')
    def forgot_password():
        if request.method == 'POST':
            email = (request.form.get('email') or '').strip().lower()
            if len(email)>254 or not __import__('re').fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',email):
                flash('Informe um e-mail válido.','error')
                return render_template('password_recovery.html',mode='forgot'),400
            ip = request.remote_addr or 'unknown'
            if not store.limit('forgot-ip:'+ip,100) or not store.limit('forgot-email:'+email,3):
                # Same response for registered and unregistered identities.
                flash(GENERIC_MESSAGE,'success')
                return redirect(url_for('forgot_password'))
            try:
                mailer.authorize()
            except Exception as exc:
                LOG.warning('Recovery mail unavailable (%s)',type(exc).__name__)
                flash('A recuperação por e-mail está temporariamente indisponível. Entre em contato com a TI.','error')
                return render_template('password_recovery.html',mode='forgot'),503
            if app.config.get('TESTING'):
                deliver(email)
            else:
                try:jobs.put_nowait(email)
                except queue.Full:
                    flash('A recuperação por e-mail está temporariamente indisponível. Tente novamente mais tarde.','error')
                    return render_template('password_recovery.html',mode='forgot'),503
            flash(GENERIC_MESSAGE,'success')
            return redirect(url_for('forgot_password'))
        return render_template('password_recovery.html',mode='forgot')

    @app.route('/redefinir-senha/<token>',methods=['GET','POST'],endpoint='reset_password')
    def reset_password(token):
        if not store.limit('reset-ip:'+(request.remote_addr or 'unknown'),100):
            flash('Muitas tentativas. Aguarde antes de tentar novamente.','error')
            return render_template('password_recovery.html',mode='invalid'),429
        row,user = valid_token(token)
        if not row:
            return render_template('password_recovery.html',mode='invalid'),400
        if request.method=='POST':
            password = request.form.get('new_password') or ''
            confirmation = request.form.get('confirm_password') or ''
            if len(password)>128 or len(password)<12 or not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
                flash('Use uma senha de 12 a 128 caracteres, incluindo letras e números.','error')
                return render_template('password_recovery.html',mode='reset'),400
            if password != confirmation:
                flash('As senhas não coincidem.','error')
                return render_template('password_recovery.html',mode='reset'),400
            from routes.usuarios import validar_senha_usuario
            if not validar_senha_usuario(password,'nova senha'):
                return render_template('password_recovery.html',mode='reset'),400
            if check_password_hash(user.password_hash,password):
                flash('Escolha uma senha diferente da atual.','error')
                return render_template('password_recovery.html',mode='reset'),400
            if not store.consume(token):
                return render_template('password_recovery.html',mode='invalid'),400
            try:
                old_hash=user.password_hash
                user.set_password(password)
                new_hash=user.password_hash
                db.session.expire(user,['password_hash'])
                changed=User.query.filter(User.id==user.id,User.password_hash==old_hash).update(
                    {User.password_hash:new_hash},synchronize_session=False)
                if changed != 1:
                    db.session.rollback()
                    return render_template('password_recovery.html',mode='invalid'),400
                db.session.commit()
                store.revoke_user(user.id)
                import routes.auth as auth
                # Clear only this user's old failed-login entries after proven ownership.
                for key in list(auth.FAILED_LOGIN_ATTEMPTS):
                    if ((isinstance(key,tuple) and any(str(part).lower()==user.username.lower() for part in key))
                            or (isinstance(key,str) and key.lower().endswith(':'+user.username.lower()))):
                        auth._clear_failed_login(key)
                session.clear()
            except Exception:
                db.session.rollback()
                LOG.error('Password recovery persistence failed')
                flash('Não foi possível concluir. Solicite um novo link à TI.','error')
                return render_template('password_recovery.html',mode='invalid'),503
            flash('Senha redefinida. Entre com sua nova senha.','success')
            return redirect(url_for('login'))
        return render_template('password_recovery.html',mode='reset')

    # Retain CSRF and all other hooks; only the login gate exempts the two new endpoints.
    hooks=app.before_request_funcs.get(None,[])
    for i,hook in enumerate(hooks):
        if getattr(hook,'__name__','')=='require_login_for_app':
            @wraps(hook)
            def guard(original=hook):
                return None if request.endpoint in PUBLIC_ENDPOINTS else original()
            hooks[i]=guard

    @app.before_request
    def verify_recovered_session():
        uid=session.get('user_id')
        if uid:
            version=store.version(uid)
            if version and session.get('_recovery_version')!=version:
                session.clear()
                if request.endpoint not in PUBLIC_ENDPOINTS | {'login','static'}:
                    flash('Sua senha foi alterada. Entre novamente.','warning')
                    return redirect(url_for('login'))

    @app.after_request
    def recovery_headers(response):
        if request.endpoint=='login' and request.method=='POST' and session.get('user_id'):
            session['_recovery_version']=store.version(session['user_id'])
        if request.endpoint in PUBLIC_ENDPOINTS | {'login'} or session.get('user_id'):
            response.headers['Cache-Control']='no-store'
        if request.endpoint in PUBLIC_ENDPOINTS:
            response.headers['Referrer-Policy']='no-referrer'
        return response

    app.extensions['password_recovery']=dict(store=store,mailer=mailer,deliver=deliver)
    return app
