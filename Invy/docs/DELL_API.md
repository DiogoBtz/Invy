# Dell: configuração protegida

O cliente existente de garantia continua sendo utilizado, sem alterar rotas,
permissões ou gravações de equipamento. A inicialização carrega o Client ID e o
segredo de um arquivo protegido pelo Windows DPAPI antes de importar dotenv e o
núcleo compilado. Valores não ficam no código, Git, documentação ou logs.

Local: `%LOCALAPPDATA%/RFM/Invy/dell-credentials.dpapi`, fora do OneDrive. A proteção
é vinculada ao usuário Windows que configurou o arquivo. O Invy precisa executar
sob essa mesma conta; em outro computador/conta, configure novamente. Não copie o
segredo em claro para sincronizar instalações.

Configuração e rotação, no diretório do Invy, usando o Python instalado:

```powershell
python -B dell_credentials.py configure
python -B dell_credentials.py check
```

O primeiro comando solicita ambos os valores sem eco. O segundo confirma somente
a disponibilidade, sem mostrá-los. Reinicie o Invy após configurar/rotacionar.
O segredo permanece criptografado em disco porque o cliente precisa recuperá-lo
para obter tokens; removê-lo definitivamente desativa futuras autenticações.

As chaves `DELL_API_CLIENT_ID` e `DELL_API_CLIENT_SECRET` não devem ser gravadas em
`.env` depois da migração. As demais opções existentes, como ativação, endpoints
e timeout, continuam sendo lidas da configuração normal. Arquivo protegido
ausente mantém compatibilidade; arquivo inválido desativa somente a integração
Dell e emite aviso sem valores. O armazenamento privado não deve ser commitado.

O token é obtido por POST HTTPS, formulário URL-encoded com
`grant_type=client_credentials`, conforme a
[documentação de autenticação da Dell](https://developer.dell.com/apis/bea0b0d7-239f-4ee7-b3ff-6ffe6c35ccc4/versions/3.0.0/docs/Getting-an-authorization-token.md).
Tokens são transitórios, não são gravados nos relatórios.

Validação de 2026-12-07: novas credenciais aceitaram autenticação HTTP 200 e o
endpoint de garantia retornou 200 para um identificador deliberadamente inválido,
sem consultar ativos reais nem gravar banco. Testes sintéticos do DPAPI cobrem
leitura, adulteração, dados inválidos, ausência, limites e falha segura:

```powershell
python -B -m unittest test_dell_credentials -v
```

Nenhum teste deve importar a aplicação produtiva ou acessar seu SQLite. Para
revisão cruzada: conferir a ordem de inicialização em `Main.py`, conta Windows do
serviço, limpeza das chaves em claro e ausência de valores nos logs. Mensagens já
enviadas em conversas não podem ser apagadas pelo código do projeto; revogue e
substitua credenciais expostas conforme o processo administrativo da Dell.
