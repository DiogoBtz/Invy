(() => {
    const link = document.getElementById('microsoft-login-continue');
    if (!link) return;
    const destination = new URL(link.href);
    if (destination.protocol === 'https:' && destination.hostname === 'login.microsoftonline.com') {
        window.location.replace(destination.href);
    }
})();
