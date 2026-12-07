/* Decoration only: reuse the existing seasonal layer without touching the form. */
(() => {
  'use strict';
  const login = document.querySelector('.rfm-login');
  if (!login || document.documentElement.dataset.invySeason !== 'natal') return;
  const panel = login.querySelector('.rfm-login__institutional');
  if (!panel) return;
  login.classList.add('rfm-login--christmas');
  const snow = document.querySelector('.invy-snow');
  if (snow) panel.appendChild(snow);
  if (!panel.querySelector('.rfm-login__festive-lights')) {
    const lights = document.createElement('span');
    lights.className = 'rfm-login__festive-lights';
    lights.setAttribute('aria-hidden', 'true');
    panel.appendChild(lights);
  }
  const introduction = panel.querySelector('.rfm-login__introduction');
  if (introduction && !introduction.querySelector('.rfm-login__seasonal-greeting')) {
    const greeting = document.createElement('p');
    greeting.className = 'rfm-login__seasonal-greeting';
    greeting.textContent = 'Boas festas!';
    introduction.appendChild(greeting);
  }
})();
