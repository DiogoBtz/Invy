/* Presentation only. Native disclosures remain usable without this script. */
(() => {
    if (!document.body.matches('.app-body.rfm-app')) return;
    let dispose = () => {};
    function setup() {
        dispose();
        const events = new AbortController(), animations = new Set();
        const switches = document.querySelectorAll('[data-rfm-apps]');
        switches.forEach((details) => {
            const trigger = details.querySelector('summary');
            const sync = () => trigger.setAttribute('aria-expanded', String(details.open));
            details.addEventListener('toggle', sync, {signal: events.signal});
            trigger.addEventListener('keydown', (event) => {
                if (event.key !== 'ArrowDown') return;
                event.preventDefault();details.open = true;
                requestAnimationFrame(() => details.querySelector('a')?.focus());
            }, {signal: events.signal});
            sync();
        });
        document.addEventListener('pointerdown', (event) => {
            switches.forEach(details => {if (details.open && !details.contains(event.target)) details.open = false;});
        }, {signal: events.signal});
        document.addEventListener('keydown', (event) => {
            if (event.key !== 'Escape') return;
            switches.forEach(details => {
                if (details.open) {details.open = false;details.querySelector('summary').focus();}
            });
        }, {signal: events.signal});
        const motion = matchMedia('(prefers-reduced-motion: reduce)');
        let observer;
        const stopMotion = () => {observer?.disconnect();animations.forEach(effect => effect.cancel());animations.clear();};
        if (!motion.matches && 'IntersectionObserver' in window) {
            const targets = Array.from(document.querySelectorAll('.dashboard-grid > .panel, .dashboard-bi-panel')).slice(0,3);
            let remaining = targets.length;
            observer = new IntersectionObserver(entries => {
                entries.forEach(entry => {
                    if (!entry.isIntersecting) return;
                    observer.unobserve(entry.target);
                    if (typeof entry.target.animate === 'function') {
                        const effect = entry.target.animate([{opacity:.96,transform:'translateY(4px)'},{opacity:1,transform:'none'}], {duration:200,easing:'ease-out'});
                        animations.add(effect);effect.onfinish = effect.oncancel = () => animations.delete(effect);
                    }
                    if (--remaining === 0) observer.disconnect();
                });
            }, {threshold:.05});
            targets.forEach(target => observer.observe(target));
        }
        motion.addEventListener('change', stopMotion, {signal: events.signal});
        dispose = () => {events.abort();stopMotion();};
    }
    setup();
    addEventListener('pagehide', () => dispose());
    addEventListener('pageshow', event => {if (event.persisted) setup();});
})();
