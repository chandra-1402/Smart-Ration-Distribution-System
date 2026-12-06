document.addEventListener('DOMContentLoaded', () => {
    // Screens & Layout
    const loginScreen = document.getElementById('login-screen');
    const adminLayout = document.getElementById('admin-layout');
    
    // Login Elements
    const loginEmail = document.getElementById('login-email');
    const loginPass = document.getElementById('login-password');
    const loginBtn = document.getElementById('login-btn');
    const loginError = document.getElementById('login-error');

    // Navigation & Three-Line Menu Drawer
    const navItems = document.querySelectorAll('.nav-item[data-target]');
    const topbarPills = document.querySelectorAll('.topbar-pill[data-target]');
    const views = document.querySelectorAll('.view');
    const logoutBtn = document.getElementById('logout-btn');
    const topbarLogoutBtn = document.getElementById('topbar-logout-btn');
    const menuToggleBtn = document.getElementById('menu-toggle-btn');
    const drawerCloseBtn = document.getElementById('drawer-close-btn');
    const navDrawer = document.getElementById('nav-drawer');
    const drawerBackdrop = document.getElementById('drawer-backdrop');

    let adminToken = null;
    let editModeId = null;
    let allBeneficiariesCache = [];
    let allDealersCache = [];
    let modalMembersList = [];
    let currentMachineState = { is_locked: false, hardware_mode: true };

    function formatDateTime(isoStr) {
        if (!isoStr) return '-';
        try {
            const normalized = /(Z|[+-]\d{2}:\d{2})$/.test(isoStr) ? isoStr : `${isoStr}Z`;
            return new Date(normalized).toLocaleString('en-IN', {
                timeZone: 'Asia/Kolkata',
                day: '2-digit',
                month: 'short',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
                second: '2-digit',
                hour12: true
            });
        } catch (e) {
            return isoStr;
        }
    }

    function setDrawerOpen(open) {
        if (!navDrawer || !drawerBackdrop) return;
        navDrawer.classList.toggle('open', open);
        drawerBackdrop.classList.toggle('hidden', !open);
    }

    if (menuToggleBtn) menuToggleBtn.addEventListener('click', () => setDrawerOpen(!navDrawer.classList.contains('open')));
    if (drawerCloseBtn) drawerCloseBtn.addEventListener('click', () => setDrawerOpen(false));
    if (drawerBackdrop) drawerBackdrop.addEventListener('click', () => setDrawerOpen(false));
    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && navDrawer && navDrawer.classList.contains('open')) setDrawerOpen(false);
    });

    function switchAdminView(target) {
        navItems.forEach(nav => {
            nav.classList.toggle('active', nav.getAttribute('data-target') === target);
        });
        topbarPills.forEach(pill => {
            pill.classList.toggle('active', pill.getAttribute('data-target') === target);
        });
        views.forEach(v => v.classList.remove('active'));
        const el = document.getElementById(`view-${target}`);
        if (el) el.classList.add('active');
        setDrawerOpen(false);

        if(target === 'dashboard') loadDashboard();
        if(target === 'beneficiaries') loadBeneficiaries();
        if(target === 'dealers') loadStockView();
        if(target === 'notices') loadNoticesView();
        if(target === 'stock') loadStockView();
        if(target === 'transactions') loadTransactions();
        if(target === 'security') loadSecurityView();
        if(target === 'reports') loadReports();
        if(target === 'machine') loadMachineStatus();
        if(target === 'diagnostics') loadDiagnostics();
    }

    // Login Action
    loginBtn.addEventListener('click', async () => {
        const email = loginEmail.value.trim();
        const password = loginPass.value;
        if(!email || !password) return;

        try {
            const res = await fetch('/api/auth/login', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email, password })
            });
            const data = await res.json();
            if(!res.ok) throw new Error(data.detail || 'Login Failed');

            adminToken = data.token;
            loginScreen.classList.remove('active');
            adminLayout.classList.remove('hidden');
            adminLayout.classList.add('active');
            
            // Load initial dashboard data
            loadDashboard();
        } catch(e) {
            loginError.textContent = e.message;
            loginError.classList.remove('hidden');
        }
    });

    // Navigation Logic (Drawer + Top Bar Priority Pills)
    navItems.forEach(item => {
        item.addEventListener('click', (e) => {
            e.preventDefault();
            switchAdminView(item.getAttribute('data-target'));
        });
    });
    topbarPills.forEach(pill => {
        pill.addEventListener('click', () => switchAdminView(pill.getAttribute('data-target')));
    });

    const dashQuickBonusBtn = document.getElementById('dash-quick-bonus-btn');
    if (dashQuickBonusBtn) dashQuickBonusBtn.addEventListener('click', () => switchAdminView('notices'));

    const dashQuickDealersBtn = document.getElementById('dash-quick-dealers-btn');
    if (dashQuickDealersBtn) dashQuickDealersBtn.addEventListener('click', () => switchAdminView('dealers'));

    const dashViewTxnsBtn = document.getElementById('dash-view-txns-btn');
    if (dashViewTxnsBtn) dashViewTxnsBtn.addEventListener('click', () => switchAdminView('transactions'));

    const openDealersFromStockBtn = document.getElementById('open-dealers-from-stock-btn');
    if (openDealersFromStockBtn) openDealersFromStockBtn.addEventListener('click', () => switchAdminView('dealers'));

    const openBulkFromBenBtn = document.getElementById('open-bulk-from-ben-btn');
    if (openBulkFromBenBtn) openBulkFromBenBtn.addEventListener('click', () => switchAdminView('notices'));

    function performLogout(e) {
        if (e) e.preventDefault();
        setDrawerOpen(false);
        adminToken = null;
        adminLayout.classList.remove('active');
        adminLayout.classList.add('hidden');
        loginScreen.classList.add('active');
        loginEmail.value = '';
        loginPass.value = '';
    }
    if (logoutBtn) logoutBtn.addEventListener('click', performLogout);
    if (topbarLogoutBtn) topbarLogoutBtn.addEventListener('click', performLogout);

    // Data Loaders
    async function loadReports() {
        try {
            const res = await fetch('/api/reports');
            const data = await res.json();
            document.getElementById('rep-beneficiaries').textContent = data.total_beneficiaries;
            document.getElementById('rep-transactions').textContent = data.total_transactions;
            document.getElementById('rep-dispensed').textContent = data.total_quantity_dispensed.toFixed(2) + ' KG';
            document.getElementById('rep-success').textContent = data.successful_transactions;
            document.getElementById('rep-rejected').textContent = data.rejected_transactions;
            document.getElementById('rep-avg').textContent = data.average_quantity_dispensed.toFixed(2) + ' KG';
        } catch(e) { console.error('Reports Error', e); }
    }
    async function loadDashboard() {
        try {
            const [statsRes, stockRes, txRes] = await Promise.all([
                fetch(`/api/dashboard/stats?t=${Date.now()}`, { cache: 'no-store' }),
                fetch(`/api/admin/stock?t=${Date.now()}`, { cache: 'no-store' }),
                fetch(`/api/transactions?t=${Date.now()}`, { cache: 'no-store' })
            ]);
            const data = await statsRes.json();
            const stockData = await stockRes.json();
            const txData = await txRes.json();

            allDealersCache = stockData.dealers || [];

            document.getElementById('stat-beneficiaries').textContent = data.total_beneficiaries;
            document.getElementById('stat-transactions').textContent = data.today_transactions;
            document.getElementById('stat-dispensed').textContent = data.ration_dispensed.toFixed(2) + ' KG';

            const stockEl = document.getElementById('stat-stock');
            if (stockEl) {
                stockEl.textContent = (data.hopper_stock_kg ?? 0).toFixed(2) + ' KG';
                stockEl.style.color = data.is_low_stock ? 'var(--error)' : 'var(--primary-dark)';
            }

            const alertsEl = document.getElementById('stat-alerts');
            if (alertsEl) alertsEl.textContent = data.mismatch_alerts ?? 0;

            const statusEl = document.getElementById('stat-machine');
            if (statusEl) {
                statusEl.textContent = data.machine_status;
                statusEl.style.color = (data.machine_status === 'OFFLINE' || data.machine_status === 'LOCKED')
                    ? 'var(--error)'
                    : 'var(--success)';
            }

            const topPill = document.getElementById('topbar-machine-pill');
            if (topPill) {
                topPill.textContent = `Machine: ${data.machine_status}`;
                if (data.machine_status === 'ONLINE') {
                    topPill.style.background = '#dcfce7';
                    topPill.style.color = '#15803d';
                } else {
                    topPill.style.background = '#fee2e2';
                    topPill.style.color = '#dc2626';
                }
            }

            // Priority Dealer & Govt Supply Executive Metrics
            const activeDealersCount = allDealersCache.filter(d => (d.status || 'Active') === 'Active').length;
            const totalSupplied = allDealersCache.reduce((s, x) => s + (x.supplied_kg || 0), 0);
            const totalFilled = allDealersCache.reduce((s, x) => s + (x.filled_kg || 0), 0);
            const totalReserve = allDealersCache.reduce((s, x) => s + (x.reserve_kg || 0), 0);

            const dcEl = document.getElementById('dash-dealers-count');
            const drEl = document.getElementById('dash-dealer-reserve');
            const gsEl = document.getElementById('dash-govt-supplied');
            const dfEl = document.getElementById('dash-dealer-filled');
            if (dcEl) dcEl.textContent = `${activeDealersCount} / ${allDealersCache.length}`;
            if (drEl) drEl.textContent = `${totalReserve.toFixed(2)} KG`;
            if (gsEl) gsEl.textContent = `${totalSupplied.toFixed(2)} KG`;
            if (dfEl) dfEl.textContent = `${totalFilled.toFixed(2)} KG`;

            const recPill = document.getElementById('dash-reconcile-pill');
            if (recPill) {
                if (stockData.reconciled) {
                    recPill.textContent = '✅ 100% Reconciled';
                    recPill.style.background = '#dcfce7';
                    recPill.style.color = '#15803d';
                } else {
                    recPill.textContent = `⚠️ Variance: ${Number(stockData.variance_kg || 0).toFixed(2)} KG`;
                    recPill.style.background = '#fee2e2';
                    recPill.style.color = '#dc2626';
                }
            }

            // Render Top Priority Watchlist (lowest reserve first so Govt Officer catches shortages immediately)
            const watchTbody = document.getElementById('dash-dealers-watchlist');
            if (watchTbody) {
                watchTbody.innerHTML = '';
                const sorted = [...allDealersCache].sort((a, b) => (a.reserve_kg || 0) - (b.reserve_kg || 0)).slice(0, 6);
                if (sorted.length === 0) {
                    watchTbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">No dealers registered yet.</td></tr>`;
                } else {
                    sorted.forEach(dl => {
                        const tr = document.createElement('tr');
                        const lowColor = (dl.reserve_kg || 0) <= 10 ? '#dc2626' : '#15803d';
                        tr.innerHTML = `
                            <td><strong>${dl.shop_id}</strong><div style="font-size:11px; color:var(--text-muted);">${dl.machine_id || 'ESP32_01'}</div></td>
                            <td><strong>${dl.name}</strong></td>
                            <td>${dl.supplied_kg.toFixed(1)} KG</td>
                            <td style="font-weight:700; color:${lowColor};">${dl.reserve_kg.toFixed(1)} KG</td>
                            <td><button type="button" class="tbl-btn supply dash-watch-supply" data-id="${dl.id}">+ Supply</button></td>
                        `;
                        watchTbody.appendChild(tr);
                    });
                    watchTbody.querySelectorAll('.dash-watch-supply').forEach(btn => {
                        btn.addEventListener('click', () => {
                            const target = allDealersCache.find(x => String(x.id) === btn.getAttribute('data-id'));
                            openSupplyModal(target || null);
                        });
                    });
                }
            }

            currentMachineState.hardware_mode = !!data.hardware_mode;

            // Analytics Charts
            const sb = data.status_breakdown || { not_taken: 0, partial: 0, full: 0 };
            const benTotal = Math.max(1, data.total_beneficiaries || 1);
            document.getElementById('ana-cnt-full').textContent = sb.full;
            document.getElementById('ana-cnt-partial').textContent = sb.partial;
            document.getElementById('ana-cnt-none').textContent = sb.not_taken;
            document.getElementById('ana-bar-full').style.width = `${(sb.full / benTotal) * 100}%`;
            document.getElementById('ana-bar-partial').style.width = `${(sb.partial / benTotal) * 100}%`;
            document.getElementById('ana-bar-none').style.width = `${(sb.not_taken / benTotal) * 100}%`;

            const qa = data.quota_analytics || { total_pool: 0, collected: 0, remaining: 0, bonus: 0, carryover: 0 };
            const poolMax = Math.max(0.01, qa.total_pool || 0.01);
            document.getElementById('ana-total-pool').textContent = `Total Pool: ${qa.total_pool.toFixed(2)} KG`;
            document.getElementById('ana-bonus-pill').textContent = `Bonus Granted: ${qa.bonus.toFixed(2)} KG`;
            document.getElementById('ana-val-collected').textContent = `${qa.collected.toFixed(2)} KG`;
            document.getElementById('ana-val-remaining').textContent = `${qa.remaining.toFixed(2)} KG`;
            document.getElementById('ana-val-carry').textContent = `${qa.carryover.toFixed(2)} KG`;
            document.getElementById('ana-fill-collected').style.width = `${Math.min(100, (qa.collected / poolMax) * 100)}%`;
            document.getElementById('ana-fill-remaining').style.width = `${Math.min(100, (qa.remaining / poolMax) * 100)}%`;
            document.getElementById('ana-fill-carry').style.width = `${Math.min(100, (qa.carryover / poolMax) * 100)}%`;

            const catContainer = document.getElementById('ana-category-pills');
            if (catContainer && data.category_counts) {
                catContainer.innerHTML = Object.entries(data.category_counts).map(([cat, count]) =>
                    `<span class="card-tier-badge tier-${cat}">${cat}: ${count}</span>`
                ).join('') || '<span style="font-size:12px; color:var(--text-muted);">No beneficiaries</span>';
            }

            renderTransactionsTable(txData.slice(0, 5), 'dashboard-recent-txns');
        } catch(e) { console.error('Dashboard Error', e); }
    }

    function renderBeneficiariesTable() {
        const searchVal = (document.getElementById('ben-search-input')?.value || '').trim().toLowerCase();
        const catFilter = document.getElementById('ben-filter-cat')?.value || 'ALL';
        const statusFilter = document.getElementById('ben-filter-status')?.value || 'ALL';
        const quotaFilter = document.getElementById('ben-filter-quota')?.value || 'ALL';

        const filtered = allBeneficiariesCache.filter(b => {
            const cat = b.card_category || 'PHH';
            if (catFilter !== 'ALL' && cat !== catFilter) return false;
            if (statusFilter !== 'ALL' && b.status !== statusFilter) return false;
            if (quotaFilter === 'NOT_TAKEN' && (b.collected_quantity || 0) > 0) return false;
            if (quotaFilter === 'PARTIAL' && !((b.collected_quantity || 0) > 0 && b.remaining_quantity > 0)) return false;
            if (quotaFilter === 'FULL' && b.remaining_quantity > 0) return false;
            if (quotaFilter === 'NO_FACE' && b.photo_url) return false;

            if (searchVal) {
                const memberText = (b.members || []).map(m => m.name).join(' ').toLowerCase();
                const hay = `${b.beneficiary_id} ${b.name} ${b.phone_number || ''} ${b.address || ''} ${memberText}`.toLowerCase();
                if (!hay.includes(searchVal)) return false;
            }
            return true;
        });

        const tbody = document.getElementById('beneficiaries-list');
        tbody.innerHTML = '';

        if (filtered.length === 0) {
            tbody.innerHTML = `<tr><td colspan="10" style="text-align:center; padding: 28px; color: var(--text-muted);">No matching beneficiaries found.</td></tr>`;
            return;
        }

        filtered.forEach(b => {
            const tr = document.createElement('tr');
            const photoSrc = b.photo_url ? (b.photo_url.startsWith('data:') ? b.photo_url : `${b.photo_url}?t=${Date.now()}`) : '';
            const photoHtml = photoSrc
                ? `<img src="${photoSrc}" style="width: 36px; height: 36px; border-radius: 50%; object-fit: cover; border: 2px solid var(--success);" title="Enrolled Face">`
                : `<span style="font-size: 11px; padding: 2px 6px; border-radius: 4px; background: #fee2e2; color: #dc2626; font-weight: 600;">No Face</span>`;

            const cat = b.card_category || 'PHH';
            const carryOver = Number(b.carryover_quantity || 0);
            const bonus = Number(b.bonus_quantity || 0);
            const membersCount = (b.members && b.members.length > 0) ? b.members.length : b.family_members;
            const memberNames = (b.members || []).map(m => m.name).slice(0, 2).join(', ');
            const memberSub = memberNames ? `<div style="font-size:11px; color:var(--text-muted);">${memberNames}${b.members.length > 2 ? '…' : ''}</div>` : '';

            const bonusCreditHtml = `
                <div style="font-size:12px; color:#2563eb; font-weight:600;">Credit: +${carryOver.toFixed(2)} KG</div>
                ${bonus > 0 ? `<div style="font-size:11.5px; color:#ea580c; font-weight:700;">Bonus: +${bonus.toFixed(2)} KG</div>` : ''}
            `;

            const limitNote = (b.preferred_monthly_limit !== null && b.preferred_monthly_limit !== undefined)
                ? `<div style="font-size:11px; color:#ea580c; font-weight:600;">Cap: ${Number(b.preferred_monthly_limit).toFixed(2)} KG</div>`
                : '';

            const contactSub = (b.phone_number || b.address)
                ? `<div style="font-size:11.5px; color:var(--text-muted);">${[b.phone_number, b.address].filter(Boolean).join(' • ')}</div>`
                : '';

            tr.innerHTML = `
                <td>${photoHtml}</td>
                <td><strong>${b.beneficiary_id}</strong><div><span class="card-tier-badge tier-${cat}">${cat}</span></div></td>
                <td><strong>${b.name}</strong>${contactSub}</td>
                <td><strong>${membersCount}</strong>${memberSub}</td>
                <td>${b.monthly_entitlement.toFixed(2)} KG</td>
                <td>${bonusCreditHtml}</td>
                <td>${b.collected_quantity.toFixed(2)} KG</td>
                <td><strong>${b.remaining_quantity.toFixed(2)} KG</strong>${limitNote}</td>
                <td><span style="font-weight:700; color: ${b.status === 'Active' ? 'var(--success)' : 'var(--error)'}">${b.status}</span></td>
                <td>
                    <div class="row-actions">
                        <button type="button" class="tbl-btn edit" data-id="${b.id}">Edit</button>
                        <button type="button" class="tbl-btn warn toggle-status-btn" data-id="${b.id}">${b.status === 'Active' ? 'Suspend' : 'Activate'}</button>
                        <button type="button" class="tbl-btn del delete-ben-btn" data-id="${b.id}" data-name="${b.name}">Delete</button>
                        <a href="/portal?id=${encodeURIComponent(b.beneficiary_id)}" target="_blank" class="tbl-btn portal">Portal ↗</a>
                    </div>
                </td>
            `;
            tbody.appendChild(tr);
        });

        tbody.querySelectorAll('.tbl-btn.edit').forEach(el => {
            el.addEventListener('click', () => {
                const id = parseInt(el.getAttribute('data-id'));
                const bData = allBeneficiariesCache.find(x => x.id === id);
                if (bData) openBeneficiaryModal(bData);
            });
        });

        tbody.querySelectorAll('.toggle-status-btn').forEach(el => {
            el.addEventListener('click', async () => {
                const id = parseInt(el.getAttribute('data-id'));
                const res = await fetch(`/api/admin/beneficiaries/${id}/status`, { method: 'PATCH' });
                if (res.ok) { loadBeneficiaries(); loadDashboard(); }
            });
        });

        tbody.querySelectorAll('.delete-ben-btn').forEach(el => {
            el.addEventListener('click', async () => {
                const id = parseInt(el.getAttribute('data-id'));
                const name = el.getAttribute('data-name');
                if (!confirm(`Delete beneficiary "${name}" and all their records permanently?`)) return;
                const res = await fetch(`/api/beneficiaries/${id}`, { method: 'DELETE' });
                if (res.ok) { loadBeneficiaries(); loadDashboard(); }
            });
        });
    }

    ['ben-search-input', 'ben-filter-cat', 'ben-filter-status', 'ben-filter-quota'].forEach(elId => {
        const el = document.getElementById(elId);
        if (el) {
            el.addEventListener('input', renderBeneficiariesTable);
            el.addEventListener('change', renderBeneficiariesTable);
        }
    });

    async function loadStorageStatus() {
        const banner = document.getElementById('ben-storage-banner');
        if (!banner) return;
        try {
            const res = await fetch(`/api/system/storage-status?t=${Date.now()}`, { cache: 'no-store' });
            if (!res.ok) return;
            const st = await res.json();
            banner.style.display = 'flex';
            if (st.persistent) {
                banner.style.background = '#ecfdf5';
                banner.style.border = '1px solid #86efac';
                banner.style.color = '#14532d';
                banner.innerHTML = `<div><strong>✅ Permanent Database Active:</strong> ${st.label} — Beneficiaries &amp; face photos persist across sleeps and redeploys.</div>`;
            } else {
                banner.style.background = '#fefce8';
                banner.style.border = '1px solid #facc15';
                banner.style.color = '#713f12';
                banner.innerHTML = `<div><strong>⚠️ Temporary Cloud Storage Mode (${st.label}):</strong> Free hosting resets local files after ~15m sleep or deploy. Add <code>DATABASE_URL</code> (free Neon/Supabase/Render PostgreSQL) in Render Environment Settings to keep new beneficiaries forever, or use <strong>⬇ Backup</strong>.</div>`;
            }
        } catch(e) {}
    }

    const exportBackupBtn = document.getElementById('export-backup-btn');
    if (exportBackupBtn) {
        exportBackupBtn.addEventListener('click', async () => {
            try {
                const res = await fetch(`/api/admin/backup?t=${Date.now()}`, { cache: 'no-store' });
                if (!res.ok) throw new Error('Backup failed');
                const data = await res.json();
                const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
                const url = URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `rationsetu-backup-${new Date().toISOString().slice(0, 10)}.json`;
                a.click();
                URL.revokeObjectURL(url);
            } catch (e) {
                alert('Error exporting backup: ' + e.message);
            }
        });
    }

    const restoreBackupBtn = document.getElementById('restore-backup-btn');
    const restoreBackupFile = document.getElementById('restore-backup-file');
    if (restoreBackupBtn && restoreBackupFile) {
        restoreBackupBtn.addEventListener('click', () => restoreBackupFile.click());
        restoreBackupFile.addEventListener('change', async (e) => {
            const file = e.target.files[0];
            if (!file) return;
            try {
                const text = await file.text();
                const payload = JSON.parse(text);
                const res = await fetch('/api/admin/restore', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const out = await res.json();
                if (!res.ok) throw new Error(out.detail || 'Restore failed');
                alert(out.message);
                loadBeneficiaries();
                loadDashboard();
            } catch (err) {
                alert('Restore failed: ' + err.message);
            } finally {
                restoreBackupFile.value = '';
            }
        });
    }

    async function loadBeneficiaries() {
        loadStorageStatus();
        try {
            const res = await fetch(`/api/beneficiaries?t=${Date.now()}`, { cache: 'no-store' });
            allBeneficiariesCache = await res.json();
            renderBeneficiariesTable();
        } catch(e) { console.error(e); }
    }

    const rolloverBtn = document.getElementById('rollover-month-btn');
    if (rolloverBtn) {
        rolloverBtn.addEventListener('click', async () => {
            if (!confirm("Close the current month and credit all beneficiaries' unused remaining quota into next month's account balance?")) return;
            try {
                const res = await fetch('/api/admin/rollover-month', { method: 'POST' });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || 'Rollover failed');
                alert(data.message);
                loadBeneficiaries();
                loadDashboard();
            } catch (e) {
                alert('Error: ' + e.message);
            }
        });
    }

    async function loadTransactions() {
        try {
            const res = await fetch('/api/transactions');
            const data = await res.json();
            renderTransactionsTable(data, 'transactions-list');
        } catch(e) { console.error(e); }
    }

    const clearTransactionsBtn = document.getElementById('clear-transactions-btn');
    if(clearTransactionsBtn) {
        clearTransactionsBtn.addEventListener('click', async () => {
            if(!confirm("Are you sure you want to delete all transactions? This cannot be undone.")) return;
            try {
                const res = await fetch('/api/transactions', { method: 'DELETE' });
                if(res.ok) {
                    loadTransactions();
                    loadDashboard(); // Update stats
                }
            } catch(e) { console.error('Error clearing transactions', e); }
        });
    }

    const exportCsvBtn = document.getElementById('export-csv-btn');
    if(exportCsvBtn) {
        exportCsvBtn.addEventListener('click', async () => {
            try {
                const res = await fetch('/api/transactions');
                const data = await res.json();
                
                if (data.length === 0) {
                    alert("No transactions to export.");
                    return;
                }
                
                const headers = ["Transaction ID", "Beneficiary ID", "Target Quantity (kg)", "Actual Quantity (kg)", "Status", "Date"];
                const csvRows = [];
                csvRows.push(headers.join(','));
                
                for (const row of data) {
                    const dateStr = formatDateTime(row.created_at).replace(/,/g, '');
                    const values = [
                        row.transaction_id,
                        row.beneficiary_id,
                        row.target_quantity,
                        row.actual_quantity,
                        row.status,
                        dateStr
                    ];
                    csvRows.push(values.join(','));
                }
                
                const blob = new Blob([csvRows.join('\n')], { type: 'text/csv' });
                const url = window.URL.createObjectURL(blob);
                const a = document.createElement('a');
                a.href = url;
                a.download = `pmgkay_transactions_${new Date().toISOString().split('T')[0]}.csv`;
                document.body.appendChild(a);
                a.click();
                document.body.removeChild(a);
            } catch(e) { console.error('Error exporting CSV', e); }
        });
    }

    function renderTransactionsTable(data, elementId) {
        const tbody = document.getElementById(elementId);
        tbody.innerHTML = '';
        
        if (data.length === 0) {
            const tr = document.createElement('tr');
            tr.innerHTML = `<td colspan="6" style="text-align: center; color: var(--text-muted);">No transactions found</td>`;
            tbody.appendChild(tr);
            return;
        }

        data.forEach(t => {
            const dateStr = formatDateTime(t.created_at);
            const tr = document.createElement('tr');
            tr.innerHTML = `
                <td>${t.transaction_id}</td>
                <td>${t.beneficiary_id}</td>
                <td>${t.target_quantity.toFixed(2)} KG</td>
                <td>${t.actual_quantity.toFixed(2)} KG</td>
                <td>${dateStr}</td>
                <td style="color: var(--success)">${t.status}</td>
            `;
            tbody.appendChild(tr);
        });
    }

    async function loadNoticesView() {
        try {
            const res = await fetch(`/api/admin/announcements?t=${Date.now()}`, { cache: 'no-store' });
            const rows = await res.json();
            const tbody = document.getElementById('admin-notices-list');
            if (!tbody) return;
            tbody.innerHTML = '';
            if (rows.length === 0) {
                tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">No announcements published yet.</td></tr>`;
                return;
            }
            rows.forEach(r => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><span class="card-tier-badge tier-${r.badge_type === 'BONUS' ? 'AAY' : (r.badge_type === 'ALERT' ? 'BPL' : 'PHH')}">${r.badge_type}</span></td>
                    <td><strong>${r.title}</strong><div style="font-size:12.5px; color:var(--text-muted); margin-top:2px;">${r.message}</div></td>
                    <td>${r.target_category}</td>
                    <td><span style="font-weight:700; color:${r.is_active ? 'var(--success)' : 'var(--text-muted)'}">${r.is_active ? 'Active' : 'Hidden'}</span></td>
                    <td>
                        <div class="row-actions">
                            <button type="button" class="tbl-btn toggle-ann-btn" data-id="${r.id}">${r.is_active ? 'Hide' : 'Show'}</button>
                            <button type="button" class="tbl-btn del del-ann-btn" data-id="${r.id}">Delete</button>
                        </div>
                    </td>
                `;
                tbody.appendChild(tr);
            });
            tbody.querySelectorAll('.toggle-ann-btn').forEach(b => b.addEventListener('click', async () => {
                await fetch(`/api/admin/announcements/${b.dataset.id}/toggle`, { method: 'PATCH' });
                loadNoticesView();
            }));
            tbody.querySelectorAll('.del-ann-btn').forEach(b => b.addEventListener('click', async () => {
                await fetch(`/api/admin/announcements/${b.dataset.id}`, { method: 'DELETE' });
                loadNoticesView();
            }));
        } catch(e) { console.error(e); }
    }

    const applyBulkBtn = document.getElementById('apply-bulk-btn');
    if (applyBulkBtn) {
        applyBulkBtn.addEventListener('click', async () => {
            const payload = {
                action: document.getElementById('bulk-action').value,
                target_category: document.getElementById('bulk-category').value,
                amount_kg: parseFloat(document.getElementById('bulk-amount').value) || 0,
                reason: document.getElementById('bulk-reason').value.trim() || 'Government Quota Update',
                create_announcement: document.getElementById('bulk-announce-check').checked
            };
            try {
                const res = await fetch('/api/admin/bulk-quota', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || 'Failed');
                alert(data.message);
                loadNoticesView();
                loadDashboard();
            } catch (e) { alert('Error: ' + e.message); }
        });
    }

    const publishAnnBtn = document.getElementById('publish-ann-btn');
    if (publishAnnBtn) {
        publishAnnBtn.addEventListener('click', async () => {
            const title = document.getElementById('ann-title').value.trim();
            const message = document.getElementById('ann-message').value.trim();
            if (!title || !message) { alert('Title and message are required.'); return; }
            const res = await fetch('/api/admin/announcements', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    title,
                    message,
                    badge_type: document.getElementById('ann-type').value,
                    target_category: document.getElementById('ann-cat').value
                })
            });
            if (res.ok) {
                document.getElementById('ann-title').value = '';
                document.getElementById('ann-message').value = '';
                loadNoticesView();
            }
        });
    }

    let editingDealerId = null;

    function bindPillGroup(groupId, inputId) {
        const group = document.getElementById(groupId);
        const input = document.getElementById(inputId);
        if (!group || !input) return () => {};
        const setVal = (val) => {
            input.value = val;
            group.querySelectorAll('.pill-choice-btn').forEach(btn => {
                btn.classList.toggle('selected', btn.getAttribute('data-val') === val);
            });
        };
        group.querySelectorAll('.pill-choice-btn').forEach(btn => {
            btn.addEventListener('click', () => setVal(btn.getAttribute('data-val')));
        });
        return setVal;
    }

    bindPillGroup('bulk-action-pills', 'bulk-action');
    bindPillGroup('bulk-cat-pills', 'bulk-category');
    bindPillGroup('ann-type-pills', 'ann-type');
    bindPillGroup('ann-cat-pills', 'ann-cat');
    const setBenCard = bindPillGroup('ben-card-pills', 'mod-ben-card');

    ['dealer-status-pills', 'dealer-stock-pills'].forEach(gid => {
        const inputId = gid === 'dealer-status-pills' ? 'dealer-filter-status' : 'dealer-filter-stock';
        bindPillGroup(gid, inputId);
        const grp = document.getElementById(gid);
        if (grp) grp.querySelectorAll('.pill-choice-btn').forEach(b => b.addEventListener('click', () => renderDealersTable()));
    });

    function bindStatusToggle(groupId, inputId) {
        const group = document.getElementById(groupId);
        const input = document.getElementById(inputId);
        if (!group || !input) return () => {};
        const setVal = (val) => {
            input.value = val;
            group.querySelectorAll('.status-toggle-btn').forEach(btn => {
                const bVal = btn.getAttribute('data-val');
                btn.classList.remove('is-active', 'is-suspended');
                if (bVal === val) {
                    btn.classList.add(val === 'Active' ? 'is-active' : 'is-suspended');
                }
            });
        };
        group.querySelectorAll('.status-toggle-btn').forEach(btn => {
            btn.addEventListener('click', () => setVal(btn.getAttribute('data-val')));
        });
        return setVal;
    }

    const setDealerStatus = bindStatusToggle('dealer-status-toggle', 'dmod-status');
    const setBenStatus = bindStatusToggle('ben-status-toggle', 'mod-ben-status');

    function openDealerModal(dealer = null) {
        const overlay = document.getElementById('dealer-modal-overlay');
        if (!overlay) return;
        editingDealerId = dealer ? dealer.id : null;
        document.getElementById('dmod-title').textContent = dealer ? `Edit Dealer (${dealer.shop_id})` : 'Register New Dealer';
        document.getElementById('dmod-shop-id').value = dealer ? dealer.shop_id : '';
        document.getElementById('dmod-name').value = dealer ? dealer.name : '';
        document.getElementById('dmod-email').value = dealer ? dealer.email : '';
        document.getElementById('dmod-password').value = '';
        document.getElementById('dmod-password').placeholder = dealer ? 'Leave blank to keep current' : 'Enter password';
        document.getElementById('dmod-pass-req').style.display = dealer ? 'none' : 'inline';
        document.getElementById('dmod-phone').value = dealer ? (dealer.phone || '') : '';
        document.getElementById('dmod-machine-id').value = dealer ? (dealer.machine_id || 'ESP32_01') : 'ESP32_01';
        document.getElementById('dmod-address').value = dealer ? (dealer.address || '') : '';
        setDealerStatus(dealer ? (dealer.status || 'Active') : 'Active');
        const supplyGroup = document.getElementById('dmod-supply-group');
        if (supplyGroup) supplyGroup.style.display = dealer ? 'none' : 'block';
        document.getElementById('dmod-initial-supply').value = '0';
        overlay.classList.remove('hidden');
    }

    function closeDealerModal() {
        const overlay = document.getElementById('dealer-modal-overlay');
        if (overlay) overlay.classList.add('hidden');
        editingDealerId = null;
    }

    const openAddDealerBtn = document.getElementById('open-add-dealer-btn');
    if (openAddDealerBtn) openAddDealerBtn.addEventListener('click', () => openDealerModal(null));
    const dashAddDealerBtn = document.getElementById('dash-add-dealer-btn');
    if (dashAddDealerBtn) dashAddDealerBtn.addEventListener('click', () => openDealerModal(null));

    const topbarSupplyBtn = document.getElementById('topbar-supply-btn');
    if (topbarSupplyBtn) topbarSupplyBtn.addEventListener('click', () => openSupplyModal(null));
    const dashSupplyBtn = document.getElementById('dash-supply-btn');
    if (dashSupplyBtn) dashSupplyBtn.addEventListener('click', () => openSupplyModal(null));
    const dealersSupplyBtn = document.getElementById('dealers-supply-btn');
    if (dealersSupplyBtn) dealersSupplyBtn.addEventListener('click', () => openSupplyModal(null));
    const dmodClose = document.getElementById('dmod-close');
    if (dmodClose) dmodClose.addEventListener('click', closeDealerModal);
    const dmodCancel = document.getElementById('dmod-cancel');
    if (dmodCancel) dmodCancel.addEventListener('click', closeDealerModal);
    const dmodSave = document.getElementById('dmod-save');
    if (dmodSave) {
        dmodSave.addEventListener('click', async () => {
            const payload = {
                shop_id: document.getElementById('dmod-shop-id').value.trim(),
                name: document.getElementById('dmod-name').value.trim(),
                email: document.getElementById('dmod-email').value.trim(),
                phone: document.getElementById('dmod-phone').value.trim(),
                machine_id: document.getElementById('dmod-machine-id').value.trim() || 'ESP32_01',
                address: document.getElementById('dmod-address').value.trim(),
                status: document.getElementById('dmod-status').value
            };
            const pwd = document.getElementById('dmod-password').value;
            if (!editingDealerId) {
                payload.password = pwd;
                payload.supplied_kg = parseFloat(document.getElementById('dmod-initial-supply').value) || 0;
            } else if (pwd.trim()) {
                payload.password = pwd;
            }
            const url = editingDealerId ? `/api/admin/dealers/${editingDealerId}` : '/api/admin/dealers';
            const method = editingDealerId ? 'PUT' : 'POST';
            const res = await fetch(url, {
                method,
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payload)
            });
            const data = await res.json();
            if (!res.ok) {
                alert('Error: ' + (data.detail || 'Could not save dealer'));
                return;
            }
            closeDealerModal();
            loadStockView();
            loadDashboard();
        });
    }

    function updateSupplySubtitle() {
        const sel = document.getElementById('smod-dealer-select');
        const sub = document.getElementById('smod-subtitle');
        if (!sel || !sub) return;
        const found = allDealersCache.find(d => d.shop_id === sel.value);
        sub.textContent = found
            ? `${found.shop_id} (${found.machine_id || 'ESP32_01'}) • Current Reserve: ${found.reserve_kg.toFixed(2)} KG`
            : 'Allocate FCI grain to dealer reserve.';
    }

    async function openSupplyModal(dealer = null) {
        const overlay = document.getElementById('supply-modal-overlay');
        if (!overlay) return;
        if (!allDealersCache || allDealersCache.length === 0) {
            try {
                const res = await fetch(`/api/admin/stock?t=${Date.now()}`, { cache: 'no-store' });
                const d = await res.json();
                allDealersCache = d.dealers || [];
            } catch (e) {}
        }
        const sel = document.getElementById('smod-dealer-select');
        if (sel) {
            sel.innerHTML = '';
            allDealersCache.forEach(dl => {
                const opt = document.createElement('option');
                opt.value = dl.shop_id;
                opt.textContent = `${dl.shop_id} — ${dl.name} (Reserve: ${dl.reserve_kg.toFixed(2)} KG)`;
                sel.appendChild(opt);
            });
            if (dealer && dealer.shop_id) {
                sel.value = dealer.shop_id;
            }
            sel.onchange = updateSupplySubtitle;
        }
        document.getElementById('smod-title').textContent = dealer ? `Supply Grain to ${dealer.name}` : 'Supply Government Grain';
        updateSupplySubtitle();
        document.getElementById('smod-kg-input').value = '100';
        overlay.classList.remove('hidden');
        document.getElementById('smod-kg-input').focus();
    }

    function closeSupplyModal() {
        const overlay = document.getElementById('supply-modal-overlay');
        if (overlay) overlay.classList.add('hidden');
    }

    const smodClose = document.getElementById('smod-close');
    if (smodClose) smodClose.addEventListener('click', closeSupplyModal);
    const smodCancel = document.getElementById('smod-cancel');
    if (smodCancel) smodCancel.addEventListener('click', closeSupplyModal);
    const smodSave = document.getElementById('smod-save');
    if (smodSave) {
        smodSave.addEventListener('click', async () => {
            const dealer_shop_id = document.getElementById('smod-dealer-select')?.value?.trim() || '';
            const issued_kg = parseFloat(document.getElementById('smod-kg-input').value);
            const challan_no = document.getElementById('smod-challan-input').value.trim();
            const notes = document.getElementById('smod-note-input').value.trim();
            if (!dealer_shop_id) { alert('Please select a target dealer.'); return; }
            if (isNaN(issued_kg) || issued_kg <= 0) { alert('Enter valid KG > 0'); return; }
            const res = await fetch('/api/admin/stock/issue-to-dealer', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ issued_kg, dealer_shop_id, challan_no, notes })
            });
            const data = await res.json();
            if (!res.ok) { alert('Error: ' + (data.detail || 'Failed')); return; }
            closeSupplyModal();
            loadStockView();
            loadDashboard();
        });
    }

    function renderDealersTable() {
        const dealersTbody = document.getElementById('dealers-ledger-list');
        if (!dealersTbody) return;

        const searchVal = (document.getElementById('dealer-search-input')?.value || '').trim().toLowerCase();
        const statusFilter = document.getElementById('dealer-filter-status')?.value || 'ALL';
        const stockFilter = document.getElementById('dealer-filter-stock')?.value || 'ALL';

        const filtered = allDealersCache.filter(dl => {
            if (statusFilter !== 'ALL' && (dl.status || 'Active') !== statusFilter) return false;
            const resKg = Number(dl.reserve_kg || 0);
            if (stockFilter === 'LOW' && resKg > 10) return false;
            if (stockFilter === 'EMPTY' && resKg > 0.001) return false;
            if (stockFilter === 'STOCKED' && resKg <= 10) return false;
            if (searchVal) {
                const hay = `${dl.shop_id} ${dl.name} ${dl.email} ${dl.phone || ''} ${dl.address || ''} ${dl.machine_id || ''}`.toLowerCase();
                if (!hay.includes(searchVal)) return false;
            }
            return true;
        });

        const countPill = document.getElementById('dealer-count-pill');
        if (countPill) {
            const totalSup = filtered.reduce((s, x) => s + (x.supplied_kg || 0), 0).toFixed(1);
            const totalRes = filtered.reduce((s, x) => s + (x.reserve_kg || 0), 0).toFixed(1);
            countPill.textContent = `Showing ${filtered.length} of ${allDealersCache.length} Dealers • Govt Supplied: ${totalSup} KG • Reserve Left: ${totalRes} KG`;
        }

        dealersTbody.innerHTML = '';
        if (filtered.length === 0) {
            dealersTbody.innerHTML = `<tr><td colspan="7" style="text-align:center; padding: 26px; color:var(--text-muted);">No matching dealers found.</td></tr>`;
            return;
        }

        filtered.forEach(dl => {
            const tr = document.createElement('tr');
            const isAct = (dl.status || 'Active') === 'Active';
            const stStyle = isAct ? '' : 'background:#fee2e2; color:#dc2626; border-color:#fca5a5;';
            tr.innerHTML = `
                <td>
                    <strong>${dl.shop_id}</strong>
                    <div style="font-size:11.5px; color:var(--text-muted);">${dl.machine_id || 'ESP32_01'}</div>
                </td>
                <td>
                    <strong>${dl.name}</strong>
                    <div style="font-size:11.5px; color:var(--text-muted);">${dl.phone || dl.email}${dl.address ? ' • ' + dl.address : ''}</div>
                </td>
                <td style="font-weight:700;">${dl.supplied_kg.toFixed(2)} KG</td>
                <td style="color:#a16207; font-weight:700;">${dl.filled_kg.toFixed(2)} KG</td>
                <td style="color:#15803d; font-weight:700;">${dl.reserve_kg.toFixed(2)} KG</td>
                <td><span class="card-tier-badge ${isAct ? 'tier-BPL' : 'tier-AAY'}" style="${stStyle}">${dl.status}</span></td>
                <td>
                    <div class="row-actions">
                        <button type="button" class="tbl-btn supply quick-supply-btn" data-id="${dl.id}">+ Supply</button>
                        <button type="button" class="tbl-btn edit edit-dealer-btn" data-id="${dl.id}">Edit</button>
                        <button type="button" class="tbl-btn del del-dealer-btn" data-id="${dl.id}" data-shop="${dl.shop_id}">Delete</button>
                    </div>
                </td>
            `;
            dealersTbody.appendChild(tr);
        });

        dealersTbody.querySelectorAll('.quick-supply-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const target = allDealersCache.find(x => String(x.id) === btn.getAttribute('data-id'));
                if (target) openSupplyModal(target);
            });
        });
        dealersTbody.querySelectorAll('.edit-dealer-btn').forEach(btn => {
            btn.addEventListener('click', () => {
                const target = allDealersCache.find(x => String(x.id) === btn.getAttribute('data-id'));
                if (target) openDealerModal(target);
            });
        });
        dealersTbody.querySelectorAll('.del-dealer-btn').forEach(btn => {
            btn.addEventListener('click', async () => {
                const shop = btn.getAttribute('data-shop');
                if (!confirm(`Delete Dealer ${shop}?`)) return;
                const dRes = await fetch(`/api/admin/dealers/${btn.getAttribute('data-id')}`, { method: 'DELETE' });
                const dData = await dRes.json();
                if (!dRes.ok) { alert('Error: ' + (dData.detail || 'Delete failed')); return; }
                loadStockView();
                loadDashboard();
            });
        });
    }

    ['dealer-search-input', 'dealer-filter-status', 'dealer-filter-stock'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.addEventListener(id === 'dealer-search-input' ? 'input' : 'change', renderDealersTable);
    });

    async function loadStockView() {
        try {
            const res = await fetch(`/api/admin/stock?t=${Date.now()}`, { cache: 'no-store' });
            const d = await res.json();

            const custEl = document.getElementById('stock-dealer-custodian');
            if (custEl) custEl.textContent = `Active Machine Custodian: ${d.dealer_name} (${d.dealer_shop_id})`;

            const hopperPill = document.getElementById('stock-hopper-pill');
            if (hopperPill) {
                if (d.hopper_unlocked) {
                    hopperPill.textContent = `🔓 Unlocked by ${d.dealer_shop_id}`;
                    hopperPill.style.background = '#dcfce7';
                    hopperPill.style.color = '#15803d';
                } else {
                    hopperPill.textContent = '🔒 Hopper Locked';
                    hopperPill.style.background = '#f1f5f9';
                    hopperPill.style.color = '#334155';
                }
            }

            document.getElementById('stock-current-kg').textContent = `${d.hopper_stock_kg.toFixed(2)} / ${d.machine_capacity_kg.toFixed(2)} KG`;
            document.getElementById('stock-govt-issued-kg').textContent = `${d.govt_issued_total_kg.toFixed(2)} KG`;
            document.getElementById('stock-reserve-kg').textContent = `${d.dealer_reserve_kg.toFixed(2)} KG`;
            document.getElementById('stock-in-machine-kg').textContent = `${d.hopper_stock_kg.toFixed(2)} KG`;
            document.getElementById('stock-dispensed-kg').textContent = `${d.total_dispensed_kg.toFixed(2)} KG`;
            document.getElementById('stock-variance-kg').textContent = `${d.variance_kg >= 0 ? '+' : ''}${d.variance_kg.toFixed(2)} KG`;

            const recBadge = document.getElementById('stock-reconcile-badge');
            if (recBadge) {
                if (d.reconciled) {
                    recBadge.textContent = `✅ 100% RECONCILED (${d.accounted_total_kg.toFixed(2)} / ${d.govt_issued_total_kg.toFixed(2)} KG)`;
                    recBadge.style.background = '#dcfce7';
                    recBadge.style.color = '#15803d';
                } else {
                    recBadge.textContent = `⚠️ DISCREPANCY (${d.variance_kg.toFixed(2)} KG Variance)`;
                    recBadge.style.background = '#fee2e2';
                    recBadge.style.color = '#dc2626';
                }
            }

            if (document.getElementById('cfg-cap-input')) document.getElementById('cfg-cap-input').value = d.machine_capacity_kg;
            if (document.getElementById('cfg-thresh-input')) document.getElementById('cfg-thresh-input').value = d.low_stock_threshold_kg;
            if (document.getElementById('cfg-dealer-name')) document.getElementById('cfg-dealer-name').value = d.dealer_name;
            if (document.getElementById('cfg-shop-id')) document.getElementById('cfg-shop-id').value = d.dealer_shop_id;

            const badge = document.getElementById('stock-health-badge');
            const gauge = document.getElementById('stock-gauge-fill');
            const pct = d.machine_capacity_kg > 0 ? Math.min(100, (d.hopper_stock_kg / d.machine_capacity_kg) * 100) : 0;
            gauge.style.width = `${pct}%`;
            if (d.is_low_stock) {
                badge.textContent = d.is_out_of_stock ? 'OUT OF STOCK (DEALER NOTIFIED)' : 'LOW STOCK (DEALER NOTIFIED)';
                badge.style.background = '#fee2e2';
                badge.style.color = '#dc2626';
                gauge.className = 'stacked-seg seg-red';
            } else {
                badge.textContent = 'Healthy Stock';
                badge.style.background = '#dcfce7';
                badge.style.color = '#15803d';
                gauge.className = 'stacked-seg seg-green';
            }

            allDealersCache = d.dealers || [];
            renderDealersTable();

            // Government Supply Dispatch History Table (Govt -> Dealer)
            const issuesTbody = document.getElementById('govt-issues-list');
            if (issuesTbody) {
                const issues = d.govt_issues || [];
                issuesTbody.innerHTML = '';
                if (issues.length === 0) {
                    issuesTbody.innerHTML = `<tr><td colspan="5" style="text-align:center; color:var(--text-muted);">No government supply dispatches recorded yet.</td></tr>`;
                } else {
                    issues.forEach(g => {
                        const tr = document.createElement('tr');
                        tr.innerHTML = `
                            <td>${formatDateTime(g.created_at)}</td>
                            <td><strong>${g.challan_no || '-'}</strong></td>
                            <td><strong>${g.dealer_name || 'Dealer'}</strong><div style="font-size:11px; color:var(--text-muted);">${g.dealer_shop_id}</div></td>
                            <td style="color:#15803d; font-weight:700;">+${g.issued_kg.toFixed(2)} KG</td>
                            <td>${g.notes || '-'}</td>
                        `;
                        issuesTbody.appendChild(tr);
                    });
                }
            }

            // Refills Verification Table
            const tbody = document.getElementById('stock-refills-list');
            tbody.innerHTML = '';
            if (d.refills.length === 0) {
                tbody.innerHTML = `<tr><td colspan="7" style="text-align:center; color:var(--text-muted);">No dealer refills logged yet.</td></tr>`;
            } else {
                d.refills.forEach(r => {
                    const tr = document.createElement('tr');
                    const vStatus = r.verification_status || 'PENDING';
                    const vStyle = vStatus === 'VERIFIED' ? 'tier-BPL' : (vStatus === 'REJECTED' ? 'tier-AAY' : 'tier-PHH');
                    const rejectExtra = vStatus === 'REJECTED' ? 'background:#fee2e2; color:#dc2626; border-color:#fca5a5;' : '';
                    const btnsHtml = vStatus === 'PENDING'
                        ? `<div class="row-actions">
                             <button type="button" class="tbl-btn edit verify-refill-btn" data-id="${r.id}" data-dec="VERIFIED">✓ Verify</button>
                             <button type="button" class="tbl-btn del verify-refill-btn" data-id="${r.id}" data-dec="REJECTED">✕ Reject</button>
                           </div>`
                        : `<span style="font-size:12px; color:var(--text-muted);">${r.admin_notes || vStatus}</span>`;
                    tr.innerHTML = `
                        <td>${formatDateTime(r.created_at)}</td>
                        <td><strong>${r.dealer_name}</strong><div style="font-size:11px; color:var(--text-muted);">${r.dealer_shop_id}</div></td>
                        <td style="color:var(--success); font-weight:700;">+${r.added_kg.toFixed(2)} KG</td>
                        <td>${r.previous_stock.toFixed(1)} → <strong>${r.new_stock.toFixed(1)} KG</strong></td>
                        <td>${r.supplier_note || '-'}</td>
                        <td><span class="card-tier-badge ${vStyle}" style="${rejectExtra}">${vStatus}</span></td>
                        <td>${btnsHtml}</td>
                    `;
                    tbody.appendChild(tr);
                });
                tbody.querySelectorAll('.verify-refill-btn').forEach(btn => {
                    btn.addEventListener('click', async () => {
                        const dec = btn.getAttribute('data-dec');
                        let note = dec === 'VERIFIED' ? 'Verified by Govt Admin' : prompt('Reason for rejecting refill (stock will be reversed):', 'Physical count mismatch');
                        if (note === null) return;
                        const rRes = await fetch(`/api/admin/dealer/refills/${btn.getAttribute('data-id')}/verify`, {
                            method: 'PATCH',
                            headers: { 'Content-Type': 'application/json' },
                            body: JSON.stringify({ decision: dec, admin_notes: note })
                        });
                        if (rRes.ok) { loadStockView(); loadDashboard(); }
                    });
                });
            }

            // Dealer Maintenance Actions Verification Table
            const actBody = document.getElementById('dealer-actions-list');
            if (actBody) {
                actBody.innerHTML = '';
                if (!d.dealer_actions || d.dealer_actions.length === 0) {
                    actBody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">No dealer maintenance actions logged yet.</td></tr>`;
                } else {
                    d.dealer_actions.forEach(a => {
                        const tr = document.createElement('tr');
                        const vStatus = a.verification_status || 'PENDING';
                        const vBtns = vStatus === 'PENDING'
                            ? `<div class="row-actions">
                                 <button type="button" class="tbl-btn edit verify-act-btn" data-id="${a.id}" data-dec="VERIFIED">✓ Verify</button>
                                 <button type="button" class="tbl-btn del verify-act-btn" data-id="${a.id}" data-dec="FLAGGED">⚑ Flag</button>
                               </div>`
                            : `<span style="font-size:12px; color:var(--text-muted);">${vStatus}</span>`;
                        tr.innerHTML = `
                            <td>${formatDateTime(a.created_at)}</td>
                            <td>${a.dealer_name} (${a.dealer_shop_id})</td>
                            <td><strong>${a.action_type}</strong></td>
                            <td>${a.description}</td>
                            <td><span class="card-tier-badge ${vStatus === 'VERIFIED' ? 'tier-BPL' : (vStatus === 'FLAGGED' ? 'tier-AAY' : 'tier-PHH')}">${vStatus}</span></td>
                            <td>${vBtns}</td>
                        `;
                        actBody.appendChild(tr);
                    });
                    actBody.querySelectorAll('.verify-act-btn').forEach(btn => {
                        btn.addEventListener('click', async () => {
                            const dec = btn.getAttribute('data-dec');
                            const aRes = await fetch(`/api/admin/dealer/actions/${btn.getAttribute('data-id')}/verify`, {
                                method: 'PATCH',
                                headers: { 'Content-Type': 'application/json' },
                                body: JSON.stringify({ decision: dec, admin_notes: `Reviewed by Admin` })
                            });
                            if (aRes.ok) loadStockView();
                        });
                    });
                }
            }
        } catch(e) { console.error(e); }
    }

    const saveStockCfgBtn = document.getElementById('save-stock-cfg-btn');
    if (saveStockCfgBtn) {
        saveStockCfgBtn.addEventListener('click', async () => {
            const machine_capacity_kg = parseFloat(document.getElementById('cfg-cap-input').value);
            const low_stock_threshold_kg = parseFloat(document.getElementById('cfg-thresh-input').value);
            const dealer_name = document.getElementById('cfg-dealer-name').value.trim();
            const dealer_shop_id = document.getElementById('cfg-shop-id').value.trim();
            const res = await fetch('/api/admin/stock/config', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ machine_capacity_kg, low_stock_threshold_kg, dealer_name, dealer_shop_id })
            });
            const data = await res.json();
            if (res.ok) {
                alert(data.message);
                loadStockView();
            }
        });
    }

    async function loadSecurityView() {
        try {
            const res = await fetch(`/api/admin/audit-logs?t=${Date.now()}`, { cache: 'no-store' });
            const d = await res.json();
            document.getElementById('audit-total').textContent = d.total_checks;
            document.getElementById('audit-matched').textContent = d.matched_count;
            document.getElementById('audit-mismatch').textContent = d.mismatch_count;

            const tbody = document.getElementById('audit-logs-list');
            tbody.innerHTML = '';
            if (d.logs.length === 0) {
                tbody.innerHTML = `<tr><td colspan="6" style="text-align:center; color:var(--text-muted);">No biometric verification scans logged yet.</td></tr>`;
                return;
            }
            d.logs.forEach(l => {
                const tr = document.createElement('tr');
                const imgSrc = l.snapshot_data || l.snapshot_url;
                const imgHtml = imgSrc
                    ? `<a href="${l.snapshot_url || imgSrc}" target="_blank"><img src="${imgSrc}" class="audit-thumb" title="Click to view full capture"></a>`
                    : `<span style="font-size:11px; color:var(--text-muted);">No Img</span>`;
                tr.innerHTML = `
                    <td>${imgHtml}</td>
                    <td>${formatDateTime(l.created_at)}</td>
                    <td><strong>${l.beneficiary_id}</strong><div style="font-size:11.5px; color:var(--text-muted);">${l.attempted_name || ''}</div></td>
                    <td><span class="card-tier-badge ${l.matched ? 'tier-BPL' : 'tier-AAY'}" style="${!l.matched ? 'background:#fee2e2; color:#dc2626; border-color:#fca5a5;' : ''}">${l.matched ? 'VERIFIED' : 'MISMATCH'}</span></td>
                    <td>${l.confidence.toFixed(1)}%</td>
                    <td>${l.reason || '-'}</td>
                `;
                tbody.appendChild(tr);
            });
        } catch(e) { console.error(e); }
    }

    const refreshAuditBtn = document.getElementById('refresh-audit-btn');
    if (refreshAuditBtn) refreshAuditBtn.addEventListener('click', loadSecurityView);

    const machModeToggleBtn = document.getElementById('mach-mode-toggle-btn');
    if (machModeToggleBtn) {
        machModeToggleBtn.addEventListener('click', async () => {
            const nextHardware = !currentMachineState.hardware_mode;
            const res = await fetch('/api/admin/machine/mode', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ hardware_mode: nextHardware })
            });
            const data = await res.json();
            if (res.ok) {
                alert(data.message);
                loadMachineStatus();
                loadDashboard();
            }
        });
    }

    const machAbortBtn = document.getElementById('mach-abort-btn');
    if (machAbortBtn) {
        machAbortBtn.addEventListener('click', async () => {
            if (!confirm('Send immediate STOP signal to abort any active dispense?')) return;
            const res = await fetch('/api/admin/machine/abort', { method: 'POST' });
            const data = await res.json();
            alert(data.message);
            loadMachineStatus();
        });
    }

    async function loadMachineStatus() {
        try {
            const res = await fetch(`/api/machine/status?t=${Date.now()}`, { cache: 'no-store' });
            const data = await res.json();
            
            currentMachineState.hardware_mode = (data.mode === 'HARDWARE');

            const modeBadge = document.getElementById('mach-mode-badge');
            if (modeBadge) {
                modeBadge.textContent = data.mode;
                modeBadge.style.backgroundColor = data.mode === 'HARDWARE' ? 'var(--success)' : 'var(--saffron)';
            }
            if (machModeToggleBtn) {
                machModeToggleBtn.textContent = data.mode === 'HARDWARE'
                    ? '⚙️ Switch to Simulation Mode'
                    : '🔌 Switch to ESP32 Hardware Mode';
            }

            const machStatusEl = document.getElementById('mach-status');
            if (machStatusEl) machStatusEl.textContent = data.status;
            
            document.getElementById('mach-esp32').textContent = data.components.esp32;
            document.getElementById('mach-arduino').textContent = data.components.arduino;
            document.getElementById('mach-loadcell').textContent = data.components.load_cell;
            document.getElementById('mach-servo').textContent = data.components.servo;
        } catch(e) { console.error(e); }
    }

    async function loadDiagnostics() {
        try {
            const res = await fetch('/api/hardware/diagnostics');
            const data = await res.json();
            
            // Helper to update a sensor card
            const updateCard = (key, dataObj) => {
                const statusEl = document.getElementById(`diag-${key}-status`);
                const valEl = document.getElementById(`diag-${key}-val`);
                if(statusEl && valEl && dataObj) {
                    if (dataObj.status === 'OK') {
                        statusEl.textContent = 'CONNECTED';
                    } else {
                        statusEl.textContent = dataObj.status;
                    }
                    valEl.textContent = dataObj.value;
                    if(dataObj.status === 'OK') {
                        statusEl.style.backgroundColor = 'var(--success)';
                        statusEl.style.color = '#fff';
                    } else if (dataObj.status === 'ERROR') {
                        statusEl.style.backgroundColor = 'var(--error)';
                        statusEl.style.color = '#fff';
                    } else {
                        statusEl.style.backgroundColor = 'var(--border-light)';
                        statusEl.style.color = 'var(--text-primary)';
                    }
                }
            };
            
            updateCard('loadcell', data.load_cell);
            updateCard('servo', data.servo);
            updateCard('red', data.led_red);
            updateCard('yellow', data.led_yellow);
            updateCard('green', data.led_green);
            updateCard('lcd', data.lcd);
            updateCard('buzzer', data.buzzer);
            
        } catch(e) { console.error(e); }
    }
    
    // Polling for real-time updates when Diagnostics or Machine view is active
    setInterval(() => {
        const activeNav = document.querySelector('.nav-item.active');
        if (activeNav && activeNav.dataset.target === 'diagnostics') {
            loadDiagnostics();
        } else if (activeNav && activeNav.dataset.target === 'machine') {
            loadMachineStatus();
        }
    }, 1000);

    // Modal Logic
    const modalOverlay = document.getElementById('modal-overlay');
    const addBtn = document.getElementById('add-beneficiary-btn');
    const modCancel = document.getElementById('mod-cancel');
    const modSave = document.getElementById('mod-save');

    // Face Biometric Enrollment State & Elements
    let currentEnrollPhotoBase64 = null;
    let adminWebcamStream = null;

    const photoPreview = document.getElementById('mod-ben-photo-preview');
    const photoPlaceholder = document.getElementById('mod-ben-photo-placeholder');
    const photoFileInput = document.getElementById('mod-ben-photo-file');
    const faceStatusBadge = document.getElementById('face-status-badge');
    const faceFilename = document.getElementById('face-enroll-filename');
    const removePhotoBtn = document.getElementById('mod-remove-photo-btn');
    const webcamDrawer = document.getElementById('admin-webcam-drawer');
    const webcamVideo = document.getElementById('admin-webcam-video');
    const webcamCanvas = document.getElementById('admin-webcam-canvas');
    const webcamErrorEl = document.getElementById('admin-webcam-error');

    // Expose functions globally for robust inline onclick / onchange handlers
    window.handleAdminPhotoSelect = function(e) {
        const file = e.target.files && e.target.files[0];
        if (!file) return;

        const reader = new FileReader();
        reader.onload = function(evt) {
            currentEnrollPhotoBase64 = evt.target.result;
            if (photoPreview) {
                photoPreview.src = currentEnrollPhotoBase64;
                photoPreview.classList.remove('hidden');
            }
            if (photoPlaceholder) photoPlaceholder.classList.add('hidden');
            if (faceStatusBadge) {
                faceStatusBadge.textContent = 'Enrolled';
                faceStatusBadge.className = 'face-badge-status enrolled';
            }
            if (faceFilename) faceFilename.textContent = file.name || 'Photo loaded';
            if (removePhotoBtn) removePhotoBtn.classList.remove('hidden');
            window.closeAdminWebcam();
        };
        reader.readAsDataURL(file);
    };

    window.startAdminWebcam = async function() {
        if (webcamErrorEl) webcamErrorEl.classList.add('hidden');
        if (webcamDrawer) webcamDrawer.classList.remove('hidden');

        try {
            if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
                throw new Error("Camera API is not supported in this browser or context. Please use 'Upload Photo'.");
            }

            if (adminWebcamStream) {
                adminWebcamStream.getTracks().forEach(t => t.stop());
            }

            const constraints = {
                video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' },
                audio: false
            };
            adminWebcamStream = await navigator.mediaDevices.getUserMedia(constraints);
            if (webcamVideo) {
                webcamVideo.srcObject = adminWebcamStream;
                webcamVideo.muted = true;
                await webcamVideo.play();
            }
        } catch (err) {
            console.error("Webcam access error:", err);
            if (webcamErrorEl) {
                webcamErrorEl.textContent = "Camera Error: " + (err.message || "Could not access webcam. Check browser permissions.");
                webcamErrorEl.classList.remove('hidden');
            } else {
                alert("Could not access camera: " + err.message);
            }
        }
    };

    window.captureAdminFaceSnapshot = function() {
        if (!webcamVideo || !webcamCanvas) return;
        const w = webcamVideo.videoWidth || 320;
        const h = webcamVideo.videoHeight || 240;
        webcamCanvas.width = w;
        webcamCanvas.height = h;

        const ctx = webcamCanvas.getContext('2d');
        // Mirror the image horizontally to match webcam display
        ctx.translate(w, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(webcamVideo, 0, 0, w, h);

        currentEnrollPhotoBase64 = webcamCanvas.toDataURL('image/jpeg', 0.92);
        if (photoPreview) {
            photoPreview.src = currentEnrollPhotoBase64;
            photoPreview.classList.remove('hidden');
        }
        if (photoPlaceholder) photoPlaceholder.classList.add('hidden');
        if (faceStatusBadge) {
            faceStatusBadge.textContent = 'Captured';
            faceStatusBadge.className = 'face-badge-status enrolled';
        }
        if (faceFilename) faceFilename.textContent = 'Webcam snapshot captured';
        if (removePhotoBtn) removePhotoBtn.classList.remove('hidden');

        window.closeAdminWebcam();
    };

    window.closeAdminWebcam = function() {
        if (adminWebcamStream) {
            adminWebcamStream.getTracks().forEach(t => t.stop());
            adminWebcamStream = null;
        }
        if (webcamVideo) webcamVideo.srcObject = null;
        if (webcamDrawer) webcamDrawer.classList.add('hidden');
        if (webcamErrorEl) webcamErrorEl.classList.add('hidden');
    };

    window.removeAdminPhoto = function() {
        currentEnrollPhotoBase64 = null;
        if (photoFileInput) photoFileInput.value = '';
        if (photoPreview) {
            photoPreview.src = '';
            photoPreview.classList.add('hidden');
        }
        if (photoPlaceholder) photoPlaceholder.classList.remove('hidden');
        if (faceStatusBadge) {
            faceStatusBadge.textContent = 'Not Enrolled';
            faceStatusBadge.className = 'face-badge-status not-enrolled';
        }
        if (faceFilename) faceFilename.textContent = 'No photo selected';
        if (removePhotoBtn) removePhotoBtn.classList.add('hidden');
        window.closeAdminWebcam();
    };

    if (addBtn) {
        addBtn.addEventListener('click', () => {
            openBeneficiaryModal();
        });
    }

    const modClose = document.getElementById('mod-close');
    function closeBeneficiaryModal() {
        window.closeAdminWebcam();
        if (modalOverlay) modalOverlay.classList.add('hidden');
    }

    if (modCancel) modCancel.addEventListener('click', closeBeneficiaryModal);
    if (modClose) modClose.addEventListener('click', closeBeneficiaryModal);

    if (modalOverlay) {
        modalOverlay.addEventListener('click', (e) => {
            if (e.target === modalOverlay) closeBeneficiaryModal();
        });
    }

    document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape' && modalOverlay && !modalOverlay.classList.contains('hidden')) {
            closeBeneficiaryModal();
        }
    });

    function renderModalMembers() {
        const container = document.getElementById('mod-members-list');
        if (!container) return;
        container.innerHTML = '';

        if (modalMembersList.length === 0) {
            container.innerHTML = `<div style="font-size:12px; color:#94a3b8; padding:8px 0;">No additional family members added yet. Click "+ Add Family Member" above.</div>`;
            return;
        }

        modalMembersList.forEach((m, idx) => {
            const row = document.createElement('div');
            row.className = 'member-row-card';
            const hasPhoto = !!(m.photo_url || m.photo_base64);
            const fileInputId = `mem-photo-file-${idx}`;

            row.innerHTML = `
                <input type="text" class="mem-name-inp" placeholder="Member Full Name" value="${m.name || ''}">
                <select class="mem-rel-inp">
                    <option value="Spouse" ${m.relation === 'Spouse' ? 'selected' : ''}>Spouse</option>
                    <option value="Son" ${m.relation === 'Son' ? 'selected' : ''}>Son</option>
                    <option value="Daughter" ${m.relation === 'Daughter' ? 'selected' : ''}>Daughter</option>
                    <option value="Parent" ${m.relation === 'Parent' ? 'selected' : ''}>Parent</option>
                    <option value="Member" ${!m.relation || m.relation === 'Member' ? 'selected' : ''}>Member</option>
                </select>
                <input type="number" class="mem-age-inp" placeholder="Age" min="0" max="120" value="${m.age ?? ''}">
                <label for="${fileInputId}" class="member-photo-label ${hasPhoto ? 'has-photo' : ''}">${hasPhoto ? '✓ Face Ready' : '+ Face Photo'}</label>
                <input type="file" id="${fileInputId}" accept="image/*" style="display:none;">
                <button type="button" class="member-rm-btn" title="Remove member">✕</button>
            `;

            row.querySelector('.mem-name-inp').addEventListener('input', (e) => { modalMembersList[idx].name = e.target.value; });
            row.querySelector('.mem-rel-inp').addEventListener('change', (e) => { modalMembersList[idx].relation = e.target.value; });
            row.querySelector('.mem-age-inp').addEventListener('input', (e) => {
                const v = parseInt(e.target.value);
                modalMembersList[idx].age = isNaN(v) ? null : v;
            });
            row.querySelector(`#${fileInputId}`).addEventListener('change', (e) => {
                const file = e.target.files && e.target.files[0];
                if (!file) return;
                const reader = new FileReader();
                reader.onload = (evt) => {
                    modalMembersList[idx].photo_base64 = evt.target.result;
                    renderModalMembers();
                };
                reader.readAsDataURL(file);
            });
            row.querySelector('.member-rm-btn').addEventListener('click', () => {
                modalMembersList.splice(idx, 1);
                document.getElementById('mod-ben-members').value = Math.max(1, modalMembersList.length + 1);
                renderModalMembers();
            });
            container.appendChild(row);
        });
    }

    const modAddMemberBtn = document.getElementById('mod-add-member-btn');
    if (modAddMemberBtn) {
        modAddMemberBtn.addEventListener('click', () => {
            modalMembersList.push({ name: '', relation: 'Spouse', age: null, photo_url: null, photo_base64: null });
            const memCountEl = document.getElementById('mod-ben-members');
            if (memCountEl) memCountEl.value = Math.max(parseInt(memCountEl.value) || 1, modalMembersList.length + 1);
            renderModalMembers();
        });
    }

    const modAutoQuotaBtn = document.getElementById('mod-auto-quota-btn');
    if (modAutoQuotaBtn) {
        modAutoQuotaBtn.addEventListener('click', () => {
            const count = Math.max(1, parseInt(document.getElementById('mod-ben-members').value) || 1);
            document.getElementById('mod-ben-monthly').value = (count * 5.0).toFixed(1);
        });
    }

    function openBeneficiaryModal(bData = null) {
        window.closeAdminWebcam();
        currentEnrollPhotoBase64 = null;
        if (photoFileInput) photoFileInput.value = '';

        document.getElementById('mod-ben-id').value = bData ? bData.beneficiary_id : '';
        document.getElementById('mod-ben-name').value = bData ? bData.name : '';
        setBenCard((bData && bData.card_category) ? bData.card_category : 'PHH');
        if (document.getElementById('mod-ben-phone')) document.getElementById('mod-ben-phone').value = (bData && bData.phone_number) ? bData.phone_number : '';
        if (document.getElementById('mod-ben-address')) document.getElementById('mod-ben-address').value = (bData && bData.address) ? bData.address : '';
        document.getElementById('mod-ben-members').value = bData ? bData.family_members : '1';
        document.getElementById('mod-ben-monthly').value = bData ? bData.monthly_entitlement : '5.0';
        if (document.getElementById('mod-ben-bonus')) document.getElementById('mod-ben-bonus').value = (bData && bData.bonus_quantity !== undefined) ? bData.bonus_quantity : '0.0';
        if (document.getElementById('mod-ben-bonus-reason')) document.getElementById('mod-ben-bonus-reason').value = (bData && bData.bonus_reason) ? bData.bonus_reason : '';
        const carryEl = document.getElementById('mod-ben-carryover');
        if (carryEl) carryEl.value = bData && bData.carryover_quantity !== undefined ? bData.carryover_quantity : '0.0';
        document.getElementById('mod-ben-collected').value = bData ? bData.collected_quantity : '0.0';
        setBenStatus(bData ? bData.status : 'Active');

        modalMembersList = (bData && Array.isArray(bData.members))
            ? bData.members.map(m => ({ ...m, photo_base64: null }))
            : [];
        renderModalMembers();
        
        if (bData && bData.photo_url) {
            if (photoPreview) {
                photoPreview.src = bData.photo_url.startsWith('data:') ? bData.photo_url : `${bData.photo_url}?t=${Date.now()}`;
                photoPreview.classList.remove('hidden');
            }
            if (photoPlaceholder) photoPlaceholder.classList.add('hidden');
            if (faceStatusBadge) {
                faceStatusBadge.textContent = 'Enrolled';
                faceStatusBadge.className = 'face-badge-status enrolled';
            }
            if (faceFilename) faceFilename.textContent = 'Registered face biometric';
            if (removePhotoBtn) removePhotoBtn.classList.remove('hidden');
        } else {
            if (photoPreview) {
                photoPreview.src = '';
                photoPreview.classList.add('hidden');
            }
            if (photoPlaceholder) photoPlaceholder.classList.remove('hidden');
            if (faceStatusBadge) {
                faceStatusBadge.textContent = 'Not Enrolled';
                faceStatusBadge.className = 'face-badge-status not-enrolled';
            }
            if (faceFilename) faceFilename.textContent = 'No photo selected';
            if (removePhotoBtn) removePhotoBtn.classList.add('hidden');
        }

        editModeId = bData ? bData.id : null;
        document.getElementById('modal-title').textContent = bData ? 'Edit Beneficiary' : 'Add Beneficiary';
        modalOverlay.classList.remove('hidden');
    }

    if (modSave) {
        modSave.addEventListener('click', async () => {
            const benId = document.getElementById('mod-ben-id').value.trim();
            const name = document.getElementById('mod-ben-name').value.trim();
            if (!benId || !name) {
                alert("Beneficiary ID and Name are required.");
                return;
            }

            const validMembers = modalMembersList
                .filter(m => m.name && m.name.trim())
                .map(m => ({
                    name: m.name.trim(),
                    relation: m.relation || 'Member',
                    age: m.age !== '' && m.age !== null ? parseInt(m.age) : null,
                    photo_url: m.photo_url || null,
                    photo_base64: m.photo_base64 || null
                }));

            const payload = {
                beneficiary_id: benId,
                name: name,
                card_category: document.getElementById('mod-ben-card')?.value || 'PHH',
                phone_number: document.getElementById('mod-ben-phone')?.value.trim() || null,
                address: document.getElementById('mod-ben-address')?.value.trim() || null,
                family_members: parseInt(document.getElementById('mod-ben-members').value) || 1,
                monthly_entitlement: parseFloat(document.getElementById('mod-ben-monthly').value) || 0.0,
                bonus_quantity: parseFloat(document.getElementById('mod-ben-bonus')?.value) || 0.0,
                bonus_reason: document.getElementById('mod-ben-bonus-reason')?.value.trim() || null,
                carryover_quantity: parseFloat((document.getElementById('mod-ben-carryover') || {}).value) || 0.0,
                collected_quantity: parseFloat(document.getElementById('mod-ben-collected').value) || 0.0,
                status: document.getElementById('mod-ben-status').value,
                members: validMembers
            };

            if (currentEnrollPhotoBase64) {
                payload.photo_base64 = currentEnrollPhotoBase64;
            }

            const url = editModeId ? `/api/beneficiaries/${editModeId}` : '/api/beneficiaries';
            const method = editModeId ? 'PUT' : 'POST';

            try {
                const res = await fetch(url, {
                    method: method,
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(payload)
                });
                if(res.ok) {
                    window.closeAdminWebcam();
                    modalOverlay.classList.add('hidden');
                    loadBeneficiaries();
                    loadDashboard();
                } else {
                    const err = await res.json();
                    alert('Error: ' + (err.detail || 'Failed to save beneficiary'));
                }
            } catch(e) {
                console.error(e);
                alert('An error occurred while saving.');
            }
        });
    }
});
