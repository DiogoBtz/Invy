/* Decoração natalina (1/dez a 6/jan): gorro no logo, luzes, saudação e neve leve.
   Sem requisições, armazenamento, timers ou estado da aplicação; só elementos decorativos. */
(() => {
  'use strict';
  const today = new Date();
  const christmas = today.getMonth() === 11 || (today.getMonth() === 0 && today.getDate() <= 6);
  if (!christmas) {
    delete document.documentElement.dataset.invySeason;
    return;
  }
  document.documentElement.dataset.invySeason = 'natal';
  if (!document.body || document.querySelector('.invy-snow')) return;
  // Mesma distribuição determinística da neve do Scope (42 flocos, atrasos negativos = já caindo).
  const snow = document.createElement('div');
  snow.className = 'invy-snow';
  snow.setAttribute('aria-hidden', 'true');
  for (let i = 0; i < 42; i += 1) {
    const flake = document.createElement('i');
    flake.style.left = `${(i * 37 + 11) % 100}%`;
    flake.style.setProperty('--d', `${-((i * 1.37) % 14)}s`);
    flake.style.setProperty('--t', `${10 + (i * 1.7) % 8}s`);
    flake.style.setProperty('--s', `${4 + (i * 7) % 5}px`);
    flake.style.setProperty('--x', `${((i % 5) - 2) * 22}px`);
    snow.appendChild(flake);
  }
  document.body.appendChild(snow);
})();
