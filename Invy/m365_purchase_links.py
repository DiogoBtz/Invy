"""Buyer confirmation keyed by immutable Microsoft subscription ID."""
import json
import threading
import time
from datetime import datetime, timezone

from flask import abort, flash, redirect, render_template, request, url_for
from sqlalchemy import text
from models import db, Microsoft365Subscription
from security import current_user, login_required, csrf_valid

COMPANIES = ('RFM C', 'RFM E', '2FM', 'TXAI')
_balance_cache = {}
_balance_lock = threading.Lock()


def suggestion(value):
    value = (value or '').strip().upper()
    value = {'RFMC': 'RFM C', 'RFME': 'RFM E'}.get(value, value)
    return next((c for c in COMPANIES if value in (c, c + ' LTDA')), '')


def standard_balances(users, subscriptions, buyers, user_companies):
    rows = {c: {'company': c, 'purchased': 0, 'assigned': 0} for c in (*COMPANIES, 'A confirmar')}
    sku_ids = set()
    for sub in subscriptions:
        if sub.get('skuPartNumber') != 'O365_BUSINESS_PREMIUM':
            continue
        sku_ids.add(sub.get('skuId'))
        if str(sub.get('status', '')).lower() != 'enabled':
            continue
        company = suggestion(buyers.get(sub['id'])) or 'A confirmar'
        rows[company]['purchased'] += int(sub.get('totalLicenses') or 0)
    for user in users:
        if not any(lic.get('skuId') in sku_ids for lic in user.get('assignedLicenses', [])):
            continue
        company = suggestion(user.get('officeLocation')) or suggestion(user_companies.get(user['id'])) or 'A confirmar'
        rows[company]['assigned'] += 1
    for row in rows.values():
        row['balance'] = row['purchased'] - row['assigned']
    return list(rows.values())


def live_standard_snapshot(force=False):
    from services import microsoft_graph as graph
    with _balance_lock:
        if force or time.monotonic() - _balance_cache.get('at', -1000) > 300:
            token = graph.obter_token_graph()
            users = graph._graph_paged_get('/users', token, params={'$select': 'id,officeLocation,assignedLicenses', '$top': '999'})
            subs = graph.listar_directory_subscriptions_graph()
            _balance_cache.update(at=time.monotonic(), users=users, subs=subs,
                                  checked=datetime.now(timezone.utc).strftime('%d/%m/%Y %H:%M UTC'))
        return _balance_cache


