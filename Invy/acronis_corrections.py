"""Correcoes de classificacao aplicadas antes de carregar as rotas compiladas."""
import re


def install_acronis_corrections():
    from services import acronis_client

    def classify_application(application):
        # Compara palavras do nome; nao concatena nome/fornecedor removendo espacos.
        # "Mozilla Maintenance" nao pode formar o termo "llama".
        name = str(application.get('name') or application.get('displayName')
                   or application.get('applicationName') or '')
        for family, signatures in acronis_client.GENAI_APPLICATION_SIGNATURES:
            for signature in signatures:
                pattern = r'(?<!\w)' + re.escape(signature).replace(r'\ ', r'\s+') + r'(?!\w)'
                if re.search(pattern, name, flags=re.IGNORECASE):
                    return family, signature
        return '', ''

    acronis_client._classify_genai_application = classify_application
