"""JSON feedback for the existing protected Dell warranty POST; no new endpoint."""
import os
import re
from urllib.parse import urlsplit

from flask import g, jsonify, request, session
from models import db, Equipment
from services.warranty import warranty_status

_ENDPOINT = 'atualizar_garantia_dell'


def _ajax_request():
    return (request.endpoint == _ENDPOINT and request.method == 'POST'
            and request.accept_mimetypes.best == 'application/json')


def _safe_message(value):
    message = str(value)
    for key in ('DELL_API_CLIENT_ID', 'DELL_API_CLIENT_SECRET'):
        secret = os.environ.get(key)
        if secret:
            message = message.replace(secret, '[protegido]')
    return re.sub(r'(?i)Bearer\s+\S+', 'Bearer [protegido]', message)[:1500]


def install_warranty_feedback(app):
    if app.extensions.get('invy.warranty_feedback'):
        return
    app.extensions['invy.warranty_feedback'] = True

    def capture_previous_messages():
        if _ajax_request():
            g.warranty_previous_flashes = list(session.get('_flashes', []))
        # Observe only; all original permission and CSRF gates still run.
        return None

    app.before_request_funcs.setdefault(None, []).insert(0, capture_previous_messages)

    @app.after_request
    def warranty_result(response):
        if not _ajax_request():
            return response
        previous = getattr(g, 'warranty_previous_flashes', [])
        current = list(session.get('_flashes', []))
        fresh = current[len(previous):] if current[:len(previous)] == previous else current
        if fresh:
            if previous:
                session['_flashes'] = previous
            else:
                session.pop('_flashes', None)
        category, message = fresh[-1] if fresh else ('error', '')
        success = 200 <= response.status_code < 400 and category == 'success' and bool(message)
        location = urlsplit(response.headers.get('Location', '')).path
        if response.status_code in (401, 403) or location.rstrip('/') == '/login':
            status = response.status_code if response.status_code in (401, 403) else 401
            category, message, success = 'error', 'Sua sessão expirou ou você não tem permissão para consultar a garantia.', False
        elif response.status_code >= 400:
            status = response.status_code
            category, message, success = 'error', 'Não foi possível concluir a consulta de garantia.', False
        else:
            status = 200 if fresh else 502
            if not message:
                message = 'O servidor não confirmou o resultado da consulta. Verifique a garantia antes de tentar novamente.'
        payload = {'ok': success, 'category': category if category in ('success', 'warning', 'error') else 'error',
                   'message': _safe_message(message)}
        if success:
            equipment_id = (request.view_args or {}).get('equipamento_id')
            equipment = db.session.get(Equipment, equipment_id)
            if equipment is not None:
                status_data = warranty_status(equipment)
                payload['warranty'] = {key: status_data.get(key) for key in ('code', 'label', 'date_label', 'description')}
        result = jsonify(payload)
        result.status_code = status
        result.headers['Cache-Control'] = 'no-store, private'
        return result
