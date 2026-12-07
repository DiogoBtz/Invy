"""Run with python -B -m unittest test_dell_credentials; synthetic secrets only."""
import os
from pathlib import Path
import tempfile
import unittest
import warnings

from dell_credentials import (_crypt, _validate, credential_path, load_dell_credentials,
                              read_credentials, save_credentials)


@unittest.skipUnless(os.name == 'nt', 'Windows DPAPI required')
class ProtectedDellCredentialsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name) / 'private' / 'credentials.dpapi'

    def save(self):
        return save_credentials('fixture-client', 'fixture-secret-not-real', self.path)

    def test_encrypted_round_trip_and_no_plaintext_or_temporary_files(self):
        self.save()
        self.assertEqual(read_credentials(self.path)['client_secret'], 'fixture-secret-not-real')
        self.assertNotIn(b'fixture-secret-not-real', self.path.read_bytes())
        self.assertNotIn(b'fixture-client', self.path.read_bytes())
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_current_credentials_replace_stale_values_but_keep_user_settings(self):
        self.save()
        target = {'DELL_API_CLIENT_SECRET': 'stale', 'DELL_API_ENABLED': 'false', 'OTHER': 'keep'}
        self.assertTrue(load_dell_credentials(self.path, target))
        self.assertEqual(target['DELL_API_CLIENT_SECRET'], 'fixture-secret-not-real')
        self.assertEqual(target['DELL_API_ENABLED'], 'false')
        self.assertEqual(target['OTHER'], 'keep')

    def test_missing_store_preserves_compatibility(self):
        target = {'OTHER': 'keep'}
        self.assertFalse(load_dell_credentials(self.path, target))
        self.assertEqual(target, {'OTHER': 'keep'})

    def test_corrupt_store_disables_only_dell_and_never_reports_credentials(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b'corrupted-fixture-secret')
        target = {'OTHER': 'keep'}
        with warnings.catch_warnings(record=True) as captured:
            warnings.simplefilter('always')
            self.assertFalse(load_dell_credentials(self.path, target))
        self.assertEqual(target, {'OTHER': 'keep', 'DELL_API_ENABLED': 'false'})
        self.assertEqual(len(captured), 1)
        self.assertNotIn('corrupted-fixture-secret', str(captured[0].message))

    def test_tampering_is_rejected(self):
        self.save()
        payload = bytearray(self.path.read_bytes())
        payload[-1] ^= 1
        self.path.write_bytes(payload)
        with warnings.catch_warnings():
            warnings.simplefilter('ignore')
            self.assertFalse(load_dell_credentials(self.path, {}))

    def test_valid_ciphertext_with_invalid_schema_is_rejected(self):
        self.path.parent.mkdir()
        self.path.write_bytes(_crypt(b'{"version":99,"client_id":"fixture","client_secret":"fixture"}'))
        with self.assertRaises(ValueError):
            read_credentials(self.path)

    def test_control_characters_empty_values_and_extra_fields_are_rejected(self):
        for secret in ['', None, 'fixture\ninvalid', 'x' * 513]:
            with self.subTest(secret_type=type(secret).__name__), self.assertRaises(ValueError):
                save_credentials('fixture', secret, self.path)
        with self.assertRaises(ValueError):
            _validate({'version': 1, 'client_id': 'fixture', 'client_secret': 'fixture', 'extra': True})
        self.assertFalse(self.path.exists())

    def test_oversized_store_is_rejected_before_decryption(self):
        self.path.parent.mkdir()
        self.path.write_bytes(b'x' * 65537)
        with self.assertRaises(ValueError):
            read_credentials(self.path)

    def test_default_store_is_in_local_appdata_outside_the_project(self):
        self.assertTrue(credential_path().is_relative_to(Path(os.environ['LOCALAPPDATA'])))
        self.assertNotIn('OneDrive', str(credential_path()))

    def test_bootstrap_loads_credentials_before_dotenv_and_compiled_core(self):
        source = Path(__file__).with_name('Main.py').read_text(encoding='utf-8')
        self.assertLess(source.index('load_dell_credentials()'), source.index('load_dotenv('))
        self.assertLess(source.index('load_dell_credentials()'), source.index('_spec.loader.exec_module'))


if __name__ == '__main__':
    unittest.main()
