"""Read-only asset lookup using INVY authentication, models and Acronis client."""
import io
import os
import re
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone, timedelta
from urllib.parse import urlsplit

from flask import abort, jsonify, render_template, request, url_for, Response
from sqlalchemy import func
from models import Equipment
from security import current_user, login_required

BRASILIA = timezone(timedelta(hours=-3))


def now_iso():
    return datetime.now(timezone.utc).isoformat()


def normalize_identifier(identifier):
    match = re.fullmatch(r'(?:RFM\s*)?([0-9]{1,6})', identifier.strip().upper())
    return 'RFM' + match[1].zfill(6) if match else None


def warranty_data(equipment, today=None):
    today = today or datetime.now(BRASILIA).date()
    end = equipment.garantia_fim
    days = (end - today).days if end else None
    state = 'unknown' if days is None else 'expired' if days < 0 else 'warning' if days <= 90 else 'active'
    return {
        'status': state,
        'label': {'unknown': 'Não informada', 'expired': 'Expirada', 'warning': 'Próxima do vencimento', 'active': 'Vigente'}[state],
        'days_remaining': days,
        'start': iso(equipment.garantia_inicio), 'end': iso(end),
        'purchase': iso(equipment.garantia_data_compra or (equipment.invoice.data_compra if equipment.invoice else None)),
        'level': equipment.garantia_nivel, 'source': equipment.garantia_origem or 'Cadastro do Invy',
        'synced_at': iso(equipment.garantia_consultada_em),
    }


def iso(value):
    if isinstance(value, datetime) and value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat() if value else None


class AcronisLookup:
    """Bounded in-memory cache; refreshes never write to the inventory."""
    def __init__(self, ttl=300):
        self.ttl = ttl
        self.cache = OrderedDict()
        self.lock = threading.Lock()

    def get(self, identifier, service_tag):
        key = (identifier, service_tag)
        # Serialize upstream calls and reuse successes and failures for five minutes.
        with self.lock:
            cached = self.cache.get(key)
            if cached and time.monotonic() - cached[0] < self.ttl:
                return cached[1]
            result = {'status': 'unknown', 'label': 'Sem informações', 'registered': None,
                      'agent_status': None, 'hostname': None, 'last_seen': None,
                      'protection': 'Não informada', 'last_backup': None,
                      'backup_result': None, 'last_execution': None, 'synced_at': None,
                      'message': 'Informações do Acronis indisponíveis.',
                      'applications': [], 'software_available': False, 'scan_time': None}
            try:
                from services.acronis_client import AcronisClient
                match = AcronisClient().lookup_installed_applications([v for v in key if v])
                agent = match.agent or {}
                resource = match.resource or {}
                software_device = match.software_device or {}
                # Reject fuzzy matches rather than disclose another computer.
                expected = {str(v).upper() for v in key if v}
                names = {str(agent.get('hostname', '')).upper(), str(resource.get('name', '')).upper(),
                         str(software_device.get('name', '')).upper(), str(software_device.get('hostname', '')).upper()}
                if (agent or resource or software_device) and not expected.intersection(names):
                    result['message'] = 'Não foi possível confirmar a correspondência do equipamento no Acronis.'
                elif agent or resource or software_device:
                    online = agent.get('online')
                    result.update(registered=True, hostname=agent.get('hostname') or resource.get('name'),
                                  agent_status='Online' if online is True else 'Offline' if online is False else 'Não informado',
                                  status='warning' if online is False or agent.get('enabled') is False else 'unknown',
                                  label='Atenção' if online is False or agent.get('enabled') is False else 'Sem informações de backup',
                                  message='Agente identificado. A integração atual não informa o resultado do último backup.')
                    software_names = {str(software_device.get('name', '')).upper(), str(software_device.get('hostname', '')).upper()}
                    # Software inventory must match independently of an agent match.
                    software_matches = bool(expected.intersection(software_names)) if software_device else bool(expected.intersection(names))
                    if software_matches:
                        result['applications'] = sorted([
                            {'name': app.get('name') or app.get('displayName') or app.get('applicationName'),
                             'version': app.get('version') or app.get('displayVersion') or app.get('applicationVersion'),
                             'publisher': app.get('publisher') or app.get('vendor'),
                             'installed_at': app.get('install_date') or app.get('installDate') or app.get('installedAt')}
                            for app in (match.applications or [])
                            if app.get('name') or app.get('displayName') or app.get('applicationName')
                        ], key=lambda app: app['name'].casefold())
                        result['software_available'] = not bool(match.error) or bool(result['applications'])
                        result['scan_time'] = software_device.get('scan_time') or software_device.get('last_scan_time')
                        result['label'] = 'Inventário de aplicativos' if result['software_available'] else 'Sem informações de aplicativos'
                        result['message'] = ('Aplicativos retornados pelo inventário de software do Acronis.' if result['applications']
                                             else 'Nenhum aplicativo retornado pelo Acronis para este equipamento.' if result['software_available']
                                             else 'Não foi possível consultar os aplicativos no Acronis. Tente novamente mais tarde.')
                    else:
                        result.update(label='Sem informações de aplicativos',
                                      message='Não foi possível confirmar o equipamento no inventário de software do Acronis.')
                else:
                    result.update(registered=False, message='Equipamento não localizado pela integração atual do Acronis.')
                result['synced_at'] = now_iso()
            except Exception:
                # Upstream errors may contain credentials, tenant identifiers or URLs.
                result['message'] = 'Informações do Acronis indisponíveis. Tente novamente mais tarde.'
            result['checked_at'] = now_iso()
            result['refresh_after_seconds'] = self.ttl
            self.cache[key] = (time.monotonic(), result)
            self.cache.move_to_end(key)
            while len(self.cache) > 256:
                self.cache.popitem(last=False)
            return result


