/* Enhance the existing CSRF-protected form. No parallel warranty endpoint. */
(() => {
  'use strict';
  if (!window.fetch || !window.AbortController) return;
  document.querySelectorAll('form[data-warranty-update]').forEach((form) => {
    const button = form.querySelector('button[type="submit"]');
    const result = form.querySelector('[data-warranty-result]');
    if (!button || !result) return;
    let pending = false;
    const show = (message, category) => {
      result.textContent = message;
      result.dataset.category = category;
      result.setAttribute('role', category === 'error' ? 'alert' : 'status');
      result.hidden = false;
    };
    // The card is rendered from the saved record, even when its details are closed.
    // Restore the summary on every visit without fetching Dell or using browser storage.
    const savedCard = document.querySelector('.warranty-form-card');
    const savedDate = savedCard?.querySelector('strong')?.textContent.match(/\b\d{2}\/\d{2}\/\d{4}\b/)?.[0];
    if (savedDate) {
      const code = savedCard.dataset.warranty;
      const expired = code === 'vencida';
      show(`Garantia ${expired ? 'vencida em' : 'salva até'} ${savedDate}.`,
        expired || code === 'vencendo' ? 'warning' : 'success');
    }
    form.addEventListener('submit', async (event) => {
      event.preventDefault();
      if (pending) return;
      const url = new URL(form.action, location.href);
      if (url.origin !== location.origin) {
        show('O endereço de consulta é inválido.', 'error');
        return;
      }
      pending = true;
      const label = button.textContent;
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 45000);
      const body = new FormData(form);
      button.disabled = true;
      button.textContent = 'Consultando Dell…';
      form.setAttribute('aria-busy', 'true');
      show('Consultando a garantia na Dell. Aguarde…', 'loading');
      try {
        const response = await fetch(url, {method: 'POST', body, credentials: 'same-origin',
          headers: {Accept: 'application/json'}, signal: controller.signal});
        if (response.redirected || !response.headers.get('Content-Type')?.includes('application/json')) {
          throw new Error('O servidor não confirmou a consulta. Atualize a página e verifique sua sessão.');
        }
        const payload = await response.json();
        if (typeof payload.ok !== 'boolean' || typeof payload.message !== 'string') {
          throw new Error('Resposta de garantia inválida. Verifique o cadastro antes de tentar novamente.');
        }
        const category = response.ok && payload.ok ? 'success' : payload.category === 'warning' ? 'warning' : 'error';
        show(payload.message, category);
        if (category === 'success' && payload.warranty) {
          document.querySelectorAll('.warranty-form-card').forEach((card) => {
            const warranty = payload.warranty;
            card.dataset.warranty = warranty.code || 'sem_data';
            const pill = card.querySelector('.warranty-pill');
            if (pill) { pill.dataset.warranty = card.dataset.warranty; pill.textContent = warranty.label || ''; }
            const date = card.querySelector('strong');
            if (date) date.textContent = warranty.date_label || '';
            const description = card.querySelector('p');
            if (description) description.textContent = warranty.description || '';
          });
        }
      } catch (error) {
        show(error.name === 'AbortError'
          ? 'A consulta demorou mais que o esperado. Verifique a garantia antes de tentar novamente.'
          : error.message || 'Falha de conexão ao consultar a Dell.', 'error');
      } finally {
        clearTimeout(timer);
        pending = false;
        button.disabled = false;
        button.textContent = label;
        form.removeAttribute('aria-busy');
      }
    });
  });
})();
