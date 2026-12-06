document.addEventListener('DOMContentLoaded', () => {
    const loginScreen = document.getElementById('dealer-login-screen');
    const dashboard = document.getElementById('dealer-dashboard');
    const emailInput = document.getElementById('dealer-email');
    const passInput = document.getElementById('dealer-password');
    const loginBtn = document.getElementById('dealer-login-btn');
    const loginError = document.getElementById('dealer-login-error');

    const refreshBtn = document.getElementById('d-refresh-btn');
    const logoutBtn = document.getElementById('d-logout-btn');
    const refillInput = document.getElementById('d-refill-kg');
    const refillNote = document.getElementById('d-refill-note');
    const fillMaxBtn = document.getElementById('d-fill-max-btn');
    const submitRefillBtn = document.getElementById('d-submit-refill-btn');
    const refillFeedback = document.getElementById('d-refill-feedback');
    const quickFillBannerBtn = document.getElementById('d-urgent-quickfill-btn');

    const submitActionBtn = document.getElementById('d-submit-action-btn');
    const actionFeedback = document.getElementById('d-action-feedback');
    const markReadBtn = document.getElementById('d-mark-read-btn');

    let dealerData = null;
    let pollTimer = null;
    let lastNotifiedLowStock = false;

    function playLowStockBeep() {
        try {
            const ctx = new (window.AudioContext || window.webkitAudioContext)();
            const osc = ctx.createOscillator();
            const gain = ctx.createGain();
            osc.connect(gain);
            gain.connect(ctx.destination);
            osc.type = 'triangle';
            osc.frequency.setValueAtTime(660, ctx.currentTime);
            osc.frequency.setValueAtTime(880, ctx.currentTime + 0.15);
            gain.gain.setValueAtTime(0.2, ctx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.01, ctx.currentTime + 0.35);
            osc.start();
            osc.stop(ctx.currentTime + 0.35);
        } catch (e) {}
    }

    if (sessionStorage.getItem('rationsetu_dealer_token')) {
        loginScreen.classList.remove('active');
        dashboard.classList.remove('hidden');
        loadDealerOverview();
        startPolling();
    }

    loginBtn.addEventListener('click', async () => {
        loginError.classList.add('hidden');
        try {
            const res = await fetch('/api/dealer/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: emailInput.value.trim(), password: passInput.value })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Login failed');
            sessionStorage.setItem('rationsetu_dealer_token', data.token);
            loginScreen.classList.remove('active');
            dashboard.classList.remove('hidden');
            await loadDealerOverview();
            startPolling();
        } catch (err) {
            loginError.textContent = err.message;
            loginError.classList.remove('hidden');
        }
    });

    logoutBtn.addEventListener('click', () => {
        sessionStorage.removeItem('rationsetu_dealer_token');
        if (pollTimer) clearInterval(pollTimer);
        dashboard.classList.add('hidden');
        loginScreen.classList.add('active');
    });

    refreshBtn.addEventListener('click', loadDealerOverview);

    function startPolling() {
        if (pollTimer) clearInterval(pollTimer);
        pollTimer = setInterval(loadDealerOverview, 5000);
    }

    async function loadDealerOverview() {
        try {
            const res = await fetch(`/api/dealer/overview?t=${Date.now()}`, { cache: 'no-store' });
            if (!res.ok) return;
            const d = await res.json();
            dealerData = d;

            document.getElementById('d-shop-label').textContent = `Shop Custodian: ${d.dealer_name} (${d.dealer_shop_id})`;
            document.getElementById('d-govt-issued').textContent = `${d.govt_issued_total_kg.toFixed(2)} KG`;
            document.getElementById('d-reserve').textContent = `${d.dealer_reserve_kg.toFixed(2)} KG`;
            document.getElementById('d-hopper').textContent = `${d.hopper_stock_kg.toFixed(2)} / ${d.machine_capacity_kg.toFixed(2)} KG`;
            document.getElementById('d-hopper-note').textContent = `Free capacity space: ${d.free_space_kg.toFixed(2)} KG`;
            document.getElementById('d-dispensed').textContent = `${d.total_dispensed_kg.toFixed(2)} KG`;

            // Container Tank Gauge
            document.getElementById('d-cap-badge').textContent = `Capacity: ${d.machine_capacity_kg.toFixed(0)} KG`;
            const pct = d.machine_capacity_kg > 0 ? Math.min(100, Math.round((d.hopper_stock_kg / d.machine_capacity_kg) * 100)) : 0;
            document.getElementById('d-tank-pct').textContent = `${pct}%`;
            const tankFill = document.getElementById('d-tank-fill');
            tankFill.style.width = `${pct}%`;
            tankFill.className = `tank-fill ${d.is_low_stock ? 'low' : ''}`;
            document.getElementById('d-threshold-lbl').textContent = `${d.low_stock_threshold_kg.toFixed(2)} KG`;
            document.getElementById('d-free-space').textContent = `${d.free_space_kg.toFixed(2)} KG`;

            // Low-Stock Urgent Notification Banner + Alert Pill
            const alertPill = document.getElementById('d-alert-pill');
            alertPill.textContent = `🔔 ${d.unread_alerts_count} Alert${d.unread_alerts_count === 1 ? '' : 's'}`;
            alertPill.className = `alert-pill ${d.is_low_stock || d.unread_alerts_count > 0 ? 'urgent' : ''}`;

            const banner = document.getElementById('d-urgent-banner');
            if (d.is_low_stock) {
                document.getElementById('d-urgent-title').textContent = d.is_out_of_stock
                    ? 'URGENT: Machine Container is EMPTY (0.00 KG)!'
                    : `LOW STOCK ALERT: Only ${d.hopper_stock_kg.toFixed(2)} KG Left in Machine!`;
                document.getElementById('d-urgent-msg').textContent =
                    `Please pour grain from your ${d.dealer_reserve_kg.toFixed(2)} KG Shop Reserve immediately so citizens are not delayed.`;
                banner.classList.remove('hidden');
                if (!lastNotifiedLowStock) {
                    playLowStockBeep();
                    lastNotifiedLowStock = true;
                }
            } else {
                banner.classList.add('hidden');
                lastNotifiedLowStock = false;
            }

            // Hardware Health
            const m = d.machine || {};
            const onlineBadge = document.getElementById('d-machine-online-badge');
            onlineBadge.textContent = m.status || 'UNKNOWN';
            onlineBadge.style.background = m.status === 'ONLINE' ? '#dcfce7' : '#fee2e2';
            onlineBadge.style.color = m.status === 'ONLINE' ? '#15803d' : '#dc2626';
            document.getElementById('d-hw-esp32').textContent = m.components?.esp32 || '-';
            document.getElementById('d-hw-loadcell').textContent = m.components?.load_cell || '-';
            document.getElementById('d-hw-servo').textContent = m.components?.servo || '-';
            document.getElementById('d-hw-mode').textContent = m.mode || '-';

            // Notifications List
            const notifBox = document.getElementById('d-notifications-list');
            notifBox.innerHTML = '';
            if (d.notifications.length === 0) {
                notifBox.innerHTML = `<div style="color:var(--muted); font-size:13px; padding:12px;">No notifications yet.</div>`;
            } else {
                d.notifications.forEach(n => {
                    const div = document.createElement('div');
                    div.className = `notif-item ${n.alert_type} ${n.is_read ? '' : 'unread'}`;
                    div.innerHTML = `
                        <strong>${n.title}</strong>
                        <p>${n.message}</p>
                        <small>${new Date(n.created_at).toLocaleString()} • ${n.is_read ? 'Resolved/Read' : 'UNREAD'}</small>
                    `;
                    notifBox.appendChild(div);
                });
            }

            // Refills Table
            const refBody = document.getElementById('d-refills-tbody');
            refBody.innerHTML = '';
            if (d.refills.length === 0) {
                refBody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:var(--muted);">No refills logged yet.</td></tr>`;
            } else {
                d.refills.forEach(r => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${new Date(r.created_at).toLocaleString()}</td>
                        <td><strong>+${r.added_kg.toFixed(2)} KG</strong><div style="font-size:11px; color:var(--muted);">${r.supplier_note || ''}</div></td>
                        <td>${r.previous_stock.toFixed(1)} → <strong>${r.new_stock.toFixed(1)} KG</strong></td>
                        <td><span class="badge-v badge-${r.verification_status}">${r.verification_status}</span></td>
                    `;
                    refBody.appendChild(tr);
                });
            }

            // Actions Table
            const actBody = document.getElementById('d-actions-tbody');
            actBody.innerHTML = '';
            if (d.dealer_actions.length === 0) {
                actBody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:var(--muted);">No maintenance actions logged yet.</td></tr>`;
            } else {
                d.dealer_actions.forEach(a => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td>${new Date(a.created_at).toLocaleString()}</td>
                        <td><strong>${a.action_type}</strong></td>
                        <td>${a.description}</td>
                        <td><span class="badge-v badge-${a.verification_status}">${a.verification_status}</span></td>
                    `;
                    actBody.appendChild(tr);
                });
            }

            // Shop Output Transactions Table
            const txnBody = document.getElementById('d-txns-tbody');
            txnBody.innerHTML = '';
            if (d.recent_transactions.length === 0) {
                txnBody.innerHTML = `<tr><td colspan="4" style="text-align:center; color:var(--muted);">No dispenses recorded yet.</td></tr>`;
            } else {
                d.recent_transactions.forEach(t => {
                    const tr = document.createElement('tr');
                    tr.innerHTML = `
                        <td><strong>${t.transaction_id}</strong></td>
                        <td>${new Date(t.created_at).toLocaleString()}</td>
                        <td><strong>${t.actual_quantity.toFixed(2)} KG</strong></td>
                        <td><span class="badge-v badge-VERIFIED">${t.status}</span></td>
                    `;
                    txnBody.appendChild(tr);
                });
            }
        } catch (e) { console.error(e); }
    }

    function fillRecommendedMax() {
        if (!dealerData) return;
        const maxPossible = Math.min(dealerData.free_space_kg, dealerData.dealer_reserve_kg);
        refillInput.value = maxPossible.toFixed(2);
        refillInput.focus();
    }

    fillMaxBtn.addEventListener('click', fillRecommendedMax);
    if (quickFillBannerBtn) quickFillBannerBtn.addEventListener('click', fillRecommendedMax);

    submitRefillBtn.addEventListener('click', async () => {
        refillFeedback.classList.add('hidden');
        const added_kg = parseFloat(refillInput.value);
        if (isNaN(added_kg) || added_kg <= 0) {
            refillFeedback.textContent = 'Enter a valid refill weight greater than 0 KG.';
            refillFeedback.className = 'feedback-msg error';
            refillFeedback.classList.remove('hidden');
            return;
        }
        try {
            const res = await fetch('/api/dealer/refill', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ added_kg, supplier_note: refillNote.value.trim() || 'Dealer Refill' })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Refill failed');
            refillInput.value = '';
            refillFeedback.textContent = data.message;
            refillFeedback.className = 'feedback-msg success';
            refillFeedback.classList.remove('hidden');
            await loadDealerOverview();
        } catch (err) {
            refillFeedback.textContent = err.message;
            refillFeedback.className = 'feedback-msg error';
            refillFeedback.classList.remove('hidden');
        }
    });

    submitActionBtn.addEventListener('click', async () => {
        actionFeedback.classList.add('hidden');
        const desc = document.getElementById('d-act-desc').value.trim();
        if (!desc) {
            actionFeedback.textContent = 'Please enter action details.';
            actionFeedback.className = 'feedback-msg error';
            actionFeedback.classList.remove('hidden');
            return;
        }
        try {
            const res = await fetch('/api/dealer/actions', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    action_type: document.getElementById('d-act-type').value,
                    description: desc
                })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Failed');
            document.getElementById('d-act-desc').value = '';
            actionFeedback.textContent = data.message;
            actionFeedback.className = 'feedback-msg success';
            actionFeedback.classList.remove('hidden');
            await loadDealerOverview();
        } catch (err) {
            actionFeedback.textContent = err.message;
            actionFeedback.className = 'feedback-msg error';
            actionFeedback.classList.remove('hidden');
        }
    });

    markReadBtn.addEventListener('click', async () => {
        await fetch('/api/dealer/notifications/mark-read', { method: 'POST' });
        await loadDealerOverview();
    });
});
