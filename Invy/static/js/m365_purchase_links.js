function showPurchaseLinks() {
    const sections = document.querySelectorAll('.m365-purchase-detail');
    sections.forEach(section => { section.open = true; });
    sections[0]?.scrollIntoView({behavior: 'smooth', block: 'center'});
}
document.querySelector('[data-open-purchases]')?.addEventListener('click', showPurchaseLinks);
if (location.hash === '#empresa-compradora') showPurchaseLinks();
if (location.hash.startsWith('#produto-')) {
    document.querySelector(location.hash)?.querySelectorAll('details').forEach(section => { section.open = true; });
}
document.querySelector('[data-refresh-licenses]')?.addEventListener('submit', event => {
    const button = event.target.querySelector('button');
    button.disabled = true;
    button.textContent = 'Atualizando…';
});
