# Retorno da consulta de garantia Dell

O botão “Atualizar garantia Dell” da edição utiliza a rota existente
`POST /equipamentos/<equipamento_id>/garantia-dell/atualizar`. A operação original
compilada continua responsável por permissões, validação, consulta e persistência.

A rota já emitia flash de sucesso/erro/aviso, mas o aviso da interface era
temporário (5,2 segundos), sem indicador de consulta em andamento. Agora o retorno
fica ao lado do botão até a próxima tentativa; nenhum campo de edição é descartado.

`warranty_feedback.py` acrescenta somente negociação de conteúdo: quando o cliente
pede `Accept: application/json`, o retorno da mesma operação é apresentado como
`{ok, category, message, warranty?}`. A propriedade `warranty` contém apenas
`code`, `label`, `date_label` e `description`, após sucesso da operação protegida.
Não há endpoint paralelo. Postagens HTML tradicionais mantêm redirect/flash.

O observador anterior às validações somente registra mensagens antigas; sempre
retorna `None`. Os validadores originais de login, permissão e CSRF continuam
obrigatórios. Mensagens antigas não causam falso sucesso, não são consumidas pelo
novo retorno e segredos/bearer não são reproduzidos em mensagens de diagnóstico.
Respostas sem confirmação viram falha explícita. JSON não é armazenado em cache.

`static/js/warranty-feedback.js` mantém o token CSRF original em FormData,
impede envio duplicado enquanto há consulta, mostra carregamento e atualiza o
cartão de garantia após sucesso. Erros de sessão, HTML inesperado, rede e timeout
ganham mensagem persistente. Timeout não dispara repetição automática: a operação
no servidor pode já ter sido executada; confira a garantia antes de repetir.

Arquivos: extensão e instalação em `Main.py`, formulário, JS/CSS exclusivos,
`test_warranty_feedback.py` e este documento. Não são alterados outros formulários,
autenticação Microsoft ou o cliente Dell. Nenhuma dependência nova.

Validação: rota compilada e segurança reais com SQLite exclusivamente em memória,
usuários/equipamento fictícios e serviço Dell substituído por mock. Inclui sucesso,
falha/aviso, sessão, permissão, CSRF, recurso ausente, preservação de flashes, modo
HTML e proteção de mensagens. Interface validada em Edge/Chrome por interceptação
de requisições, sem servidor auxiliar ou dados reais. O RFM000661 não é modificado
durante os testes.

Após aplicar o Python/template, reinicie o processo do Invy para carregar a
extensão e o template atuais; só atualizar o navegador pode manter o código
anterior. A validação isolada não comprova que um executável antigo já foi recarregado.
