document.addEventListener('DOMContentLoaded', () => {
    const loginScreen = document.getElementById('portal-login-screen');
    const dashboardScreen = document.getElementById('portal-dashboard');
    const idInput = document.getElementById('portal-ben-id');
    const loginBtn = document.getElementById('portal-login-btn');
    const loginError = document.getElementById('portal-login-error');

    const refreshBtn = document.getElementById('dash-refresh-btn');
    const logoutBtn = document.getElementById('dash-logout-btn');

    const prefInput = document.getElementById('pref-limit-input');
    const prefSlider = document.getElementById('pref-limit-slider');
    const savePrefBtn = document.getElementById('save-pref-btn');
    const resetPrefBtn = document.getElementById('reset-pref-btn');
    const prefFeedback = document.getElementById('pref-feedback');

    let currentBeneficiaryId = null;
    let currentData = null;

    // Auto-load from URL query ?id=JH1001 or sessionStorage if present
    const urlParams = new URLSearchParams(window.location.search);
    const paramId = urlParams.get('id') || sessionStorage.getItem('rationsetu_portal_id');
    if (paramId) {
        idInput.value = paramId;
        loadPortalAccount(paramId);
    }

    document.querySelectorAll('.demo-pill').forEach(btn => {
        btn.addEventListener('click', () => {
            const id = btn.getAttribute('data-id');
            idInput.value = id;
            loadPortalAccount(id);
        });
    });

    idInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            loginBtn.click();
        }
    });

    loginBtn.addEventListener('click', () => {
        const id = idInput.value.trim();
        if (!id) {
            showLoginError('Please enter your Ration / Beneficiary ID.');
            return;
        }
        loadPortalAccount(id);
    });

    refreshBtn.addEventListener('click', () => {
        if (currentBeneficiaryId) loadPortalAccount(currentBeneficiaryId);
    });

    logoutBtn.addEventListener('click', () => {
        currentBeneficiaryId = null;
        currentData = null;
        sessionStorage.removeItem('rationsetu_portal_id');
        dashboardScreen.classList.add('hidden');
        loginScreen.classList.add('active');
        loginError.classList.add('hidden');
        idInput.value = '';
    });

    function showLoginError(msg) {
        loginError.textContent = msg;
        loginError.classList.remove('hidden');
    }

    async function loadPortalAccount(benId) {
        loginError.classList.add('hidden');
        try {
            const res = await fetch(`/api/portal/beneficiary/${encodeURIComponent(benId.trim())}?t=${Date.now()}`, {
                cache: 'no-store'
            });
            const data = await res.json();
            if (!res.ok) {
                throw new Error(data.detail || 'Could not load beneficiary account.');
            }

            currentBeneficiaryId = data.beneficiary_id;
            currentData = data;
            sessionStorage.setItem('rationsetu_portal_id', data.beneficiary_id);

            renderPortalDashboard(data);

            loginScreen.classList.remove('active');
            dashboardScreen.classList.remove('hidden');
        } catch (err) {
            showLoginError(err.message);
        }
    }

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
                hour12: true
            });
        } catch (e) {
            return isoStr;
        }
    }

    function renderPortalDashboard(d) {
        // Notices & Machine Lock Banners
        const noticesBox = document.getElementById('portal-notices-container');
        if (noticesBox) {
            noticesBox.innerHTML = '';
            const notices = [];
            if (d.machine_locked) {
                notices.push({
                    badge_type: 'ALERT',
                    title: 'Ration Machine Temporarily Locked',
                    message: d.lock_reason || 'Dispensing kiosk is temporarily locked by government administration.'
                });
            }
            (d.announcements || []).forEach(a => notices.push(a));
            if (notices.length > 0) {
                notices.forEach(n => {
                    const div = document.createElement('div');
                    div.className = `notice-banner ${n.badge_type || 'INFO'}`;
                    div.innerHTML = `
                        <span class="notice-tag">${n.badge_type || 'INFO'}</span>
                        <div class="notice-body">
                            <strong>${n.title}</strong>
                            <p>${n.message}</p>
                        </div>
                    `;
                    noticesBox.appendChild(div);
                });
                noticesBox.classList.remove('hidden');
            } else {
                noticesBox.classList.add('hidden');
            }
        }

        // Cycle & Profile
        document.getElementById('dash-cycle-pill').textContent = `Billing Cycle: ${d.current_month_label}`;
        document.getElementById('p-id').textContent = d.beneficiary_id;
        const catEl = document.getElementById('p-category');
        if (catEl) catEl.textContent = d.card_category || 'PHH';
        document.getElementById('p-name').textContent = d.name;
        const totalMemberCount = (d.members && d.members.length > 0) ? Math.max(d.family_members, d.members.length + 1) : d.family_members;
        document.getElementById('p-members').textContent = `${totalMemberCount} Member${totalMemberCount === 1 ? '' : 's'}`;
        const contactEl = document.getElementById('p-contact');
        if (contactEl) {
            const parts = [d.phone_number ? `📞 ${d.phone_number}` : '', d.address ? `📍 ${d.address}` : ''].filter(Boolean);
            contactEl.textContent = parts.join('   •   ');
        }

        const acctStatus = document.getElementById('p-account-status');
        acctStatus.textContent = d.status;
        acctStatus.className = `status-chip ${d.status === 'Active' ? 'active' : 'inactive'}`;

        const photoEl = document.getElementById('p-photo');
        const placeholderEl = document.getElementById('p-photo-placeholder');
        if (d.photo_url) {
            photoEl.src = `${d.photo_url}?t=${Date.now()}`;
            photoEl.classList.remove('hidden');
            placeholderEl.classList.add('hidden');
        } else {
            photoEl.classList.add('hidden');
            placeholderEl.classList.remove('hidden');
        }

        // Ration Taken Status Banner
        const banner = document.getElementById('p-ration-banner');
        const badge = document.getElementById('p-ration-badge');
        const headline = document.getElementById('p-ration-headline');
        const subtext = document.getElementById('p-ration-subtext');

        if (d.ration_status === 'NOT_TAKEN') {
            banner.className = 'ration-status-panel not-taken';
            badge.textContent = 'NOT TAKEN THIS MONTH';
            headline.textContent = 'You have NOT collected your ration yet';
            subtext.textContent = `Full ${d.remaining_quantity.toFixed(2)} KG balance is untouched and waiting in your account.`;
        } else if (d.ration_status === 'PARTIALLY_TAKEN') {
            banner.className = 'ration-status-panel partial';
            badge.textContent = 'PARTIALLY TAKEN';
            headline.textContent = `Collected ${d.collected_quantity.toFixed(2)} KG so far`;
            subtext.textContent = `Last taken: ${formatDateTime(d.last_taken_at)}. You still have ${d.remaining_quantity.toFixed(2)} KG remaining in your account.`;
        } else {
            banner.className = 'ration-status-panel collected';
            badge.textContent = 'FULLY COLLECTED';
            headline.textContent = 'Monthly ration has been collected';
            subtext.textContent = `Completed on ${formatDateTime(d.last_taken_at)}. Next cycle will allocate your fresh quota.`;
        }

        // KPI Cards
        document.getElementById('k-monthly').textContent = `${d.monthly_entitlement.toFixed(2)} KG`;
        const bonusEl = document.getElementById('k-bonus');
        const bonusNoteEl = document.getElementById('k-bonus-note');
        if (bonusEl) bonusEl.textContent = `+${Number(d.bonus_quantity || 0).toFixed(2)} KG`;
        if (bonusNoteEl) {
            bonusNoteEl.textContent = (Number(d.bonus_quantity || 0) > 0 && d.bonus_reason)
                ? d.bonus_reason
                : 'No extra grant this cycle';
        }
        document.getElementById('k-carryover').textContent = `+${d.carryover_quantity.toFixed(2)} KG`;
        document.getElementById('k-collected').textContent = `${d.collected_quantity.toFixed(2)} KG`;
        document.getElementById('k-collected-note').textContent = d.last_taken_at
            ? `Last taken: ${formatDateTime(d.last_taken_at)}`
            : 'No withdrawals this cycle';
        document.getElementById('k-remaining').textContent = `${d.remaining_quantity.toFixed(2)} KG`;
        document.getElementById('k-remaining-note').textContent = d.reserved_for_next_month > 0
            ? `${d.withdrawable_now.toFixed(2)} KG active now • ${d.reserved_for_next_month.toFixed(2)} KG saved for next month`
            : 'Ready to withdraw or reserve for next month';

        // Planner Controls Setup
        const limitBadge = document.getElementById('p-limit-badge');
        if (d.preferred_monthly_limit !== null && d.preferred_monthly_limit !== undefined) {
            limitBadge.textContent = `Custom Limit: ${d.preferred_monthly_limit.toFixed(2)} KG`;
            limitBadge.className = 'planner-badge custom';
        } else {
            limitBadge.textContent = 'Using Full Quota';
            limitBadge.className = 'planner-badge';
        }

        const minAllowed = d.collected_quantity;
        const maxAllowed = d.total_quota;
        const stepSize = maxAllowed <= 2 ? 0.05 : 0.1;

        prefInput.min = minAllowed;
        prefInput.max = maxAllowed;
        prefInput.step = stepSize;
        prefSlider.min = minAllowed;
        prefSlider.max = maxAllowed;
        prefSlider.step = stepSize;

        const initialPlanned = (d.preferred_monthly_limit !== null && d.preferred_monthly_limit !== undefined)
            ? d.preferred_monthly_limit
            : d.total_quota;
        prefInput.value = initialPlanned.toFixed(2);
        prefSlider.value = initialPlanned.toFixed(2);

        document.getElementById('pref-range-hint').textContent = `(${minAllowed.toFixed(2)} – ${maxAllowed.toFixed(2)} KG)`;
        prefFeedback.classList.add('hidden');
        updatePlannerPreview(initialPlanned);

        // Render Past Transactions
        const txBody = document.getElementById('portal-txns-body');
        document.getElementById('txn-count-pill').textContent = `${d.transactions.length} Record${d.transactions.length === 1 ? '' : 's'}`;
        txBody.innerHTML = '';

        if (d.transactions.length === 0) {
            txBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--muted); padding: 24px;">No past dispensing transactions found for this account.</td></tr>`;
        } else {
            d.transactions.forEach(t => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><strong>${t.transaction_id}</strong></td>
                    <td>${formatDateTime(t.completed_at || t.created_at)}</td>
                    <td>${t.target_quantity.toFixed(2)} KG</td>
                    <td><strong>${t.actual_quantity.toFixed(2)} KG</strong></td>
                    <td><span class="txn-badge ${t.status === 'Completed' ? '' : 'failed'}">${t.status}</span></td>
                `;
                txBody.appendChild(tr);
            });
        }

        // Render Monthly Carry-Over Ledger
        const ledgerBody = document.getElementById('portal-ledger-body');
        document.getElementById('ledger-count-pill').textContent = `${d.quota_history.length} Cycle${d.quota_history.length === 1 ? '' : 's'}`;
        ledgerBody.innerHTML = '';

        if (d.quota_history.length === 0) {
            ledgerBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--muted); padding: 24px;">No closed monthly cycles yet. Unused quota from this month will appear here after cycle rollover.</td></tr>`;
        } else {
            d.quota_history.forEach(row => {
                const tr = document.createElement('tr');
                tr.innerHTML = `
                    <td><strong>${row.month_label}</strong></td>
                    <td>${row.base_entitlement.toFixed(2)} KG</td>
                    <td style="color: var(--blue);">+${row.carryover_in.toFixed(2)} KG</td>
                    <td>${row.collected.toFixed(2)} KG</td>
                    <td style="color: var(--saffron); font-weight: 700;">+${row.carryover_out.toFixed(2)} KG</td>
                `;
                ledgerBody.appendChild(tr);
            });
        }

        // Render Household Family Members Roster
        const membersGrid = document.getElementById('portal-members-grid');
        const membersCountPill = document.getElementById('members-count-pill');
        if (membersGrid) {
            membersGrid.innerHTML = '';
            const allPeople = [{
                name: d.name,
                relation: 'Head of Household',
                age: null,
                photo_url: d.photo_url
            }, ...(d.members || [])];

            if (membersCountPill) {
                membersCountPill.textContent = `${allPeople.length} Registered`;
            }

            allPeople.forEach(person => {
                const card = document.createElement('div');
                card.className = 'portal-member-item';
                const avatarHtml = person.photo_url
                    ? `<img src="${person.photo_url}?t=${Date.now()}" alt="${person.name}">`
                    : '👤';
                const ageStr = person.age ? ` • Age ${person.age}` : '';
                const faceStr = person.photo_url ? ' • ✓ Face Auth Ready' : '';
                card.innerHTML = `
                    <div class="portal-member-avatar">${avatarHtml}</div>
                    <div class="portal-member-info">
                        <strong>${person.name}</strong>
                        <span>${person.relation}${ageStr}${faceStr}</span>
                    </div>
                `;
                membersGrid.appendChild(card);
            });
        }
    }

    function updatePlannerPreview(plannedTotal) {
        if (!currentData) return;
        const totalQuota = currentData.total_quota;
        const collected = currentData.collected_quantity;
        const clamped = Math.max(collected, Math.min(totalQuota, Number(plannedTotal) || 0));

        const canWithdrawNow = Math.max(0, clamped - collected);
        const creditNextMonth = Math.max(0, totalQuota - clamped);

        document.getElementById('sum-total').textContent = `${totalQuota.toFixed(2)} KG`;
        document.getElementById('sum-now').textContent = `${canWithdrawNow.toFixed(2)} KG`;
        document.getElementById('sum-next').textContent = `${creditNextMonth.toFixed(2)} KG`;

        document.getElementById('leg-taken').textContent = `${collected.toFixed(2)} KG`;
        document.getElementById('leg-withdrawable').textContent = `${canWithdrawNow.toFixed(2)} KG`;
        document.getElementById('leg-carryover').textContent = `${creditNextMonth.toFixed(2)} KG`;

        if (totalQuota > 0) {
            document.getElementById('bar-taken').style.width = `${(collected / totalQuota) * 100}%`;
            document.getElementById('bar-withdrawable').style.width = `${(canWithdrawNow / totalQuota) * 100}%`;
            document.getElementById('bar-carryover').style.width = `${(creditNextMonth / totalQuota) * 100}%`;
        } else {
            document.getElementById('bar-taken').style.width = '0%';
            document.getElementById('bar-withdrawable').style.width = '0%';
            document.getElementById('bar-carryover').style.width = '0%';
        }
    }

    prefInput.addEventListener('input', () => {
        const val = parseFloat(prefInput.value);
        if (!isNaN(val)) {
            prefSlider.value = val;
            updatePlannerPreview(val);
        }
    });

    prefSlider.addEventListener('input', () => {
        const val = parseFloat(prefSlider.value);
        prefInput.value = val.toFixed(2);
        updatePlannerPreview(val);
    });

    document.querySelectorAll('.preset-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            if (!currentData) return;
            const pct = parseFloat(btn.getAttribute('data-pct'));
            const targetVal = Math.max(currentData.collected_quantity, +(currentData.total_quota * pct).toFixed(2));
            prefInput.value = targetVal.toFixed(2);
            prefSlider.value = targetVal.toFixed(2);
            updatePlannerPreview(targetVal);
        });
    });

    async function submitPreference(limitValue) {
        if (!currentBeneficiaryId) return;
        prefFeedback.classList.add('hidden');
        try {
            const res = await fetch(`/api/portal/beneficiary/${encodeURIComponent(currentBeneficiaryId)}/withdrawal-preference`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ preferred_monthly_limit: limitValue })
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Failed to update preference.');

            await loadPortalAccount(currentBeneficiaryId);
            prefFeedback.textContent = data.message;
            prefFeedback.className = 'pref-feedback success';
            prefFeedback.classList.remove('hidden');
        } catch (err) {
            prefFeedback.textContent = err.message;
            prefFeedback.className = 'pref-feedback error';
            prefFeedback.classList.remove('hidden');
        }
    }

    savePrefBtn.addEventListener('click', () => {
        const val = parseFloat(prefInput.value);
        if (isNaN(val)) {
            prefFeedback.textContent = 'Please enter a valid number in KG.';
            prefFeedback.className = 'pref-feedback error';
            prefFeedback.classList.remove('hidden');
            return;
        }
        submitPreference(val);
    });

    resetPrefBtn.addEventListener('click', () => {
        submitPreference(null);
    });
});