def install_m365_purchase_links(app):
    if 'm365_purchase_links' in app.view_functions:
        return
    with app.app_context(), db.engine.begin() as conn:
        conn.execute(text('''CREATE TABLE IF NOT EXISTS m365_purchase_links (
            subscription_id TEXT PRIMARY KEY, company TEXT NOT NULL,
            evidence TEXT NOT NULL, updated_by TEXT NOT NULL, updated_at TEXT NOT NULL)'''))
        conn.execute(text('''CREATE TABLE IF NOT EXISTS m365_purchase_link_history (
            id INTEGER PRIMARY KEY, subscription_id TEXT NOT NULL,
            old_value TEXT NOT NULL, new_value TEXT NOT NULL,
            updated_by TEXT NOT NULL, updated_at TEXT NOT NULL)'''))

    def clear_balance_after_manual_sync():
        if request.method == 'POST' and request.endpoint == 'sincronizar_microsoft365_admin':
            user = current_user()
            if user and user.active and (user.is_admin or user.can_edit):
                with _balance_lock:
                    _balance_cache.pop('at', None)

    app.before_request(clear_balance_after_manual_sync)

    @app.after_request
    def finish_manual_balance_refresh(response):
        if response.status_code < 400:
            clear_balance_after_manual_sync()
        return response

    @app.context_processor
    def purchase_link_context():
        if not request.path.startswith('/microsoft-365'):
            return {}
        links = {r['subscription_id']: dict(r) for r in db.session.execute(text('SELECT * FROM m365_purchase_links')).mappings()}
        entries = {}
        for sub in Microsoft365Subscription.query.all():
            entries[sub.id] = {'sid': sub.subscription_id, 'link': links.get(sub.subscription_id),
                               'suggestion': suggestion(sub.manual_billing_profile_name)}
        context = {'purchase_entries': entries, 'purchase_companies': COMPANIES}
        try:
            snapshot = live_standard_snapshot()
            buyers = {sub.subscription_id: (links[sub.subscription_id]['company'] if sub.subscription_id in links else sub.manual_billing_profile_name)
                      for sub in Microsoft365Subscription.query.all()}
            user_companies = {r[0]: r[1] for r in db.session.execute(text('SELECT graph_id,empresa_colaborador FROM microsoft365_collaborators'))}
            context.update(standard_company_balances=standard_balances(snapshot['users'], snapshot['subs'], buyers, user_companies),
                           standard_checked=snapshot['checked'])
            by_company = {row['company']: row for row in context['standard_company_balances']}
            context['standard_card_balances'] = {sub.id: by_company[suggestion(buyers.get(sub.subscription_id))]
                for sub in Microsoft365Subscription.query.all()
                if sub.sku_part_number == 'O365_BUSINESS_PREMIUM' and suggestion(buyers.get(sub.subscription_id))}
        except Exception:
            app.logger.exception('Não foi possível consultar o saldo Business Standard por empresa')
            context['standard_balance_error'] = True
        return context

    @app.post('/microsoft-365/atualizar-licencas')
    @login_required('can_view')
    def refresh_m365_available_licenses():
        user = current_user()
        if not user or (user.profile == 'rh' and not user.is_admin) or not (user.is_admin or user.can_edit):
            abort(403)
        if not csrf_valid():
            abort(400, 'Token de segurança inválido. Recarregue a página.')
        try:
            live_standard_snapshot(force=True)
            flash('Licenças e saldos atualizados na Microsoft.', 'success')
        except Exception:
            app.logger.exception('Falha ao atualizar licenças disponíveis')
            flash('Não foi possível atualizar as licenças na Microsoft. Tente novamente em alguns instantes.', 'error')
        return redirect('/microsoft-365#saldo-business-standard')

    @app.route('/microsoft365/empresas-compradoras', methods=['GET', 'POST'])
    @login_required('can_view')
    def m365_purchase_links():
        user = current_user()
        if not user or (user.profile == 'rh' and not user.is_admin):
            abort(403)
        if request.method == 'GET':
            return redirect('/microsoft-365#seus-produtos')
        if request.method == 'POST':
            if not (user.is_admin or user.can_edit):
                abort(403)
            if not csrf_valid():
                abort(400, 'Token de segurança inválido. Recarregue a página.')
            sid = request.form.get('subscription_id', '')
            sub = Microsoft365Subscription.query.filter_by(subscription_id=sid).first()
            if sub is None:
                abort(404)
            company = request.form.get('company', '').strip()
            evidence = request.form.get('evidence', '').strip()
            if company not in COMPANIES + ('',) or len(evidence) > 500:
                flash('Selecione uma empresa válida. A referência deve ter até 500 caracteres.', 'error')
                return redirect('/microsoft-365#produto-' + str(sub.id))
            now = datetime.now(timezone.utc).isoformat()
            old = db.session.execute(text('SELECT * FROM m365_purchase_links WHERE subscription_id=:sid'), {'sid': sid}).mappings().first()
            new = {'company': company, 'evidence': evidence} if company else {}
            if ({'company': old['company'], 'evidence': old['evidence']} if old else {}) != new:
                db.session.execute(text('INSERT INTO m365_purchase_link_history (subscription_id,old_value,new_value,updated_by,updated_at) VALUES (:sid,:old,:new,:who,:now)'),
                    {'sid': sid, 'old': json.dumps(dict(old) if old else {}, ensure_ascii=False), 'new': json.dumps(new, ensure_ascii=False), 'who': user.username, 'now': now})
                if company:
                    db.session.execute(text('INSERT INTO m365_purchase_links VALUES (:sid,:company,:evidence,:who,:now) ON CONFLICT(subscription_id) DO UPDATE SET company=excluded.company,evidence=excluded.evidence,updated_by=excluded.updated_by,updated_at=excluded.updated_at'),
                        {'sid': sid, 'company': company, 'evidence': evidence, 'who': user.username, 'now': now})
                    sub.manual_billing_profile_name = company
                else:
                    db.session.execute(text('DELETE FROM m365_purchase_links WHERE subscription_id=:sid'), {'sid': sid})
                    sub.manual_billing_profile_name = None
                db.session.commit()
            flash('Vínculo da empresa compradora atualizado.', 'success')
            return redirect('/microsoft-365#produto-' + str(sub.id))
