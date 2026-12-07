"""Remove the About screen without changing licensing or update enforcement."""
from flask import redirect, url_for


def install_retired_about(app):
    if 'licenca_status' not in app.view_functions:
        return

    def retired_about():
        response = redirect(url_for('dashboard'))
        response.headers['Cache-Control'] = 'no-store'
        return response

    app.view_functions['licenca_status'] = retired_about
