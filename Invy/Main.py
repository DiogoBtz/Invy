"""Load the original compiled INVY core and install the recovery extension."""
import importlib
import importlib.util
import sys
from pathlib import Path

_runtime_root = Path(__file__).resolve().parent
from dell_credentials import load_dell_credentials
load_dell_credentials()
from dotenv import load_dotenv
load_dotenv(_runtime_root / '.env', override=False)
from m365_company_sync import install_m365_company_sync
install_m365_company_sync()
from acronis_corrections import install_acronis_corrections
install_acronis_corrections()
from invoice_ocr import install_invoice_ocr
install_invoice_ocr()
_core_path = _runtime_root / 'security_core' / 'Main.cp312-win_amd64.pyd'
if not _core_path.is_file():
    raise RuntimeError('Original INVY core is missing from security_core')

# Frozen packages already provide this registry. Standalone Python validation
# uses the same shipped route modules with a compatible explicit registry.
import routes as _routes
if not hasattr(_routes, 'register_routes'):
    def _register_routes(app):
        for name in ('auth','dashboard','equipamentos','usuarios','notas_fiscais','microsoft365',
                     'colaboradores','docusign','relatorios','logs','importacao','qualidade','licenciamento'):
            module = importlib.import_module('routes.'+name)
            for attr in dir(module):
                if attr.startswith('register_') and attr.endswith('_routes'):
                    getattr(module,attr)(app)
    _routes.register_routes = _register_routes

_spec = importlib.util.spec_from_file_location('Main', _core_path)
_core = importlib.util.module_from_spec(_spec)
_core.__file__ = str(_runtime_root / 'Main.cp312-win_amd64.pyd')
sys.modules['Main'] = _core
_spec.loader.exec_module(_core)

from password_recovery import install_password_recovery
def _install(app):
    # The original DLL is stored in a subdirectory; web assets stay in Invy.
    app.root_path = str(_runtime_root)
    app.template_folder = str(_runtime_root / 'templates')
    app.static_folder = str(_runtime_root / 'static')
    from jinja2 import FileSystemLoader
    app.jinja_loader = FileSystemLoader(app.template_folder)
    install_password_recovery(app)
    from bulk_signed_sync import install_bulk_signed_sync
    install_bulk_signed_sync(app)
    from asset_portal import install_asset_portal
    install_asset_portal(app)
    from m365_purchase_links import install_m365_purchase_links
    install_m365_purchase_links(app)
    from rich_search import install_rich_search
    install_rich_search(app)
    from former_collaborators import install_former_collaborators
    install_former_collaborators(app)
    from invydesk import install_invydesk
    install_invydesk(app)
    from retired_rh import install_retired_rh
    install_retired_rh(app)
    from retired_about import install_retired_about
    install_retired_about(app)
    from ecosystem import install_ecosystem
    install_ecosystem(app)
    from microsoft_login import install_microsoft_login
    install_microsoft_login(app)
    from microsoft_access import install_microsoft_access
    install_microsoft_access(app)
    from warranty_feedback import install_warranty_feedback
    install_warranty_feedback(app)
    return app

_original_factory = _core.create_app
def _recovery_factory():
    return _install(_original_factory())
_core.create_app = _recovery_factory
_install(_core.app)
