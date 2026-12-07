"""Authenticated inventory search with accent folding and ranked suggestions."""
import re
import unicodedata
from difflib import SequenceMatcher
from flask import abort, jsonify, request, url_for
from models import Equipment
from security import current_user, login_required

FIELDS = ('patrimonio', 'service_tag', 'numero_acessorio', 'monitor_patrimonio',
          'marca', 'nome_equipamento_rfm', 'nome_acessorio_rfm', 'usuario_final',
          'empresa_colaborador', 'pagante', 'departamento', 'setor_usuario',
          'localizacao', 'tipo_equipamento')


def fold(value):
    value = unicodedata.normalize('NFKD', str(value or '').lower())
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', ''.join(c for c in value if not unicodedata.combining(c))).split())


def score(query, values):
    normalized = [fold(v) for v in values]
    joined = ' '.join(normalized)
    numeric = re.fullmatch(r'(?:rfm\s*)?(\d{1,6})', query)
    if numeric and normalized[0] == 'rfm' + numeric[1].zfill(6):
        return 1000
    if query in normalized:
        return 900
    if query in joined:
        return 700
    tokens = query.split()
    if all(token in joined for token in tokens):
        return 600
    words = joined.split()
    if all(token in joined or (len(token) >= 4 and any(SequenceMatcher(None, token, word).ratio() >= .82 for word in words)) for token in tokens):
        return 300
    return 0


def install_rich_search(app):
    if 'rich_inventory_search' in app.view_functions:
        return

    @app.get('/api/busca-inventario')
    @login_required('can_view')
    def rich_inventory_search():
        user = current_user()
        if not user or not user.active or (user.is_rh and not user.is_admin):
            abort(403)
        raw = request.args.get('q', '').strip()
        if len(raw) > 100:
            abort(400)
        query = fold(raw)
        if not query:
            return jsonify(items=[], total=0)
        portal = request.args.get('scope') == 'portal'
        columns = [getattr(Equipment, field) for field in FIELDS]
        matches = []
        for row in Equipment.query.with_entities(Equipment.id, *columns).all():
            eq_id, *values = row
            tag = str(values[0] or '').strip().upper()
            if portal and not re.fullmatch(r'RFM\d{6}', tag):
                continue
            rank = score(query, values)
            if rank:
                label = tag or str(values[2] or values[1] or ('Equipamento ' + str(eq_id)))
                matches.append((rank, label, eq_id, values))
        matches.sort(key=lambda item: (-item[0], item[1], item[2]))
        items = []
        for rank, label, eq_id, values in matches[:20]:
            tag = str(values[0] or '').strip().upper()
            items.append({'label': label, 'model': values[5] or values[6] or values[4] or '',
                          'responsible': values[7] or '', 'serial': values[1] or '',
                          'url': url_for('asset_portal_page', identifier=tag) if portal else url_for('historico_service_tag', equipamento_id=eq_id)})
        response = jsonify(items=items, total=len(matches))
        response.headers['Cache-Control'] = 'no-store, private'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return response
