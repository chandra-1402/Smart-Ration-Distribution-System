document.addEventListener('DOMContentLoaded', () => {
    const loginScreen = document.getElementById('dealer-login-screen');
    const hopperScreen = document.getElementById('dealer-hopper-screen');
    const idInput = document.getElementById('dealer-id-input');
    const passInput = document.getElementById('dealer-pass-input');
    const loginBtn = document.getElementById('dealer-login-btn');
    const loginErr = document.getElementById('dealer-login-error');

    const logoutBtn = document.getElementById('d-logout-btn');
    const unlockBtn = document.getElementById('unlock-hopper-btn');
    const fillLockBtn = document.getElementById('fill-lock-btn');
    const cancelLockBtn = document.getElementById('cancel-lock-btn');
    const fillKgInput = document.getElementById('fill-kg-input');
    const feedbackEl = document.getElementById('d-feedback');

    let pollTimer = null;
    let currentData = null;

    if (sessionStorage.getItem('rationsetu_dealer_token')) {
        loginScreen.classList.add('hidden');
        hopperScreen.classList.remove('hidden');
        loadStatus();
        pollTimer = setInterval(loadStatus, 5000);
    }

    function getActiveShopId() {
        return sessionStorage.getItem('rationsetu_dealer_shop_id') || '';
    }

    passInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') { e.preventDefault(); loginBtn.click(); }
    });

    loginBtn.addEventListener('click', async () => {
        loginErr.classList.add('hidden');
        try {
            const res = await fetch('/api/dealer/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: idInput.value.trim(), password: passInput.value })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Invalid login');
            sessionStorage.setItem('rationsetu_dealer_token', data.token);
            sessionStorage.setItem('rationsetu_dealer_shop_id', data.dealer_shop_id);
            loginScreen.classList.add('hidden');
            hopperScreen.classList.remove('hidden');
            await loadStatus();
            pollTimer = setInterval(loadStatus, 5000);
        } catch (err) {
            loginErr.textContent = err.message;
            loginErr.classList.remove('hidden');
        }
    });

    logoutBtn.addEventListener('click', () => {
        sessionStorage.removeItem('rationsetu_dealer_token');
        sessionStorage.removeItem('rationsetu_dealer_shop_id');
        if (pollTimer) clearInterval(pollTimer);
        hopperScreen.classList.add('hidden');
        loginScreen.classList.remove('hidden');
        feedbackEl.classList.add('hidden');
    });

    async function loadStatus() {
        try {
            const shopId = getActiveShopId();
            const qs = shopId ? `&shop_id=${encodeURIComponent(shopId)}` : '';
            const res = await fetch(`/api/dealer/overview?t=${Date.now()}${qs}`, { cache: 'no-store' });
            if (!res.ok) return;
            const d = await res.json();
            currentData = d;

            document.getElementById('d-shop-tag').textContent = d.dealer_shop_id;
            document.getElementById('d-dealer-name').textContent = d.dealer_name;
            document.getElementById('d-space-note').textContent = `Available hopper space: ${d.free_space_kg.toFixed(2)} KG`;

            const lowBanner = document.getElementById('d-low-alert');
            if (d.is_low_stock) {
                document.getElementById('d-low-alert-text').textContent =
                    `Only ${d.hopper_stock_kg.toFixed(2)} KG left in hopper. Please unlock and refill from your ${d.dealer_reserve_kg.toFixed(2)} KG Govt reserve.`;
                lowBanner.classList.remove('hidden');
            } else {
                lowBanner.classList.add('hidden');
            }

            const pill = document.getElementById('d-hopper-pill');
            const lockedCtrl = document.getElementById('hopper-locked-controls');
            const unlockedCtrl = document.getElementById('hopper-unlocked-controls');

            if (d.hopper_unlocked) {
                pill.textContent = '🔓 HOPPER UNLOCKED — Ready to Fill';
                pill.className = 'hopper-pill unlocked';
                lockedCtrl.classList.add('hidden');
                unlockedCtrl.classList.remove('hidden');
            } else {
                pill.textContent = '🔒 HOPPER LOCKED';
                pill.className = 'hopper-pill locked';
                lockedCtrl.classList.remove('hidden');
                unlockedCtrl.classList.add('hidden');
            }
        } catch (e) {}
    }

    function showFeedback(msg, isError = false) {
        feedbackEl.textContent = msg;
        feedbackEl.className = `msg-box ${isError ? 'error' : 'success'}`;
        feedbackEl.classList.remove('hidden');
    }

    unlockBtn.addEventListener('click', async () => {
        feedbackEl.classList.add('hidden');
        const res = await fetch('/api/dealer/hopper/unlock', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dealer_shop_id: getActiveShopId() || null })
        });
        const data = await res.json();
        if (res.ok) {
            await loadStatus();
            const suggested = currentData ? Math.min(currentData.free_space_kg, currentData.dealer_reserve_kg) : '';
            if (suggested !== '') fillKgInput.value = suggested.toFixed(2);
            fillKgInput.focus();
            showFeedback(data.message);
        }
    });

    cancelLockBtn.addEventListener('click', async () => {
        await fetch('/api/dealer/hopper/lock', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ dealer_shop_id: getActiveShopId() || null })
        });
        await loadStatus();
        showFeedback('Hopper locked.');
    });

    fillLockBtn.addEventListener('click', async () => {
        const added_kg = parseFloat(fillKgInput.value);
        if (isNaN(added_kg) || added_kg <= 0) {
            showFeedback('Please enter a valid grain quantity greater than 0 KG.', true);
            return;
        }
        try {
            const res = await fetch('/api/dealer/refill', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    added_kg,
                    supplier_note: 'Dealer Hopper Refill',
                    dealer_shop_id: getActiveShopId() || null
                })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Refill failed');
            fillKgInput.value = '';
            await loadStatus();
            showFeedback(`Filled +${added_kg.toFixed(2)} KG & locked hopper!`);
        } catch (err) {
            showFeedback(err.message, true);
        }
    });
});
