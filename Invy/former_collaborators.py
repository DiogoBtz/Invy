"""Read-only lookup of recorded equipment holders, including deleted users."""
from flask import abort, current_app, has_request_context, make_response, render_template, request
from sqlalchemy import event, or_, text
from sqlalchemy.orm import Session, with_loader_criteria
from models import db, Equipment
from security import current_user, login_required
from rich_search import fold


def current_lookup_only(state):
    """Keep historical holders out of the general equipment lookup."""
    if not state.is_select or not has_request_context():
        return
    if not current_app.extensions.get('former_collaborators_lookup'):
        return
    if request.endpoint != 'historico_service_tag':
        return
    query = request.args.get('busca', '').strip()
    # Explicit equipment links must still open their complete timeline.
    if not query or request.args.get('equipamento_id') or request.args.get('service_tag'):
        return
    pattern = '%' + query + '%'
    fields = ('patrimonio', 'service_tag', 'numero_acessorio', 'monitor_patrimonio',
              'nome_equipamento_rfm', 'usuario_final', 'email_colaborador',
              'empresa_colaborador', 'pagante', 'monitor_pagante', 'setor_usuario',
              'departamento', 'localizacao', 'peca_trocada')
    condition = or_(*(getattr(Equipment, field).ilike(pattern) for field in fields))
    state.statement = state.statement.options(with_loader_criteria(
        Equipment, condition, include_aliases=True))


def find_holders(session, query):
    tokens = fold(query).split()
    if not tokens:
        return []
    # Historical names survive collaborator deletion and reassignment.
    rows = session.execute(text('''
        SELECT h.equipment_id, h.usuario_final AS former_name,
               h.data_evento, h.created_at, h.service_tag AS historical_serial,
               e.patrimonio, e.service_tag, e.nome_equipamento_rfm AS model,
               e.usuario_final AS current_name, e.status_equipamento AS status
        FROM equipment_history h
        LEFT JOIN equipments e ON e.id = h.equipment_id
        WHERE h.usuario_final IS NOT NULL AND trim(h.usuario_final) <> ''
        ORDER BY h.data_evento DESC, h.created_at DESC, h.id DESC
    ''')).mappings()
    grouped = {}
    for row in rows:
        searchable = fold(' '.join(str(row[k] or '') for k in
                                  ('former_name', 'patrimonio', 'service_tag', 'historical_serial')))
        if not all(token in searchable for token in tokens):
            continue
        key = (row['equipment_id'], fold(row['former_name']).split(' rfm')[0])
        date = str(row['data_evento'] or row['created_at'] or '')[:10]
        if key not in grouped:
            grouped[key] = dict(row, first_seen=date, last_seen=date)
        elif date:
            grouped[key]['first_seen'] = min(grouped[key]['first_seen'] or date, date)
    return list(grouped.values())


def install_former_collaborators(app):
    if 'former_collaborators' in app.view_functions:
        return
    app.extensions['former_collaborators_lookup'] = True
    if not event.contains(Session, 'do_orm_execute', current_lookup_only):
        event.listen(Session, 'do_orm_execute', current_lookup_only)

    @app.get('/antigos-colaboradores')
    @login_required('can_view')
    def former_collaborators():
        user = current_user()
        if not user or not user.active or (user.is_rh and not user.is_admin):
            abort(403)
        query = request.args.get('q', '').strip()
        if len(query) > 100:
            abort(400)
        results = find_holders(db.session, query) if query else []
        response = make_response(render_template(
            'former_collaborators.html', query=query, results=results,
            active_page='former_collaborators', page_title='Antigos colaboradores - Invy'))
        response.headers['Cache-Control'] = 'no-store, private'
        return response
