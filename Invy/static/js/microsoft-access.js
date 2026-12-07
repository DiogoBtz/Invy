(() => {
    const buttons = [...document.querySelectorAll('[data-access-filter]')];
    const rows = [...document.querySelectorAll('[data-access-status]')];
    let filter = 'all';
    function update() {
        let visible = 0;
        for (const row of rows) {
            const status = row.dataset.accessStatus;
            const matches = filter === 'all' || filter === status || (filter === 'blocked' && ['denied', 'revoked'].includes(status));
            row.hidden = !matches;
            if (!row.hidden) visible++;
        }
        document.getElementById('access-empty').hidden = visible > 0;
    }
    buttons.forEach(button => button.addEventListener('click', () => {
        filter = button.dataset.accessFilter;
        buttons.forEach(item => item.setAttribute('aria-pressed', String(item === button)));
        update();
    }));
})();
