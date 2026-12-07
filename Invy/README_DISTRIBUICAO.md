# Invy Distribuicao

Edicao cliente do Invy para Windows. O pacote inclui somente a aplicacao; bancos,
uploads, credenciais, chaves privadas e configuracoes reais nao fazem parte da
distribuicao.

## Configuracao inicial

1. Copie `.env.example` para `.env` ao lado de `Invy.exe`.
2. Defina `SECRET_KEY`, `ADMIN_PASSWORD` e `MASTER_ADMIN_CODE` com valores fortes.
3. Mantenha todas as integracoes desligadas se nao forem usadas.
4. Inicie `Invy.exe`; o SQLite sera criado localmente.

## Integracoes opcionais

Dell, Microsoft Graph e DocuSign sao opcionais. Os campos no `.env.example`
funcionam apenas como modelo e ficam vazios. O cliente deve obter suas proprias
credenciais junto a cada fornecedor. Microsoft Graph e DocuSign usam o `.env`
local. Para Dell, execute `python -B dell_credentials.py configure`: o segredo
fica criptografado pelo Windows fora do OneDrive, nunca no Git. Consulte
`docs/DELL_API.md` e reinicie o Invy depois de configurar.

Nunca envie `.env`, bancos, certificados, chaves privadas ou arquivos de clientes
ao GitHub. O `.gitignore` deste projeto ja bloqueia esses itens.

## Gerar o pacote

Execute `build_invy_exe.bat`. O resultado para entrega fica em `releases/` e
contem apenas a edicao cliente. O executavel empacota o codigo Python, mas isso nao
substitui a protecao de segredos: nenhuma credencial deve ser embutida nele.

## Atualização de 07/12/2026

Esta versão inclui as correções de autenticação/configuração Dell, retorno
persistente da consulta de garantia, resumo salvo ao abrir o cadastro, decoração
natalina do login/menu e os fontes das extensões atualmente utilizadas.

Mantenha a estrutura `Main.py` + `security_core/Main.cp312-win_amd64.pyd`. O núcleo
compilado original foi apenas movido, sem mudança de conteúdo; deixar a cópia
antiga ao lado de `Main.py` faz o Python priorizar o binário e ignorar o carregador.
O executável distribuído e as demais bibliotecas existentes foram preservados.

Não sobrescreva `.env`, banco, anexos ou credenciais privadas ao atualizar uma
instalação. A configuração Dell é específica da conta Windows. Atualizar o GitHub
não reinicia nem implanta automaticamente o serviço em execução.
