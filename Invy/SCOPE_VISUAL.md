# INVY — identidade visual Scope / RFM

## Escopo aplicado

O arquivo `static/css/scope-system.css` centraliza o visual das páginas internas,
sem substituir os templates, os scripts de interação ou a arquitetura Flask/Jinja.
A referência é o Scope disponível em `SistemaChamadoRFM/src/brand.css`,
`enterprise.css` e no login já aprovado. Paleta principal: grafite `#13171f`,
cinza `#2d363e`, areia `#b5a595`, pedra `#d3c7ba`, fundo `#f5f5f4` e branco.
Títulos usam RFM Aktiv e textos usam Segoe UI.

A camada é isolada pela classe `rfm-app`. O login aprovado, seu CSS e sua
página de transição Microsoft não foram modificados nem carregam essa camada.

O visual abrange navegação, barra superior, cabeçalhos, indicadores, gráficos
existentes, tabelas, filtros, paginação, botões, formulários, detalhes, mensagens,
integrações e consulta de patrimônio. As confirmações nativas do navegador
continuam nativas; sua aparência é controlada pelo navegador.

## Arquivos da implementação

- `static/css/scope-system.css`: tokens, aliases dos tokens legados, componentes,
  estrutura compartilhada, pontos de quebra de tela e impressão.
- `templates/base.html`: classe de isolamento e carregamento da camada final.
- `templates/partials/_sidebar.html`: marca RFM, mantendo links e permissões.
- `templates/dashboard.html`: fechamento correto do bloco lateral de alertas.
- `templates/asset_portal.html`: identidade compartilhada na consulta de patrimônio.
- `templates/setup.html` e `templates/licenca_bloqueada.html`: estilos das páginas
  independentes, sem modificar seus formulários ou regras.
- `../tools/validate_scope_visual.py`: verificação de preservação funcional e
  renderização por rotas reais, usando uma cópia isolada dos dados do inventário.

Os estilos anteriores permanecem como base dos componentes específicos; a nova
camada é carregada ao final para evitar uma reescrita arriscada de aproximadamente
566 KB de estilos acumulados. As futuras alterações visuais compartilhadas devem
ser feitas na nova camada. Não adicionar regras em páginas individuais por padrão.

## Preservação e validação

O backup anterior à reformulação e os hashes dos arquivos protegidos estão no
diretório indicado em `../tmp/visual_scope_backup_path.txt`. A validação compara
as condições e loops Jinja, links, formulários, nomes/atributos de campos e botões.
Também compara os arquivos de backend, autenticação, integrações, JavaScript,
configuração, login e a estrutura do banco com o estado anterior.

Comando de verificação:

```
python tools/validate_scope_visual.py
```

O relatório fica em `output/invy-scope-visual-validation.json` na raiz do pacote.
A execução solicita apenas rotas GET em uma cópia dos dados reais. Alguns renders
podem consultar integrações em modo de leitura. Nenhuma sincronização ou operação
de gravação da aplicação é acionada na produção pelo verificador.

Foram executados também os testes isolados existentes de contrato com o Scope,
consulta de patrimônio, compras Microsoft 365, login Microsoft, aprovação de acesso,
CSRF, recuperação de senha e proteção das rotas/filtros SQL.

### Limitações da revisão

O controle do navegador foi interrompido pela ferramenta porque ela não conseguiu
confirmar a URL atual com segurança. Portanto, não houve validação visual por
capturas de tela nem execução dos gestos de navegação, redimensionamento, modais e
downloads no navegador. Os breakpoints foram revisados no CSS e as páginas foram
validadas pela renderização Jinja. Não foram enviados formulários nem executadas
exportações/sincronizações reais para verificar operações produtivas.

## Retorno ao visual anterior

Restaure apenas os templates modificados a partir do backup visual. Como o novo
CSS possui arquivo próprio, basta restaurar os links e classes desses templates
para retirar a camada. Reinicie o INVY para renovar o cache dos templates. Não
restaure banco ou `.env` para reverter uma alteração visual.


## Refinamento de 01/12/2026 — Corporate Premium

Esta revisão atualiza as limitações históricas de validação descritas acima:
houve execução no Edge automatizado, com HTML renderizado pelo aplicativo,
JavaScript real e cópia isolada dos dados. Não houve gravação em produção.
As capturas antes/depois e o relatório detalhado estão em
`../output/refinement-20261201/RELATORIO.html`.

A camada compartilhada carrega no head. Os quatro pontos de entrada usam a
versão `20261201-refine-2`, assim como o JavaScript compartilhado na base interna.
O login aprovado e os arquivos de backend foram preservados. O módulo RH
retirado na etapa anterior continua direcionando ao Scope.

Tokens semânticos, fundos, bordas e tempos ficam em `scope-system.css`.
Estoque e ausência de ocorrências ficam neutros; números positivos por si sós
não são critérios de sucesso ou criticidade. Indicadores operacionais e de
garantia usam as condições já presentes nos dados. Os cálculos não mudaram.
O azul informativo foi ajustado para contraste mínimo de 4,5:1 no fundo associado.
Novos ícones reutilizáveis estão em `templates/macros/icons.html`.

O JavaScript não zera nem anima os valores reais e não marca linhas de tabela
para entrada. As quatro entradas do Dashboard e as barras usam efeitos curtos;
as regras legadas que ocultavam seções inteiras foram neutralizadas. Movimento
reduzido desativa os efeitos. Erros e avisos importantes permanecem até serem
fechados. Não adicionar bibliotecas, listeners duplicados ou efeitos em loop.

Validação reproduzível:

- `python tools/refinement_routes.py before|after`: renderização de consultas GET
  usando cópia isolada do mesmo banco de referência.
- `python tools/refinement_browser.py before|after`: capturas, métricas locais,
  Dashboard com menu expandido/recolhido e reflow equivalente a zoom.
- `python tools/refinement_responsive.py after`: matriz das demais resoluções.
- `python tools/refinement_interactions.py after`: teclado, busca, formulários,
  confirmação cancelada, falha de integração, notificações e movimento reduzido.
- `python tools/refinement_contracts.py`: hashes protegidos, contratos de campos,
  links e igualdade de números e percentuais antes/depois.
- `python tools/refinement_report.py`: relatório consolidado com limites explícitos.

Os cenários dependem das evidências e da cópia isolada preparadas nessa revisão;
não apontar esses scripts para operações de gravação em produção. A camada
antiga `style.css` permanece como base estrutural; não foi realizada uma
reescrita geral de seus componentes. O relatório diferencia verificações
efetuadas de operações reais que não foram exercitadas.
