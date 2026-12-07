"""Minimal, authenticated, read-only inventory contract for InvyDesk."""
import os
import secrets
from functools import wraps
from urllib.parse import urlsplit

from flask import abort, jsonify, request
from sqlalchemy import func, or_
from models import Equipment

PREFIX = '/api/invydesk/v1'


def install_invydesk(app):
    if 'invydesk_health' in app.view_functions:
        return
    desk_url = os.getenv('INVYDESK_URL', 'https://scope.rfm.com.br').rstrip('/')
    parsed = urlsplit(desk_url)
    if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('INVYDESK_URL inválida')
    app.config['CHAMADOS_URL'] = desk_url + '/'

    def service_only(function):
        @wraps(function)
        def wrapped(*args, **kwargs):
            key = os.getenv('INVYDESK_API_KEY', '')
            if len(key) < 32:
                abort(503)
            authorization = request.headers.get('Authorization', '')
            if not authorization.startswith('Bearer ') or not secrets.compare_digest(authorization[7:].encode('utf-8'), key.encode('utf-8')):
                abort(401)
            return function(*args, **kwargs)
        return wrapped

    def owner_scope(query):
        email = request.args.get('email', '').strip().lower()
        if len(email) > 254 or (email and '@' not in email):
            abort(400)
        if email:
            query = query.filter(func.lower(func.trim(Equipment.email_colaborador)) == email,
                                 func.lower(func.trim(Equipment.status_equipamento)) == 'em uso')
        return query, email

    def serialize(equipment):
        return {
            'externalId': str(equipment.id),
            'name': equipment.nome_equipamento_rfm or equipment.nome_acessorio_rfm or equipment.tipo_equipamento or 'Equipamento',
            'patrimony': equipment.patrimonio or equipment.monitor_patrimonio or equipment.numero_acessorio,
            'manufacturer': equipment.marca, 'model': equipment.nome_equipamento_rfm,
            'serial': equipment.service_tag, 'type': equipment.tipo_equipamento,
            'owner': equipment.usuario_final, 'ownerEmail': equipment.email_colaborador,
            'company': equipment.empresa_colaborador, 'location': equipment.localizacao,
            'status': equipment.status_equipamento,
        }

    @app.get(PREFIX + '/health')
    @service_only
    def invydesk_health():
        return jsonify(provider='INVY', version=1, readOnly=True)

    @app.get(PREFIX + '/assets')
    @service_only
    def invydesk_assets():
        query, email = owner_scope(Equipment.query)
        term = request.args.get('q', '').strip()
        if len(term) > 100 or (not email and len(term) < 2):
            abort(400)
        if term:
            escaped = term.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
            pattern = '%' + escaped + '%'
            fields = ('patrimonio', 'service_tag', 'nome_equipamento_rfm', 'numero_acessorio',
                      'monitor_patrimonio', 'usuario_final', 'email_colaborador', 'marca')
            query = query.filter(or_(*(getattr(Equipment, field).ilike(pattern, escape='\\') for field in fields)))
        rows = query.order_by(Equipment.patrimonio.asc(), Equipment.id.asc()).limit(50).all()
        return jsonify(items=[serialize(row) for row in rows])

    @app.get(PREFIX + '/assets/<int:asset_id>')
    @service_only
    def invydesk_asset(asset_id):
        query, _ = owner_scope(Equipment.query)
        equipment = query.filter(Equipment.id == asset_id).first()
        if equipment is None:
            abort(404)
        return jsonify(serialize(equipment))

    def invydesk_service_dispatch():
        # The legacy core redirects every anonymous route to /login. These three
        # GET views have their own server-to-server authentication, checked by
        # service_only above. No browser route or inventory mutation is exempted.
        if request.method == 'GET' and request.endpoint in {'invydesk_health', 'invydesk_assets', 'invydesk_asset'}:
            return app.view_functions[request.endpoint](**(request.view_args or {}))
        return None
    app.before_request_funcs.setdefault(None, []).insert(0, invydesk_service_dispatch)

    @app.after_request
    def invydesk_headers(response):
        if request.path.startswith(PREFIX + '/'):
            response.headers['Cache-Control'] = 'no-store, private'
            response.headers['X-Content-Type-Options'] = 'nosniff'
            response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response
