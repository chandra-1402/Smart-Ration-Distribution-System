document.addEventListener('DOMContentLoaded', () => {
    const loginScreen = document.getElementById('portal-login-screen');
    const dashboardScreen = document.getElementById('portal-dashboard');
    const idInput = document.getElementById('portal-ben-id');
    const loginBtn = document.getElementById('portal-login-btn');
    const loginError = document.getElementById('portal-login-error');

    const refreshBtn = document.getElementById('dash-refresh-btn');
    const logoutBtn = document.getElementById('dash-logout-btn');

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
        if (window.location.search) {
            window.history.replaceState({}, '', window.location.pathname);
        }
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
        // 1. Government Facilities, Extra Bonus & Notices
        const noticesBox = document.getElementById('portal-notices-container');
        const noticesPill = document.getElementById('notices-count-pill');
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
            if (Number(d.bonus_quantity || 0) > 0) {
                notices.push({
                    badge_type: 'BONUS',
                    title: `Extra Govt Facility / Bonus Granted: +${Number(d.bonus_quantity).toFixed(2)} KG`,
                    message: d.bonus_reason ? `Scheme: ${d.bonus_reason}. Included in your available ration balance.` : 'Included in your available ration balance for this month.'
                });
            }
            (d.announcements || []).forEach(a => notices.push(a));
            if (noticesPill) noticesPill.textContent = `${notices.length} Active`;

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
            } else {
                noticesBox.innerHTML = `<p style="font-size:13.5px; color:var(--muted);">No additional government facility or bonus announcements at the moment.</p>`;
            }
        }

        // 2. Cycle & Beneficiary Details
        document.getElementById('dash-cycle-pill').textContent = `Month: ${d.current_month_label}`;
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
            photoEl.src = d.photo_url.startsWith('data:') ? d.photo_url : `${d.photo_url}?t=${Date.now()}`;
            photoEl.classList.remove('hidden');
            placeholderEl.classList.add('hidden');
        } else {
            photoEl.classList.add('hidden');
            placeholderEl.classList.remove('hidden');
        }

        // 3. Ration Taken Status Banner (When + How Much + Remaining)
        const banner = document.getElementById('p-ration-banner');
        const badge = document.getElementById('p-ration-badge');
        const headline = document.getElementById('p-ration-headline');
        const subtext = document.getElementById('p-ration-subtext');

        if (d.ration_status === 'NOT_TAKEN') {
            banner.className = 'ration-status-panel not-taken';
            badge.textContent = 'NOT TAKEN THIS MONTH';
            headline.textContent = 'You have NOT collected your ration yet';
            subtext.textContent = `Full ${d.remaining_quantity.toFixed(2)} KG ration is remaining and ready to collect at the machine.`;
        } else if (d.ration_status === 'PARTIALLY_TAKEN') {
            banner.className = 'ration-status-panel partial';
            badge.textContent = 'PARTIALLY TAKEN';
            headline.textContent = `Taken ${d.collected_quantity.toFixed(2)} KG • Remaining ${d.remaining_quantity.toFixed(2)} KG`;
            subtext.textContent = `Last taken on: ${formatDateTime(d.last_taken_at)}. Remaining ${d.remaining_quantity.toFixed(2)} KG is still available.`;
        } else {
            banner.className = 'ration-status-panel collected';
            badge.textContent = 'FULLY COLLECTED';
            headline.textContent = `Taken ${d.collected_quantity.toFixed(2)} KG (0.00 KG left)`;
            subtext.textContent = `Collected on: ${formatDateTime(d.last_taken_at)}. Next month will load fresh quota.`;
        }

        // 4. Clean 4-Card Summary
        const carryVal = Number(d.carryover_quantity || 0);
        const bonusVal = Number(d.bonus_quantity || 0);
        document.getElementById('k-monthly').textContent = `${d.total_quota.toFixed(2)} KG`;
        const monthlyNoteEl = document.getElementById('k-monthly-note');
        if (monthlyNoteEl) {
            const extras = [];
            if (carryVal > 0) extras.push(`+${carryVal.toFixed(2)} carry-over`);
            if (bonusVal > 0) extras.push(`+${bonusVal.toFixed(2)} bonus`);
            monthlyNoteEl.textContent = extras.length > 0
                ? `Base ${d.monthly_entitlement.toFixed(2)} KG (${extras.join(', ')})`
                : 'Fixed monthly government sanction';
        }

        document.getElementById('k-collected').textContent = `${d.collected_quantity.toFixed(2)} KG`;
        document.getElementById('k-collected-note').textContent = d.last_taken_at
            ? `Taken on: ${formatDateTime(d.last_taken_at)}`
            : 'Not taken yet this month';

        document.getElementById('k-remaining').textContent = `${d.remaining_quantity.toFixed(2)} KG`;
        document.getElementById('k-remaining-note').textContent = d.remaining_quantity > 0
            ? 'Still left to collect at machine'
            : 'No balance remaining this month';

        const bonusEl = document.getElementById('k-bonus');
        const bonusNoteEl = document.getElementById('k-bonus-note');
        if (bonusEl) bonusEl.textContent = `+${bonusVal.toFixed(2)} KG`;
        if (bonusNoteEl) {
            bonusNoteEl.textContent = (bonusVal > 0 && d.bonus_reason)
                ? d.bonus_reason
                : (bonusVal > 0 ? 'Special govt grant added' : 'No extra grant this month');
        }

        // 5. Household Family Members Roster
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
                const memberPhotoSrc = person.photo_url
                    ? (person.photo_url.startsWith('data:') ? person.photo_url : `${person.photo_url}?t=${Date.now()}`)
                    : '';
                const avatarHtml = memberPhotoSrc
                    ? `<img src="${memberPhotoSrc}" alt="${person.name}">`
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

        // 6. Past Transaction History
        const txBody = document.getElementById('portal-txns-body');
        document.getElementById('txn-count-pill').textContent = `${d.transactions.length} Record${d.transactions.length === 1 ? '' : 's'}`;
        txBody.innerHTML = '';

        if (d.transactions.length === 0) {
            txBody.innerHTML = `<tr><td colspan="5" style="text-align: center; color: var(--muted); padding: 24px;">No past ration transactions found yet.</td></tr>`;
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
    }
});

