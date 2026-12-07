"""Original compiled route + security gates; SQLite memory and mocked Dell only."""
import os
from pathlib import Path
import re
import sys
import unittest
from unittest.mock import patch
from datetime import date

os.environ.update(DATABASE_URL='sqlite:///:memory:', DELL_API_ENABLED='false',
                  INVY_LICENSE_REQUIRED='false', INVY_LICENSE_API_URL='', DOCUSIGN_ENABLED='false',
                  CSRF_PROTECT='true')
sys.path.append(str(Path(__file__).resolve().parent.parent / 'Invy'))
from flask import Flask, jsonify, session
from models import db, Equipment, User
import security
import routes.equipamentos as routes
from services.flash_messages import unique_flash_messages
from services.warranty import parse_dell_warranty_response
from warranty_feedback import install_warranty_feedback


class WarrantyFeedbackTests(unittest.TestCase):
    def setUp(self):
        # The release has no private installation marker. Model a configured
        # installation while retaining the real login, CSRF and role checks.
        setup = patch.object(security, 'initial_setup_required', return_value=False)
        setup.start()
        self.addCleanup(setup.stop)
        self.app = Flask('warranty-feedback-fixture')
        self.app.config.update(TESTING=True, SECRET_KEY='synthetic-only', SQLALCHEMY_DATABASE_URI='sqlite:///:memory:')
        db.init_app(self.app)
        routes.register_equipamento_routes(self.app)
        self.app.add_url_rule('/login', 'login', lambda: 'fixture login')
        self.app.add_url_rule('/', 'dashboard', lambda: 'fixture dashboard')
        security.init_security(self.app)
        self.app.add_url_rule('/_csrf', 'fixture_csrf', lambda: security.csrf_input())
        self.app.add_url_rule('/_messages', 'fixture_messages', lambda: jsonify(unique_flash_messages()))
        install_warranty_feedback(self.app)
        self.context = self.app.app_context()
        self.context.push()
        self.assertEqual(str(db.engine.url), 'sqlite:///:memory:')
        db.create_all()
        self.admin = User(username='fixture-admin', full_name='Fixture Admin', active=True,
                          is_admin=True, profile='ti', can_view=True, can_edit=True)
        self.reader = User(username='fixture-reader', full_name='Fixture Reader', active=True,
                           is_admin=False, profile='ti', can_view=True, can_edit=False)
        self.asset = Equipment(patrimonio='QA000001', service_tag='FAKE123', marca='Dell',
                               tipo_equipamento='Notebook', nome_equipamento_rfm='Synthetic equipment')
        self.admin.set_password('synthetic-password-only')
        self.reader.set_password('synthetic-password-only')
        db.session.add_all([self.admin, self.reader, self.asset])
        db.session.commit()
        self.client = self.app.test_client()
        with self.client.session_transaction() as current:
            current['user_id'] = self.admin.id
        csrf = self.client.get('/_csrf').get_data(as_text=True)
        self.csrf_name = re.search(r'name="([^"]+)"', csrf).group(1)
        self.csrf_value = re.search(r'value="([^"]+)"', csrf).group(1)
        self.url = f'/equipamentos/{self.asset.id}/garantia-dell/atualizar'
        self.mock = patch.object(routes, 'sincronizar_garantia_dell', return_value=(True, 'Garantia atualizada.', 'success'))
        self.sync = self.mock.start()

    def tearDown(self):
        self.mock.stop()
        db.session.remove()
        db.drop_all()
        self.context.pop()

    def post(self, **changes):
        data = {self.csrf_name: self.csrf_value, 'next': '/fixture-return'}
        data.update(changes.pop('data', {}))
        return self.client.post(self.url, data=data, headers={'Accept': 'application/json'}, **changes)

    def test_success_uses_original_operation_and_returns_current_warranty_only(self):
        def synced(equipment):
            equipment.garantia_fim = date(2030, 6, 7)
            return True, 'Garantia atualizada.', 'success'
        self.sync.side_effect = synced
        result = self.post()
        self.assertTrue(result.json['ok'])
        self.assertEqual(result.json['category'], 'success')
        self.assertIn('2030', result.json['warranty']['date_label'])
        self.assertEqual(set(result.json['warranty']), {'code', 'label', 'date_label', 'description'})
        self.sync.assert_called_once()
        self.assertIn('no-store', result.headers['Cache-Control'])

    def test_error_and_warning_are_explicit_without_false_success(self):
        for category in ('error', 'warning'):
            self.sync.return_value = False, 'Falha ficticia de consulta.', category
            result = self.post()
            self.assertFalse(result.json['ok'])
            self.assertEqual(result.json['category'], category)
            self.assertNotIn('warranty', result.json)

    def test_no_confirmation_is_reported_as_failure(self):
        self.sync.return_value = True, '', 'success'
        result = self.post()
        self.assertFalse(result.json['ok'])
        self.assertIn('confirmou', result.json['message'])

    def test_prior_flashes_do_not_override_result_and_are_preserved(self):
        old = [('success', 'Earlier unrelated operation')]
        with self.client.session_transaction() as current:
            current['_flashes'] = old
        self.sync.return_value = False, 'Dell indisponivel.', 'warning'
        result = self.post()
        self.assertFalse(result.json['ok'])
        self.assertEqual(result.json['message'], 'Dell indisponivel.')
        with self.client.session_transaction() as current:
            self.assertEqual(current['_flashes'], old)

    def test_legacy_form_keeps_redirect_and_flash(self):
        result = self.client.post(self.url, data={self.csrf_name: self.csrf_value, 'next': '/fixture-return'})
        self.assertEqual(result.status_code, 302)
        self.assertEqual(result.headers['Location'], '/fixture-return')
        self.assertEqual(self.client.get('/_messages').json[0]['message'], 'Garantia atualizada.')

    def test_invalid_csrf_never_calls_dell(self):
        result = self.post(data={self.csrf_name: 'invalid'})
        self.assertFalse(result.json['ok'])
        self.sync.assert_not_called()

    def test_reader_without_edit_permission_never_calls_dell(self):
        with self.client.session_transaction() as current:
            current['user_id'] = self.reader.id
        result = self.post()
        self.assertFalse(result.json['ok'])
        self.assertNotIn('warranty', result.json)
        self.sync.assert_not_called()

    def test_unauthenticated_session_has_no_warranty_or_mutation(self):
        with self.client.session_transaction() as current:
            current.pop('user_id', None)
        result = self.post()
        self.assertFalse(result.json['ok'])
        self.assertEqual(result.status_code, 401)
        self.sync.assert_not_called()

    def test_missing_equipment_does_not_call_dell(self):
        self.url = '/equipamentos/999999/garantia-dell/atualizar'
        result = self.post()
        self.assertFalse(result.json['ok'])
        self.assertNotIn('warranty', result.json)
        self.sync.assert_not_called()

    def test_error_response_does_not_expose_body_or_secrets(self):
        self.app.view_functions['atualizar_garantia_dell'] = lambda **kwargs: ('private diagnostic', 500)
        result = self.post()
        self.assertEqual(result.status_code, 500)
        self.assertFalse(result.json['ok'])
        self.assertNotIn('private diagnostic', result.get_data(as_text=True))

    def test_secret_and_bearer_are_redacted_from_messages(self):
        with patch.dict(os.environ, {'DELL_API_CLIENT_SECRET': 'synthetic-secret'}):
            self.sync.return_value = False, 'synthetic-secret Bearer synthetic-token', 'error'
            result = self.post()
        self.assertNotIn('synthetic-secret', result.json['message'])
        self.assertNotIn('synthetic-token', result.json['message'])

    def test_extension_installation_is_idempotent(self):
        before = len(self.app.before_request_funcs[None]), len(self.app.after_request_funcs[None])
        install_warranty_feedback(self.app)
        self.assertEqual(before, (len(self.app.before_request_funcs[None]), len(self.app.after_request_funcs[None])))

    def test_compiled_parser_uses_extended_warranty_instead_of_expired_initial_term(self):
        result = parse_dell_warranty_response('FAKE123', [{'serviceTag': 'FAKE123', 'invalid': False,
            'productLineDescription': 'Synthetic model', 'entitlements': [
                {'startDate': '2020-06-06T05:00:00Z', 'endDate': '2021-06-07T04:59:59Z',
                 'entitlementType': 'INITIAL', 'serviceLevelDescription': 'Original support'},
                {'startDate': '2024-08-13T05:00:00Z', 'endDate': '2030-06-07T04:59:59Z',
                 'entitlementType': 'EXTENDED', 'serviceLevelDescription': 'Extended onsite support'}]}])
        self.assertEqual(result.warranty_end, date(2030, 6, 7))


if __name__ == '__main__':
    unittest.main()
