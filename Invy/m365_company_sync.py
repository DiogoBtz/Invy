"""Keep the legacy collaborator company aligned with Microsoft 365."""
import json

COMPANIES = ('RFM C', 'RFM E', '2FM', 'TXAI')


def microsoft_company(user):
    # In this tenant the company is maintained in the Office field.
    office = (user.get('officeLocation') or '').strip()
    if office in COMPANIES:
        return office
    return (user.get('companyName') or '').strip() or None


def install_m365_company_sync():
    from services import microsoft_graph as graph
    if getattr(graph, '_exact_company_sync_installed', False):
        return
    original = graph._sync_legacy_collaborator_if_owned

    def sync_legacy(account, colaborador=None):
        result = original(account, colaborador)
        collaborator = colaborador if colaborador is not None else account.collaborator
        if collaborator is not None:
            raw = account.raw_user or {}
            if isinstance(raw, str):
                raw = json.loads(raw)
            company = microsoft_company(raw)
            if company:
                collaborator.empresa_colaborador = company
        return result

    graph._sync_legacy_collaborator_if_owned = sync_legacy
    graph._exact_company_sync_installed = True
