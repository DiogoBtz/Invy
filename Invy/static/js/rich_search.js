(() => {
  document.querySelectorAll('[data-rich-search]').forEach(form => {
    const input = form.querySelector('input[type="text"], input:not([type])');
    if (!input) return;
    let timer, controller, version = 0;
    const panel = document.createElement('div'); panel.className = 'rich-search-results'; panel.hidden = true;
    panel.setAttribute('aria-live', 'polite'); form.append(panel);
    input.autocomplete = 'off'; input.setAttribute('aria-expanded', 'false');
    const close = () => { panel.hidden = true; input.setAttribute('aria-expanded', 'false'); };
    const search = async (submit = false) => {
      const query = input.value.trim(), current = ++version;
      controller?.abort();
      if (!query) { close(); return; }
      controller = new AbortController();
      try {
        const url = new URL('/api/busca-inventario', location.origin);
        url.searchParams.set('q', query); url.searchParams.set('scope', form.dataset.richSearch);
        const response = await fetch(url, {signal: controller.signal, credentials: 'same-origin'});
        if (current !== version) return;
        if (response.redirected && new URL(response.url).pathname === '/login') { location.assign(response.url); return; }
        if (!response.ok) throw new Error('search');
        const data = await response.json();
        if (current !== version) return;
        if (submit && data.total === 1) { location.assign(data.items[0].url); return; }
        panel.replaceChildren();
        const heading = document.createElement('div'); heading.className = 'rich-search-count';
        heading.textContent = data.total ? `${data.total} resultado(s)${data.total > 20 ? ' · mostrando os primeiros 20' : ''}` : 'Nenhum equipamento encontrado.';
        panel.append(heading);
        data.items.forEach(item => {
          const link = document.createElement('a'); link.href = item.url;
          const title = document.createElement('strong'); title.textContent = item.label;
          const description = document.createElement('span'); description.textContent = [item.model, item.responsible, item.serial].filter(Boolean).join(' · ');
          link.append(title, description); panel.append(link);
        });
        panel.hidden = false; input.setAttribute('aria-expanded', 'true');
      } catch (error) {
        if (error.name === 'AbortError' || current !== version) return;
        panel.textContent = 'Não foi possível buscar agora. Tente novamente.'; panel.hidden = false;
      }
    };
    input.addEventListener('input', () => { clearTimeout(timer); ++version; controller?.abort(); timer = setTimeout(() => search(), 220); });
    input.addEventListener('keydown', event => {
      if (event.key === 'Escape') close();
      if (event.key === 'ArrowDown' && !panel.hidden) { event.preventDefault(); panel.querySelector('a')?.focus(); }
    });
    form.addEventListener('submit', event => { event.preventDefault(); clearTimeout(timer); search(true); });
    document.addEventListener('click', event => { if (!form.contains(event.target)) close(); });
  });
})();
