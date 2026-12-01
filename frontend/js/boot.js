// Dev only: no login page — sign in automatically and go to the dashboard.
// External file because the CSP (script-src 'self') blocks inline scripts.
(async () => {
    if (localStorage.getItem('vm_token')) {
        window.location.replace('dashboard.html');
        return;
    }
    try {
        const data = await API.login('admin', 'Certivane@2026', 'mrpl');
        localStorage.setItem('vm_token', data.access_token);
        localStorage.setItem('vm_user_id', data.user_id);
        localStorage.setItem('vm_org_id', data.org_id);
        localStorage.setItem('vm_role', data.role);
        localStorage.setItem('vm_username', 'admin');
        localStorage.setItem('vm_org_slug', 'mrpl');
        window.location.replace('dashboard.html');
    } catch (err) {
        document.getElementById('status').textContent =
            'Dev auto-login failed: ' + (err.message || err);
    }
})();
