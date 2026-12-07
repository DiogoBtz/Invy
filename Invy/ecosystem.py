"""Configured navigation only; authorization remains in each destination app."""
from urllib.parse import urlsplit, urlunsplit, urlencode
from flask import url_for


def application_url(value):
    if not value or any(ord(c) < 33 for c in value) or '\\' in value:
        return None
    try:
        parsed = urlsplit(value)
        if (parsed.scheme not in ('https', 'http') or not parsed.hostname or
                parsed.username or parsed.password or parsed.query or parsed.fragment):
            return None
        if parsed.scheme == 'http' and parsed.hostname not in ('localhost', '127.0.0.1', '::1'):
            return None
        parsed.port  # reject invalid port syntax
        return value.rstrip('/') + '/'
    except ValueError:
        return None


def install_ecosystem(app):
    if app.extensions.get('rfm_ecosystem'):
        return
    app.extensions['rfm_ecosystem'] = True

    def scope_url(asset_id=None):
        base = application_url(app.config.get('CHAMADOS_URL'))
        if not base:
            return None
        if asset_id is None:
            return base
        value = str(asset_id)
        if not value.isascii() or not value.isdigit() or not 0 < len(value) <= 16 or int(value) < 1:
            return None
        return urlunsplit(urlsplit(base)._replace(fragment=urlencode({'asset': value})))

    @app.context_processor
    def navigation():
        apps = [{'id': 'invy', 'name': 'Invy', 'description': 'Inventário, equipamentos e patrimônio.',
                 'url': url_for('dashboard'), 'current': True}]
        target = scope_url()
        if target:
            apps.append({'id': 'scope', 'name': 'Scope', 'description': 'Chamados, solicitações e atendimento.',
                         'url': target, 'current': False})
        return {'rfm_apps': apps, 'scope_asset_url': scope_url}
