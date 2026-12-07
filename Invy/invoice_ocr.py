"""Add local OCR only when the existing PDF extractor finds no text."""
import json
import re
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path


def install_invoice_ocr():
    from services import invoices
    original = invoices.extrair_texto_pdf
    analyse = invoices.analisar_texto_nota_fiscal_pdf
    if getattr(original, '_ocr_enabled', False):
        return

    def extract(source):
        text = original(source)
        if str(text or '').strip():
            return text
        root = Path(__file__).resolve().parent
        python = Path((root / 'invoice_ocr_python.txt').read_text(encoding='utf-8').strip())
        if not python.is_file():
            raise RuntimeError('Python do OCR nao encontrado. Reconfigure invoice_ocr_python.txt.')
        # Upload streams are copied without changing their current position.
        temporary = None
        position = None
        try:
            if hasattr(source, 'read'):
                position = source.tell()
                source.seek(0)
                with tempfile.NamedTemporaryFile(suffix='.pdf', delete=False) as handle:
                    handle.write(source.read())
                    temporary = Path(handle.name)
                path = temporary
            else:
                path = Path(source).resolve()
            result = subprocess.run(
                [str(python), str(root / 'invoice_ocr_worker.py'), str(path)],
                capture_output=True, text=True, encoding='utf-8', timeout=180,
                creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
            )
            try:
                data = json.loads(result.stdout)
            except ValueError:
                raise RuntimeError('Falha no OCR local. Verifique as dependencias do Python configurado.') from None
            if result.returncode or data.get('error'):
                raise RuntimeError('Falha no OCR local: ' + data.get('error', 'erro de execucao'))
            return '[INVY OCR]\n' + data['text']
        finally:
            if position is not None:
                source.seek(position)
            if temporary:
                temporary.unlink(missing_ok=True)

    def analyse_text(text):
        result = analyse(text)
        if not text.startswith('[INVY OCR]'):
            return result
        products = []
        money = lambda s: Decimal(s.replace('.', '').replace(',', '.'))
        for line in text.splitlines():
            columns = re.split(r'\s{2,}', line.strip())
            if len(columns) < 8 or not re.fullmatch(r'\d{3,}', columns[0]):
                continue
            if not re.fullmatch(r'\d{8}', columns[2]):
                continue
            values = columns[6:]
            quantity = None
            if re.fullmatch(r'\d+(?:[,.]\d+)?', values[0]) and ',' not in values[0]:
                quantity = int(values[0])
            elif len(values) >= 2 and all(re.fullmatch(r'[\d.]+,\d{2}', v) for v in values[:2]):
                unit, total = map(money, values[:2])
                if unit > 0 and total / unit == (total / unit).to_integral_value():
                    quantity = int(total / unit)
            if quantity and quantity > 0:
                products.append({'descricao': columns[1], 'quantidade': quantity,
                                 'observacoes': 'Detectado por OCR; confira com a nota original.'})
        if products:
            result['itens_sem_tag'] = products
            result['produtos_detectados'] = products
        # The issuer's additional-information block is more reliable than the receipt header.
        issuer = re.search(r'Nova\s+Razao\s+Social\s*:\s*(.+?)(?:\s{2,}|\n|$)', text, re.I)
        if issuer:
            result['fornecedor'] = issuer.group(1).strip()
        recipient = re.search(r'NOME/RAZAO[^\n]*\n(.+?)\s{2,}\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}', text)
        if recipient:
            result['pagante'] = recipient.group(1).strip()
        return result

    extract._ocr_enabled = True
    invoices.extrair_texto_pdf = extract
    invoices.analisar_texto_nota_fiscal_pdf = analyse_text
