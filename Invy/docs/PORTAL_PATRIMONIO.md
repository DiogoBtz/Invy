# Consulta de patrimônio

Integrada ao Flask, ao SQLAlchemy e ao login do Invy. Não cria banco nem altera os equipamentos.

- `/patrimonios`: formulário de consulta.
- `/ativo/000737` ou `/ativo/RFM000737`: página do equipamento.
- `/api/patrimonios/000737`: dados autorizados do cadastro e garantia.
- `/api/patrimonios/000737/acronis`: consulta ao cliente Acronis existente.
- `/ativo/000737/qr.svg`: download do QR Code da página.

As rotas exigem conta ativa com permissão de visualização de equipamentos ou administrador. O perfil RH não recebe acesso por esta extensão. O QR Code não concede acesso e contém apenas a URL. Não são retornados CPF, e-mail, documentos anexos, credenciais, IDs de tenant ou respostas brutas das integrações.

## Endereço dos QR Codes

O padrão é `https://invy.rfm.com.br`. Para usar outro endereço, configure no `.env`:

```env
INVY_ASSET_BASE_URL=https://patrimonio.rfm.com.br
```

Reinicie o Invy após mudar a variável. Um domínio alternativo precisa de DNS, certificado e proxy para a mesma aplicação, incluindo suas rotas de login, API e arquivos estáticos. A extensão não cria o domínio nem modifica o DNS. Não imprima plaquetas com domínio ainda não configurado.

## Integrações e datas

A garantia usa somente o cadastro e a nota fiscal vinculada. Verde: mais de 90 dias restantes. Amarelo: de zero a 90 dias. Vermelho: vencida. Cinza: vencimento ausente. O botão de atualização não altera o cadastro nem dispara a sincronização de garantia Dell. A integração Dell continua sujeita a credenciais válidas.

O serviço Acronis disponível confirma a presença e o estado online do agente. A extensão só aceita correspondência exata pelo patrimônio ou Service Tag. A API atual utilizada não fornece histórico de backup nem confirmação de proteção: esses campos permanecem não informados. Agente online não significa backup realizado ou proteção confirmada.

Os resultados e falhas do Acronis ficam em cache em memória por cinco minutos por equipamento, limitado a 256 entradas. Reiniciar o processo limpa esse cache. Dados do inventário são consultados novamente a cada atualização. Horários são exibidos em Brasília.

## Validação

`python tools/test_asset_portal.py` executa testes isolados em SQLite em memória: acesso anônimo, conta sem permissão, inativa e RH, consulta e QR Code, identificadores inválidos/inexistentes, limites de garantia e falha de API com cache. Nenhuma chamada externa é feita nesses testes.

A extensão é carregada por `Main.py`. Os arquivos de interface são `templates/asset_portal.html`, `static/css/asset_portal.css` e `static/js/asset_portal.js`. A biblioteca de geração de QR Code fica em `portal_vendor` e não depende de serviço externo.
