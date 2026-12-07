(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const show = (id, value) => { $(id).textContent = value; };
  const missing = value => value === null || value === undefined || value === '' ? 'Não informado' : String(value);
  const date = value => {
    if (!value) return 'Não informada';
    if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value.split('-').reverse().join('/');
    const parsed = new Date(value);
    return Number.isNaN(parsed.getTime()) ? 'Não informada' : parsed.toLocaleString('pt-BR', {timeZone: 'America/Sao_Paulo'});
  };
  const fields = (id, rows) => {
    const list = $(id); list.replaceChildren();
    rows.forEach(([label, value]) => {
      const wrap = document.createElement('div'); wrap.className = 'field';
      const dt = document.createElement('dt'); dt.textContent = label;
      const dd = document.createElement('dd'); dd.textContent = missing(value);
      wrap.append(dt, dd); list.append(wrap);
    });
  };
  const badge = (id, label, state = '') => { show(id, label); $(id).className = 'badge ' + state; };
  let running = false;
  let applications = [];
  function renderApplications() {
    const query = $('software-search').value.trim().toLocaleLowerCase('pt-BR');
    const filtered = applications.filter(app => [app.name,app.version,app.publisher].some(value => String(value || '').toLocaleLowerCase('pt-BR').includes(query)));
    const body = $('software-rows'); body.replaceChildren();
    filtered.forEach(app => {
      const row = document.createElement('tr');
      [app.name,app.version,app.publisher,app.installed_at || 'N?o informada'].forEach(value => {
        const cell = document.createElement('td'); cell.textContent = missing(value); row.append(cell);
      });
      body.append(row);
    });
    show('software-count',filtered.length+' de '+applications.length+' aplicativo(s)');
    if (!filtered.length) {
      const row = document.createElement('tr'), cell = document.createElement('td');
      cell.colSpan=4;cell.textContent=query?'Nenhum aplicativo corresponde ? busca.':'Nenhum aplicativo retornado pelo Acronis.';
      row.append(cell);body.append(row);
    }
  }
  $('software-search').addEventListener('input',renderApplications);
  async function json(url) {
    const response = await fetch(url, {headers: {'Accept': 'application/json'}, cache: 'no-store'});
    if (response.redirected || response.status === 401) throw new Error('Sua sessão expirou. Entre novamente no Invy e abra esta consulta.');
    if (response.status === 404) throw new Error('Patrimônio não encontrado. Confira o número na plaqueta.');
    if (response.status === 403) throw new Error('Seu usuário não tem permissão para consultar este patrimônio.');
    if (!response.ok) throw new Error('Não foi possível consultar agora. Tente novamente.');
    return response.json();
  }
  async function load() {
    if (running) return;
    const id = document.body.dataset.assetId;
    if (!id) return;
    running = true; $('refresh').disabled = true;
    show('feedback', 'Consultando os dados do inventário…'); $('feedback').className = 'loading';
    try {
      const data = await json('/api/patrimonios/' + encodeURIComponent(id));
      const e = data.equipment, w = data.warranty;
      show('asset-title', e.patrimonio); show('asset-model', [e.manufacturer, e.model].filter(Boolean).join(' · '));
      badge('asset-status', missing(e.status));
      fields('equipment-fields', [['Modelo',e.model],['Número de série / Service Tag',e.serial],['Processador',e.processor],['Memória RAM',e.memory_gb ? e.memory_gb+' GB' : null],['Armazenamento',e.storage_gb ? e.storage_gb+' GB' : null],['Sistema operacional',e.os],['Usuário responsável',e.responsible],['Departamento / Setor',e.department],['Situação',e.status]]);
      show('equipment-sync','Última atualização do cadastro: '+date(e.updated_at));
      badge('warranty-status',w.label,w.status);
      show('warranty-remaining',w.days_remaining === null ? 'Datas de cobertura não disponíveis' : w.days_remaining < 0 ? 'Vencida há '+Math.abs(w.days_remaining)+' dia(s)' : w.days_remaining === 0 ? 'Vence hoje' : w.days_remaining+' dia(s) restantes');
      fields('warranty-fields',[['Data de aquisição',date(w.purchase)],['Início da garantia',date(w.start)],['Vencimento',date(w.end)]]);
      show('warranty-sync', 'Fonte: '+w.source+'. Última sincronização: '+date(w.synced_at));
      show('checked-at','Inventário consultado em '+date(data.checked_at)+'. Horários de Brasília.');
      $('asset-content').hidden=false; show('feedback','');
      badge('acronis-status','Consultando…'); show('acronis-message','Buscando informações na integração do Acronis.');
      try {
        const a = await json(data.acronis_url);
        badge('acronis-status',a.label,a.status);
        show('acronis-message',a.message);
        fields('acronis-fields',[['Status do agente',a.agent_status],['?ltima varredura de aplicativos',date(a.scan_time)]]);
        show('acronis-sync','?ltima consulta: '+date(a.synced_at)+'. Atualiza??o da API a cada 5 minutos por equipamento.');
        applications = a.applications || [];
        $('software-search').value = '';
        $('software-inventory').hidden = !a.software_available;
        renderApplications();
      } catch (_) {
        badge('acronis-status','Sem informações'); show('acronis-message','Informações do Acronis indisponíveis. Os dados do inventário continuam disponíveis.');
        $('acronis-fields').replaceChildren(); show('acronis-sync',''); $('software-inventory').hidden=true; applications=[];
      }
    } catch(error) { show('feedback',error.message); $('feedback').className=''; $('asset-content').hidden=true; }
    finally { running=false; $('refresh').disabled=false; }
  }
  $('refresh').addEventListener('click',load);
  load();
})();
