"""Retire the duplicate HR request workflow shipped in the compiled core."""
from flask import abort, redirect, request


RETIRED_ENDPOINTS = (
    'chamados_rh',
    'revisar_cadastro_rh',
    'atualizar_status_cadastro_rh',
)


def install_retired_rh(app):
    """Keep old URLs safe without modifying inventory or historical records."""
    def retired_request(**kwargs):
        if request.method in ('GET', 'HEAD'):
            response = redirect(app.config['CHAMADOS_URL'], code=302)
            response.headers['Cache-Control'] = 'no-store'
            return response
        abort(410, description='Este fluxo foi encerrado no INVY. Utilize o Scope.')

    for endpoint in RETIRED_ENDPOINTS:
        if endpoint in app.view_functions:
            app.view_functions[endpoint] = retired_request
