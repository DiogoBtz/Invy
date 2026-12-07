# Login Microsoft 365 no INVY

A integração usa OpenID Connect com fluxo de código e PKCE, restrito ao tenant configurado. O backend valida assinatura, emissor, destinatário, validade, nonce e estado; consulta o usuário no Graph e permite apenas contas corporativas internas ativas.

## Configuração no Microsoft Entra

No registro do aplicativo já configurado em `MS_GRAPH_CLIENT_ID`, abra **Autenticação > Adicionar uma plataforma > Web** e adicione:

```
https://invy.rfm.com.br/auth/microsoft/callback
```

Preserve os endereços existentes do Scope. Não é necessário habilitar concessão implícita. A tentativa de cadastrar esse endereço automaticamente recebeu `403 Authorization_RequestDenied`; a alteração precisa ser feita por um administrador autorizado do aplicativo.

## Ativação

As credenciais `MS_GRAPH_TENANT_ID`, `MS_GRAPH_CLIENT_ID` e `MS_GRAPH_CLIENT_SECRET` existentes são utilizadas sem exposição ao navegador. As permissões de leitura de usuários do Graph já usadas na sincronização são necessárias para validar a conta ativa.

No `.env` local:

```
INVY_MICROSOFT_LOGIN_ENABLED=true
INVY_PASSWORD_LOGIN_ENABLED=true
INVY_MICROSOFT_REDIRECT_URI=https://invy.rfm.com.br/auth/microsoft/callback
INVY_MICROSOFT_ADMIN_OBJECT_ID=<ID imutável da conta administrativa no Entra>
```

Reinicie o INVY e valide a entrada administrativa. Depois, altere `INVY_PASSWORD_LOGIN_ENABLED=false` e reinicie novamente para retirar login por senha e recuperação de senha. Sessões antigas por senha serão encerradas.

## Usuários e permissões

- A conta administrativa explicitamente configurada pelo ID do Entra pode ser criada no primeiro acesso.
- Os demais usuários têm a primeira tentativa registrada como solicitação pendente e ficam bloqueados até aprovação em **Usuários**. O administrador escolhe permissões de consulta, criação, edição e exclusão. A revogação bloqueia também sessões existentes.
- A página antiga de criação de logins foi substituída pela fila de aprovação. Os cadastros antigos foram preservados e desativados; apenas Diogo Santos permanece como administrador.
- Depois da vinculação inicial, a identidade utiliza tenant + ID imutável do usuário, e não apenas o e-mail.
- Contas convidadas, desativadas no Microsoft 365 ou sem aprovação não recebem acesso.
- A integração não altera equipamentos, colaboradores de inventário ou credenciais de sincronização.

Dependência de execução: PyJWT 2.13.0, incluída na pasta do aplicativo, com o `cryptography` já distribuído.

Validação isolada: `python tools/test_microsoft_login.py` a partir da raiz do pacote.