def install_asset_portal(app, lookup=None):
    if 'asset_portal' in app.extensions:
        return
    lookup = lookup or AcronisLookup()
    app.extensions['asset_portal'] = lookup

    def allowed():
        user = current_user()
        if not user or not user.active or not (user.is_admin or user.can_view) or (user.is_rh and not user.is_admin):
            abort(403)

    def find(identifier):
        normalized = normalize_identifier(identifier)
        if not normalized:
            abort(404)
        rows = Equipment.query.filter(func.upper(Equipment.patrimonio) == normalized).limit(2).all()
        if len(rows) != 1:
            abort(404)
        return rows[0]

    def asset_url(identifier):
        base = os.getenv('INVY_ASSET_BASE_URL', 'https://invy.rfm.com.br').rstrip('/')
        parsed = urlsplit(base)
        if parsed.scheme not in ('http', 'https') or not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment:
            raise ValueError('INVY_ASSET_BASE_URL inválida')
        return base + '/ativo/' + identifier.removeprefix('RFM')

    @app.get('/patrimonios')
    @login_required('can_view')
    def asset_portal_home():
        allowed()
        return render_template('asset_portal.html', identifier=None)

    @app.get('/ativo/<identifier>')
    @login_required('can_view')
    def asset_portal_page(identifier):
        allowed()
        normalized = normalize_identifier(identifier)
        if not normalized:
            return render_template('asset_portal.html', identifier=None, error='Identificador inválido. Use seis dígitos, por exemplo 000737.'), 404
        return render_template('asset_portal.html', identifier=normalized)

    @app.get('/api/patrimonios/<identifier>')
    @login_required('can_view')
    def asset_portal_api(identifier):
        allowed()
        e = find(identifier)
        equipment = {'patrimonio': e.patrimonio, 'manufacturer': e.marca,
                     'model': e.nome_equipamento_rfm, 'serial': getattr(e, 'numero_serie', None) or e.service_tag,
                     'service_tag': e.service_tag, 'processor': e.processador,
                     'memory_gb': e.memoria_gb, 'storage_gb': e.armazenamento_gb,
                     'os': e.windows_versao, 'responsible': e.usuario_final,
                     'department': e.departamento or e.setor_usuario,
                     'status': e.status_equipamento, 'updated_at': iso(e.updated_at)}
        # Equipment data remains available even while the integration is unavailable.
        data = {'equipment': equipment, 'warranty': warranty_data(e), 'checked_at': now_iso(),
                'qr_url': asset_url(e.patrimonio.upper()),
                'acronis_url': url_for('asset_portal_acronis', identifier=e.patrimonio)}
        return jsonify(data)

    @app.get('/api/patrimonios/<identifier>/acronis')
    @login_required('can_view')
    def asset_portal_acronis(identifier):
        allowed()
        e = find(identifier)
        return jsonify(lookup.get(e.patrimonio.upper(), e.service_tag))

    @app.get('/ativo/<identifier>/qr.svg')
    @login_required('can_view')
    def asset_portal_qr(identifier):
        allowed()
        e = find(identifier)
        import sys
        from pathlib import Path
        vendor = str(Path(__file__).resolve().parent / 'portal_vendor')
        if vendor not in sys.path:
            sys.path.append(vendor)
        import qrcode
        from qrcode.image.svg import SvgPathImage
        image = qrcode.make(asset_url(e.patrimonio.upper()), image_factory=SvgPathImage, border=4)
        buffer = io.BytesIO()
        image.save(buffer)
        return Response(buffer.getvalue(), mimetype='image/svg+xml',
                        headers={'Content-Disposition': 'attachment; filename="' + e.patrimonio.upper() + '.svg"'})

    @app.after_request
    def asset_portal_headers(response):
        if request.endpoint and request.endpoint.startswith('asset_portal_'):
            response.headers['Cache-Control'] = 'no-store, private'
            response.headers['X-Robots-Tag'] = 'noindex, nofollow'
            response.headers['Referrer-Policy'] = 'same-origin'
        return response
