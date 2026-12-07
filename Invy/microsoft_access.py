"""Explicit administrator approval for Microsoft identities."""
import os
import secrets
from datetime import datetime, timezone
from pytz import timezone as local_timezone
from functools import wraps

from flask import abort, flash, redirect, render_template, request, session
from sqlalchemy import func, text
from models import User, db
from security import current_user, csrf_valid


def install_microsoft_access(app):
    if 'microsoft_access_approval' in app.extensions or not app.config.get('INVY_MICROSOFT_LOGIN_ENABLED'):
        return
    tenant = os.environ['MS_GRAPH_TENANT_ID']
    admin_oid = os.environ['INVY_MICROSOFT_ADMIN_OBJECT_ID']
    with app.app_context(), db.engine.begin() as c:
        c.execute(text('''CREATE TABLE IF NOT EXISTS microsoft_access_requests (
            tenant TEXT NOT NULL, object_id TEXT NOT NULL, name TEXT NOT NULL,
            email TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending',
            requested_at TEXT NOT NULL, reviewed_at TEXT, reviewed_by INTEGER,
            PRIMARY KEY(tenant, object_id))'''))

    def approval(identity):
        if identity['id'] == admin_oid:
            return True
        row = db.session.execute(text('SELECT status FROM microsoft_access_requests WHERE tenant=:t AND object_id=:o'),
            {'t': tenant, 'o': identity['id']}).scalar()
        if row == 'approved':
            return True
        if row is None:
            db.session.execute(text('''INSERT INTO microsoft_access_requests
                (tenant,object_id,name,email,requested_at) VALUES (:t,:o,:n,:e,:at)
                ON CONFLICT(tenant,object_id) DO NOTHING'''),
                {'t': tenant, 'o': identity['id'], 'n': identity['displayName'],
                 'e': identity.get('mail') or identity['userPrincipalName'], 'at': datetime.now(timezone.utc).isoformat()})
            db.session.commit()
        return False
    app.extensions['microsoft_access_approval'] = approval

    def administrator():
        user = current_user()
        if not user or not user.active or session.get('_microsoft_oid') != admin_oid:
            abort(403)
        return user

    def enforce_approved_session():
        if request.path.startswith('/usuarios/') and request.endpoint != 'microsoft_access_review':
            abort(404)
        if request.path.rstrip('/') == '/usuarios' and request.method != 'GET':
            abort(403)
        uid = session.get('user_id')
        oid = session.get('_microsoft_oid')
        if not uid or not oid:
            return
        user = db.session.get(User, uid)
        if oid == admin_oid and user and user.active:
            return
        allowed = db.session.execute(text('SELECT status FROM microsoft_access_requests WHERE tenant=:t AND object_id=:o'), {'t': tenant, 'o': oid}).scalar()
        if allowed != 'approved' or not user or not user.active:
            session.clear()
            return redirect('/login')
        if user.is_admin:
            user.is_admin = False
            user.profile = 'operador'
            db.session.commit()
    app.before_request_funcs.setdefault(None, []).insert(0, enforce_approved_session)

    def access_page():
        administrator()
        rows = db.session.execute(text('SELECT * FROM microsoft_access_requests WHERE tenant=:t ORDER BY CASE status WHEN \'pending\' THEN 0 ELSE 1 END, requested_at DESC'), {'t': tenant}).mappings().all()
        entries = [dict(row, display_at=datetime.fromisoformat(row['requested_at']).astimezone(local_timezone('America/Sao_Paulo')).strftime('%d/%m/%Y às %H:%M')) for row in rows]
        return render_template('microsoft_access.html', access_requests=entries)

    # Replace the existing user/password management screen at its original address.
    for rule in app.url_map.iter_rules():
        if rule.rule.rstrip('/') == '/usuarios' and 'GET' in rule.methods:
            app.view_functions[rule.endpoint] = access_page

    @app.post('/usuarios/microsoft/<object_id>/<decision>')
    def microsoft_access_review(object_id, decision):
        admin = administrator()
        if not csrf_valid():
            abort(400)
        if decision not in {'approve', 'deny', 'revoke'} or object_id == admin_oid:
            abort(400)
        row = db.session.execute(text('SELECT * FROM microsoft_access_requests WHERE tenant=:t AND object_id=:o'), {'t': tenant, 'o': object_id}).mappings().first()
        if not row:
            abort(404)
        user_id = db.session.execute(text('SELECT user_id FROM microsoft_login_identities WHERE tenant=:t AND object_id=:o'), {'t': tenant, 'o': object_id}).scalar()
        user = db.session.get(User, user_id) if user_id else None
        if decision == 'approve':
            if user is None:
                matches = User.query.filter(func.lower(func.trim(User.email)) == row['email'].lower()).all()
                if len(matches) > 1:
                    abort(409)
                user = matches[0] if matches else None
            if user is None:
                user = User(username='m365-'+object_id, email=row['email'], full_name=row['name'], active=True)
                user.set_password(secrets.token_urlsafe(48))
                db.session.add(user)
                db.session.flush()
            other_binding = db.session.execute(text('SELECT object_id FROM microsoft_login_identities WHERE user_id=:u'), {'u': user.id}).scalar()
            if other_binding and other_binding != object_id:
                abort(409)
            user.active, user.is_admin, user.profile = True, False, 'operador'
            user.can_view = True
            user.can_create = request.form.get('can_create') == '1'
            user.can_edit = request.form.get('can_edit') == '1'
            user.can_delete = request.form.get('can_delete') == '1'
            user.can_view_rh_requests = False
            if not user_id:
                db.session.execute(text('INSERT INTO microsoft_login_identities VALUES (:t,:o,:u)'), {'t': tenant, 'o': object_id, 'u': user.id})
            status = 'approved'
        else:
            if user:
                user.active = False
            status = 'denied' if decision == 'deny' else 'revoked'
        db.session.execute(text('UPDATE microsoft_access_requests SET status=:s,reviewed_at=:at,reviewed_by=:by WHERE tenant=:t AND object_id=:o'),
            {'s': status, 'at': datetime.now(timezone.utc).isoformat(), 'by': admin.id, 't': tenant, 'o': object_id})
        db.session.commit()
        flash('Permissões de acesso atualizadas.', 'success')
        return redirect('/usuarios')
