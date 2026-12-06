document.addEventListener('DOMContentLoaded', () => {
    // Screens
    const verifyScreen = document.getElementById('verification-screen');
    const faceAuthScreen = document.getElementById('face-auth-screen');
    const loadScreen = document.getElementById('loading-screen');
    const detailsScreen = document.getElementById('details-screen');
    const dispenseScreen = document.getElementById('dispensing-screen');
    const completeScreen = document.getElementById('completion-screen');

    // Inputs & Buttons
    const idInput = document.getElementById('beneficiary-id');
    const verifyBtn = document.getElementById('verify-btn');
    const errorMsg = document.getElementById('verify-error');
    const resetBtn = document.getElementById('reset-btn');
    const manualSnapBtn = document.getElementById('manual-snap-btn');
    const faceCancelBtn = document.getElementById('face-cancel-btn');

    // Face Auth Elements
    const faceVideo = document.getElementById('face-video');
    const faceCanvas = document.getElementById('face-canvas');
    const faceOval = document.getElementById('face-oval');
    const livenessPill = document.getElementById('liveness-pill');
    const livenessIcon = document.getElementById('liveness-icon');
    const livenessText = document.getElementById('liveness-text');
    const faceBenInfo = document.getElementById('face-ben-info');
    const detPhoto = document.getElementById('det-photo');

    // DOM Elements - Details
    const detName = document.getElementById('det-name');
    const detId = document.getElementById('det-id');
    const detRemaining = document.getElementById('det-remaining');
    const qtyInput = document.getElementById('dispense-qty-input');
    const withdrawError = document.getElementById('withdraw-error');
    const confirmDispenseBtn = document.getElementById('confirm-dispense-btn');
    const detailsCancelBtn = document.getElementById('details-cancel-btn');

    // DOM Elements - Dispense
    const dispCurrent = document.getElementById('disp-current');
    const dispProgress = document.getElementById('disp-progress');
    const dispPercentage = document.getElementById('disp-percentage');
    const dispTarget = document.getElementById('disp-target');
    const dispRemaining = document.getElementById('disp-remaining');
    const dispUid = document.getElementById('disp-uid');
    const dispUname = document.getElementById('disp-uname');

    // DOM Elements - Complete
    const compTarget = document.getElementById('comp-target');
    const compActual = document.getElementById('comp-actual');
    const compRemaining = document.getElementById('comp-remaining');
    const compTxid = document.getElementById('comp-txid');
    const compUid = document.getElementById('comp-uid');
    const compDatetime = document.getElementById('comp-datetime');

    let ws = null;
    let currentBeneficiary = null;
    let currentJobId = null;
    let lastMatchedMember = null;
    let lastDispenseTarget = null;
    let lastCompletionPayload = null;
    let activeScreenName = 'verification';
    let livenessStateKey = 'livenessSearching';

    // --- Bilingual Translation (English & Hindi) + Voice Guidance Engine ---
    const I18N = {
        en: {
            brandTitle: 'RATIONSETU',
            brandSub: 'SMART RATION DISTRIBUTION SYSTEM',
            govtPill: 'GOVT. OF INDIA',
            readyPill: 'MACHINE READY',
            footerTag: 'AUTOMATED PDS DISPENSING UNIT • BIOMETRIC & LOAD-CELL VERIFIED',
            voiceOn: '🔊 Voice ON',
            voiceOff: '🔇 Voice OFF',
            listenBtn: '🔊 Listen',
            dealerRefillBtn: '🔑 Dealer Refill',
            step1Badge: 'STEP 1 • IDENTIFY BENEFICIARY',
            step1Title: 'Enter Your Ration ID',
            step1Sub: 'Use the touchscreen keyboard to enter your beneficiary ID and start ration collection.',
            idLabel: 'Ration / Beneficiary ID',
            idPlaceholder: 'Tap keys → (e.g. JH1001)',
            verifyBtn: 'VERIFY & START →',
            stepProgress1: '1. Enter ID',
            stepProgress2: '2. Face Check',
            stepProgress3: '3. Collect Grain',
            kbdAlphaLabel: 'TOUCHSCREEN KEYBOARD',
            kbdClear: 'Clear',
            livenessSearching: 'Position face inside oval',
            livenessBlink: 'Please BLINK your eyes now',
            livenessManualReady: 'Camera Ready - Click Manual Capture',
            livenessAuth: 'Authenticating...',
            livenessBlinkAuth: 'Blink Confirmed! Authenticating...',
            livenessManualAuth: 'Manual Capture! Authenticating...',
            step2Badge: 'STEP 2 • BIOMETRIC LIVENESS',
            step2Title: 'Face Authentication',
            faceBenPrefix: 'Beneficiary:',
            faceBenLoading: 'Verifying Beneficiary...',
            faceSubtext: '👁️ Look directly at the camera frame and <strong>BLINK YOUR EYES</strong> to verify &amp; capture automatically.',
            manualSnapBtn: '📸 Capture & Verify Face',
            faceCancelBtn: '← Cancel & Return',
            loadTitle: 'VERIFYING BENEFICIARY...',
            loadStep1: 'Checking registration...',
            loadStep2: 'Checking entitlement...',
            loadStep3: 'Checking remaining quota...',
            verifiedShield: 'Biometric Face Verified',
            idTag: 'ID:',
            remainingTag: 'Remaining:',
            kgUnit: 'KG',
            qtyLabel: 'Enter Quantity to Withdraw (KG)',
            qtyClear: 'Clear',
            qtyPlaceholder: 'Tap numeric keys →',
            confirmBtn: 'CONFIRM & DISPENSE →',
            startingBtn: 'STARTING...',
            cancelBtn: '← Cancel',
            kbdNumLabel: 'QUANTITY KEYPAD (KG)',
            collectedBy: 'Collected by',
            dispBadge: 'DISPENSING IN PROGRESS',
            dispTitle: 'ACTIVE DISPENSING',
            dispWarn: '⚠️ Do not remove grain container',
            liveWeightLabel: 'LIVE LOAD CELL WEIGHT',
            targetWeightLabel: 'Target Weight',
            remainingDispLabel: 'Remaining to Dispense',
            benIdLabel: 'Beneficiary ID:',
            benNameLabel: 'Name:',
            compTitle: 'RATION DISPENSED',
            compSub: 'Transaction Successful',
            compTargetLabel: 'Target Quantity',
            compActualLabel: 'Actual Dispensed',
            compRemLabel: 'Remaining Left',
            compTxLabel: 'Transaction ID:',
            compUidLabel: 'Beneficiary ID:',
            compDtLabel: 'Date & Time:',
            compThanks: 'Thank you for using RationSetu Smart Ration System.',
            resetBtn: 'NEW TRANSACTION →',
            errEmptyId: 'Please enter your Ration or Beneficiary ID.',
            errInvalidQty: 'Please enter a valid quantity greater than 0 KG.',
            errMaxQuota: 'Maximum available quota is {max} KG.',
            errCamera: 'Camera access is needed for Face Biometric Authentication. Please allow camera permissions.',
            errFaceMismatch: 'Face did not match registered records.',
            errVerifyFailed: 'Verification failed. Please check your Beneficiary ID.'
        },
        hi: {
            brandTitle: 'राशनसेतु',
            brandSub: 'स्मार्ट राशन वितरण प्रणाली',
            govtPill: 'भारत सरकार',
            readyPill: 'मशीन तैयार',
            footerTag: 'स्वचालित पीडीएस वितरण इकाई • बायोमेट्रिक एवं तौल सत्यापित',
            voiceOn: '🔊 आवाज़ चालू',
            voiceOff: '🔇 आवाज़ बंद',
            listenBtn: '🔊 सुनें',
            dealerRefillBtn: '🔑 डीलर रिफिल',
            step1Badge: 'चरण 1 • लाभार्थी पहचान',
            step1Title: 'अपना राशन आईडी दर्ज करें',
            step1Sub: 'राशन लेने के लिए टचस्क्रीन कीबोर्ड से अपना लाभार्थी आईडी दर्ज करें।',
            idLabel: 'राशन / लाभार्थी आईडी',
            idPlaceholder: 'कुंजियाँ दबाएं → (जैसे JH1001)',
            verifyBtn: 'सत्यापित करें और शुरू करें →',
            stepProgress1: '1. आईडी दर्ज करें',
            stepProgress2: '2. चेहरा जांच',
            stepProgress3: '3. अनाज प्राप्त करें',
            kbdAlphaLabel: 'टचस्क्रीन कीबोर्ड',
            kbdClear: 'साफ़',
            livenessSearching: 'चेहरा अंडाकार घेरे में रखें',
            livenessBlink: 'कृपया अभी अपनी आँखें झपकाएं',
            livenessManualReady: 'कैमरा तैयार है - फोटो कैप्चर दबाएं',
            livenessAuth: 'सत्यापन हो रहा है...',
            livenessBlinkAuth: 'पलक झपकना सफल! सत्यापन हो रहा है...',
            livenessManualAuth: 'फोटो कैप्चर! सत्यापन हो रहा है...',
            step2Badge: 'चरण 2 • बायोमेट्रिक चेहरा जांच',
            step2Title: 'चेहरा सत्यापन',
            faceBenPrefix: 'लाभार्थी:',
            faceBenLoading: 'लाभार्थी सत्यापित हो रहा है...',
            faceSubtext: '👁️ कैमरे की ओर सीधे देखें और स्वतः सत्यापन के लिए <strong>अपनी आँखें झपकाएं</strong>।',
            manualSnapBtn: '📸 फोटो कैप्चर और सत्यापित करें',
            faceCancelBtn: '← रद्द करें और वापस जाएं',
            loadTitle: 'लाभार्थी की जांच हो रही है...',
            loadStep1: 'पंजीकरण की जांच हो रही है...',
            loadStep2: 'राशन पात्रता की जांच हो रही है...',
            loadStep3: 'शेष कोटा की जांच हो रही है...',
            verifiedShield: 'चेहरा सत्यापित हो गया',
            idTag: 'आईडी:',
            remainingTag: 'शेष कोटा:',
            kgUnit: 'किग्रा',
            qtyLabel: 'निकालने के लिए मात्रा दर्ज करें (किग्रा)',
            qtyClear: 'साफ़ करें',
            qtyPlaceholder: 'नंबर कीपैड दबाएं →',
            confirmBtn: 'पुष्टि करें और राशन निकालें →',
            startingBtn: 'शुरू हो रहा है...',
            cancelBtn: '← रद्द करें',
            kbdNumLabel: 'मात्रा कीपैड (किग्रा)',
            collectedBy: 'संग्रहकर्ता:',
            dispBadge: 'अनाज वितरण जारी है',
            dispTitle: 'राशन निकल रहा है',
            dispWarn: '⚠️ कृपया अनाज का बर्तन न हटाएं',
            liveWeightLabel: 'वर्तमान तौल (लोड सेल)',
            targetWeightLabel: 'लक्ष्य वजन',
            remainingDispLabel: 'शेष वितरण',
            benIdLabel: 'लाभार्थी आईडी:',
            benNameLabel: 'नाम:',
            compTitle: 'राशन वितरण पूर्ण',
            compSub: 'लेन-देन सफल रहा',
            compTargetLabel: 'लक्ष्य मात्रा',
            compActualLabel: 'वास्तविक वितरित मात्रा',
            compRemLabel: 'बचा हुआ कोटा',
            compTxLabel: 'लेन-देन आईडी:',
            compUidLabel: 'लाभार्थी आईडी:',
            compDtLabel: 'दिनांक और समय:',
            compThanks: 'राशनसेतु स्मार्ट राशन प्रणाली का उपयोग करने के लिए धन्यवाद।',
            resetBtn: 'नया लेन-देन शुरू करें →',
            errEmptyId: 'कृपया अपना राशन या लाभार्थी आईडी दर्ज करें।',
            errInvalidQty: 'कृपया 0 किग्रा से अधिक सही मात्रा दर्ज करें।',
            errMaxQuota: 'अधिकतम उपलब्ध कोटा {max} किग्रा है।',
            errCamera: 'चेहरा सत्यापन के लिए कैमरा अनुमति आवश्यक है। कृपया कैमरा एक्सेस दें।',
            errFaceMismatch: 'चेहरा पंजीकृत रिकॉर्ड से मेल नहीं खाया।',
            errVerifyFailed: 'सत्यापन विफल रहा। कृपया अपना लाभार्थी आईडी जांचें।'
        }
    };

    const langEnBtn = document.getElementById('lang-en-btn');
    const langHiBtn = document.getElementById('lang-hi-btn');
    const voiceToggleBtn = document.getElementById('kiosk-voice-toggle');

    let currentLang = localStorage.getItem('rationsetu_kiosk_lang') === 'hi' ? 'hi' : 'en';
    let voiceEnabled = localStorage.getItem('rationsetu_kiosk_voice') !== 'false';
    let availableVoices = [];
    let verifySpokenOnce = false;

    function t(key, vars = {}) {
        const dict = I18N[currentLang] || I18N.en;
        let text = dict[key] !== undefined ? dict[key] : (I18N.en[key] || key);
        Object.entries(vars).forEach(([k, v]) => {
            text = text.replace(`{${k}}`, v);
        });
        return text;
    }

    function refreshVoices() {
        if (!('speechSynthesis' in window)) return;
        availableVoices = window.speechSynthesis.getVoices() || [];
    }
    if ('speechSynthesis' in window) {
        refreshVoices();
        window.speechSynthesis.addEventListener('voiceschanged', refreshVoices);
    }

    function pickVoiceForLang(lang) {
        if (!availableVoices.length) refreshVoices();
        if (lang === 'hi') {
            return availableVoices.find(v => /^hi[-_]?IN/i.test(v.lang))
                || availableVoices.find(v => /^hi/i.test(v.lang))
                || null;
        }
        return availableVoices.find(v => /^en[-_]?IN/i.test(v.lang))
            || availableVoices.find(v => /^en[-_]?(GB|US)/i.test(v.lang))
            || availableVoices.find(v => /^en/i.test(v.lang))
            || null;
    }

    function updateVoiceToggleUI() {
        if (!voiceToggleBtn) return;
        voiceToggleBtn.textContent = voiceEnabled ? t('voiceOn') : t('voiceOff');
        voiceToggleBtn.setAttribute('aria-pressed', String(voiceEnabled));
        voiceToggleBtn.classList.toggle('muted', !voiceEnabled);
        if (!voiceEnabled) voiceToggleBtn.classList.remove('speaking');
    }

    function speakText(text, force = false) {
        if (!text || (!voiceEnabled && !force) || !('speechSynthesis' in window)) return;
        try {
            window.speechSynthesis.cancel();
            const utter = new SpeechSynthesisUtterance(text);
            utter.lang = currentLang === 'hi' ? 'hi-IN' : 'en-IN';
            const voice = pickVoiceForLang(currentLang);
            if (voice) utter.voice = voice;
            utter.rate = currentLang === 'hi' ? 0.94 : 0.96;
            utter.pitch = 1.0;

            utter.onstart = () => {
                if (voiceToggleBtn) voiceToggleBtn.classList.add('speaking');
            };
            const done = () => {
                if (voiceToggleBtn) voiceToggleBtn.classList.remove('speaking');
            };
            utter.onend = done;
            utter.onerror = done;

            window.speechSynthesis.speak(utter);
        } catch (e) {}
    }

    function getScreenVoiceCommand(screenName = activeScreenName) {
        if (screenName === 'face') {
            const name = currentBeneficiary ? currentBeneficiary.name : '';
            if (currentLang === 'hi') {
                return `${name ? name + ' जी, ' : ''}आपका राशन आईडी सत्यापित हो गया है। कृपया कैमरे की ओर सीधे देखें और सत्यापन के लिए अपनी आँखें झपकाएं, या फोटो कैप्चर बटन दबाएं।`;
            }
            return `${name ? name + ', ' : ''}your Ration ID is verified. Please look directly into the camera and blink your eyes to verify your face, or press Capture and Verify Face.`;
        }
        if (screenName === 'details') {
            const name = currentBeneficiary ? currentBeneficiary.name : '';
            const rem = currentBeneficiary
                ? Number(currentBeneficiary.withdrawable_now ?? currentBeneficiary.remaining_quantity ?? 0).toFixed(2)
                : '0';
            if (currentLang === 'hi') {
                return `${name ? name + ' जी, ' : ''}आपका चेहरा सत्यापित हो गया है। आपका शेष राशन कोटा ${rem} किलोग्राम है। कृपया दाईं ओर नंबर कीपैड से अनाज की मात्रा दर्ज करें और पुष्टि करें और राशन निकालें बटन दबाएं।`;
            }
            return `Face verified${name ? ' for ' + name : ''}. Your remaining quota is ${rem} kilograms. Please enter the quantity to withdraw using the number keypad, then tap Confirm and Dispense.`;
        }
        if (screenName === 'dispensing') {
            const target = lastDispenseTarget ? lastDispenseTarget.toFixed(2) : '';
            if (currentLang === 'hi') {
                return `${target ? target + ' किलोग्राम ' : ''}अनाज निकाला जा रहा है। कृपया पूरा अनाज निकलने तक अपना बर्तन मशीन के नीचे ही रखें।`;
            }
            return `Dispensing ${target ? target + ' kilograms of ' : ''}grain. Please keep your container under the nozzle and do not remove it.`;
        }
        if (screenName === 'completion') {
            const actual = lastCompletionPayload ? Number(lastCompletionPayload.currentWeight || 0).toFixed(2) : '';
            if (currentLang === 'hi') {
                return `लेन-देन सफल रहा। ${actual ? actual + ' किलोग्राम अनाज वितरित किया गया है। ' : ''}कृपया अपना राशन ले लें। राशन सेतु का उपयोग करने के लिए धन्यवाद।`;
            }
            return `Transaction successful. ${actual ? actual + ' kilograms of grain dispensed. ' : ''}Please collect your ration. Thank you for using Ration Setu.`;
        }
        // Default: verification screen
        if (currentLang === 'hi') {
            return 'राशन सेतु में आपका स्वागत है। कृपया दाईं ओर दिए गए टचस्क्रीन कीबोर्ड से अपना राशन या लाभार्थी आईडी दर्ज करें, और सत्यापित करें बटन दबाएं।';
        }
        return 'Welcome to Ration Setu. Please enter your Ration or Beneficiary ID using the touchscreen keyboard on the right, then press Verify and Start.';
    }

    function applyTranslations() {
        document.documentElement.lang = currentLang;
        if (langEnBtn) langEnBtn.classList.toggle('active', currentLang === 'en');
        if (langHiBtn) langHiBtn.classList.toggle('active', currentLang === 'hi');

        document.querySelectorAll('[data-i18n]').forEach(el => {
            const key = el.getAttribute('data-i18n');
            if (key) el.textContent = t(key);
        });
        document.querySelectorAll('[data-i18n-html]').forEach(el => {
            const key = el.getAttribute('data-i18n-html');
            if (key) el.innerHTML = t(key);
        });
        document.querySelectorAll('[data-i18n-placeholder]').forEach(el => {
            const key = el.getAttribute('data-i18n-placeholder');
            if (key) el.setAttribute('placeholder', t(key));
        });

        // Update dynamic elements that store state
        if (livenessText && livenessStateKey) {
            livenessText.textContent = t(livenessStateKey);
        }
        if (faceBenInfo) {
            faceBenInfo.innerHTML = currentBeneficiary
                ? `${t('faceBenPrefix')} <strong>${currentBeneficiary.name}</strong> (${currentBeneficiary.beneficiary_id})`
                : t('faceBenLoading');
        }
        if (detName && currentBeneficiary) {
            detName.textContent = lastMatchedMember
                ? `${currentBeneficiary.name} (${t('collectedBy')} ${lastMatchedMember})`
                : currentBeneficiary.name;
        }
        if (confirmDispenseBtn) {
            confirmDispenseBtn.textContent = confirmDispenseBtn.disabled ? t('startingBtn') : t('confirmBtn');
        }
        updateVoiceToggleUI();
    }

    function setLanguage(lang, speak = true) {
        currentLang = lang === 'hi' ? 'hi' : 'en';
        localStorage.setItem('rationsetu_kiosk_lang', currentLang);
        applyTranslations();
        if (speak) {
            speakText(getScreenVoiceCommand(activeScreenName));
        }
    }

    if (langEnBtn) langEnBtn.addEventListener('click', () => setLanguage('en', true));
    if (langHiBtn) langHiBtn.addEventListener('click', () => setLanguage('hi', true));

    if (voiceToggleBtn) {
        voiceToggleBtn.addEventListener('click', () => {
            voiceEnabled = !voiceEnabled;
            localStorage.setItem('rationsetu_kiosk_voice', String(voiceEnabled));
            updateVoiceToggleUI();
            if (voiceEnabled) {
                speakText(getScreenVoiceCommand(activeScreenName), true);
            } else if ('speechSynthesis' in window) {
                window.speechSynthesis.cancel();
            }
        });
    }

    document.querySelectorAll('.kiosk-listen-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            const targetScreen = btn.getAttribute('data-voice-screen') || activeScreenName;
            if (!voiceEnabled) {
                voiceEnabled = true;
                localStorage.setItem('rationsetu_kiosk_voice', 'true');
                updateVoiceToggleUI();
            }
            speakText(getScreenVoiceCommand(targetScreen), true);
        });
    });

    if (idInput) {
        idInput.addEventListener('focus', () => {
            if (!verifySpokenOnce && activeScreenName === 'verification') {
                verifySpokenOnce = true;
                speakText(getScreenVoiceCommand('verification'));
            }
        });
    }

    // Apply initial saved language immediately
    applyTranslations();

    // Helper: Show Screen
    function showScreen(screenEl, screenName = null) {
        document.querySelectorAll('.screen').forEach(s => s.classList.remove('active'));
        screenEl.classList.add('active');
        if (screenName) {
            activeScreenName = screenName;
        }
    }

    let pollInterval = null;

    // Helper: Connect WebSocket or Poll
    function connectWebSocket() {
        if(pollInterval) clearInterval(pollInterval);
        
        // Start HTTP polling fallback every 500ms since localtunnel drops WebSockets
        pollInterval = setInterval(async () => {
            try {
                const res = await fetch(`/api/dispense/status?t=${Date.now()}`, { cache: 'no-store' });
                if(!res.ok) return;
                const data = await res.json();
                
                if (data.jobId === currentJobId) {
                    handleWeightUpdate(data);
                }
            } catch(e) {}
        }, 500);

        const wsUrl = new URL('/ws', window.location.href);
        wsUrl.protocol = wsUrl.protocol.replace('http', 'ws');
        
        if(ws) ws.close();
        ws = new WebSocket(wsUrl.href);
        
        ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            if(data.type === 'weight:update' && data.payload.jobId === currentJobId) {
                handleWeightUpdate(data.payload);
            }
        };
    }

    // --- Camera & Aadhaar Face Liveness State ---
    let cameraStream = null;
    let cameraInstance = null;
    let faceMesh = null;
    let isAuthenticating = false;
    let eyesClosed = false;
    let eyesClosedStartTime = 0;

    function playCaptureChime() {
        try {
            const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
            const osc = audioCtx.createOscillator();
            const gain = audioCtx.createGain();
            osc.connect(gain);
            gain.connect(audioCtx.destination);
            osc.type = 'sine';
            osc.frequency.setValueAtTime(587.33, audioCtx.currentTime); // D5
            osc.frequency.exponentialRampToValueAtTime(880, audioCtx.currentTime + 0.15); // A5
            gain.gain.setValueAtTime(0.3, audioCtx.currentTime);
            gain.gain.exponentialRampToValueAtTime(0.01, audioCtx.currentTime + 0.25);
            osc.start();
            osc.stop(audioCtx.currentTime + 0.25);
        } catch(e) {}
    }

    function computeEAR(landmarks, topIdx, bottomIdx, leftIdx, rightIdx) {
        const top = landmarks[topIdx];
        const bottom = landmarks[bottomIdx];
        const left = landmarks[leftIdx];
        const right = landmarks[rightIdx];
        const vDist = Math.hypot(top.x - bottom.x, top.y - bottom.y);
        const hDist = Math.hypot(left.x - right.x, left.y - right.y);
        if (hDist === 0) return 0.25;
        return vDist / hDist;
    }

    async function startFaceAuthentication() {
        isAuthenticating = false;
        eyesClosed = false;
        faceOval.className = 'face-oval';
        livenessPill.className = 'liveness-pill searching';
        livenessIcon.textContent = '👤';
        livenessStateKey = 'livenessSearching';
        livenessText.textContent = t(livenessStateKey);

        try {
            cameraStream = await navigator.mediaDevices.getUserMedia({
                video: { width: 640, height: 480, facingMode: 'user' },
                audio: false
            });
            faceVideo.srcObject = cameraStream;
            await faceVideo.play();
        } catch (err) {
            console.error("Camera access error:", err);
            speakText(t('errCamera'));
            alert(t('errCamera'));
            showScreen(verifyScreen, 'verification');
            return;
        }

        initFaceMesh();
    }

    function stopCamera() {
        if (cameraInstance) {
            try { cameraInstance.stop(); } catch(e) {}
            cameraInstance = null;
        }
        if (cameraStream) {
            cameraStream.getTracks().forEach(track => track.stop());
            cameraStream = null;
        }
        faceVideo.srcObject = null;
    }

    function initFaceMesh() {
        if (typeof FaceMesh === 'undefined') {
            console.warn("MediaPipe FaceMesh not loaded from CDN. Manual capture available.");
            livenessPill.className = 'liveness-pill blink';
            livenessStateKey = 'livenessManualReady';
            livenessText.textContent = t(livenessStateKey);
            return;
        }

        try {
            faceMesh = new FaceMesh({
                locateFile: (file) => `https://cdn.jsdelivr.net/npm/@mediapipe/face_mesh/${file}`
            });

            faceMesh.setOptions({
                maxNumFaces: 1,
                refineLandmarks: true,
                minDetectionConfidence: 0.5,
                minTrackingConfidence: 0.5
            });

            faceMesh.onResults(onFaceMeshResults);

            if (typeof Camera !== 'undefined') {
                cameraInstance = new Camera(faceVideo, {
                    onFrame: async () => {
                        if (cameraStream && !isAuthenticating) {
                            try { await faceMesh.send({ image: faceVideo }); } catch(e) {}
                        }
                    },
                    width: 640,
                    height: 480
                });
                cameraInstance.start();
            } else {
                const processFrame = async () => {
                    if (cameraStream && !isAuthenticating) {
                        try { await faceMesh.send({ image: faceVideo }); } catch(e) {}
                        requestAnimationFrame(processFrame);
                    }
                };
                requestAnimationFrame(processFrame);
            }
        } catch(e) {
            console.error("FaceMesh initialization error:", e);
        }
    }

    function onFaceMeshResults(results) {
        if (isAuthenticating) return;

        if (!results.multiFaceLandmarks || results.multiFaceLandmarks.length === 0) {
            faceOval.className = 'face-oval';
            livenessPill.className = 'liveness-pill searching';
            livenessIcon.textContent = '👤';
            livenessStateKey = 'livenessSearching';
            livenessText.textContent = t(livenessStateKey);
            return;
        }

        const landmarks = results.multiFaceLandmarks[0];
        faceOval.className = 'face-oval aligned blink-prompt';
        livenessPill.className = 'liveness-pill blink';
        livenessIcon.textContent = '👁️';
        livenessStateKey = 'livenessBlink';
        livenessText.textContent = t(livenessStateKey);

        // Eye Aspect Ratio for blink detection
        const leftEAR = computeEAR(landmarks, 386, 374, 362, 263);
        const rightEAR = computeEAR(landmarks, 159, 145, 33, 133);
        const avgEAR = (leftEAR + rightEAR) / 2;

        if (avgEAR < 0.17) {
            if (!eyesClosed) {
                eyesClosed = true;
                eyesClosedStartTime = Date.now();
            }
        } else if (avgEAR >= 0.22 && eyesClosed) {
            const duration = Date.now() - eyesClosedStartTime;
            eyesClosed = false;
            // Valid natural human blink is between 80ms and 800ms
            if (duration >= 80 && duration <= 800) {
                captureAndAuthenticateFace('livenessBlinkAuth');
            }
        }
    }

    async function captureAndAuthenticateFace(statusKey = 'livenessAuth') {
        if (isAuthenticating) return;
        isAuthenticating = true;

        playCaptureChime();

        faceOval.className = 'face-oval success';
        livenessPill.className = 'liveness-pill success';
        livenessIcon.textContent = '✓';
        livenessStateKey = statusKey;
        livenessText.textContent = t(statusKey);

        // Capture frame FIRST while video is active, then pause cleanly
        faceCanvas.width = 320;
        faceCanvas.height = 240;
        const ctx = faceCanvas.getContext('2d');
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        // Un-mirror snapshot for correct orientation
        ctx.translate(320, 0);
        ctx.scale(-1, 1);
        ctx.drawImage(faceVideo, 0, 0, 320, 240);
        const base64Img = faceCanvas.toDataURL('image/jpeg', 0.85);

        try { faceVideo.pause(); } catch(e) {}

        try {
            const res = await fetch('/api/beneficiaries/verify-face', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({
                    beneficiary_id: currentBeneficiary.beneficiary_id,
                    image_base64: base64Img
                })
            });

            const data = await res.json();
            if (!res.ok) {
                let msg = 'Face verification failed';
                if (data && data.detail) {
                    msg = Array.isArray(data.detail) ? data.detail[0].msg : data.detail;
                }
                throw new Error(msg);
            }

            // Stop camera ONLY after server response
            stopCamera();

            // Populate details & photo
            detPhoto.src = data.photo_url || base64Img;
            lastMatchedMember = data.matched_member || null;
            detName.textContent = lastMatchedMember
                ? `${currentBeneficiary.name} (${t('collectedBy')} ${lastMatchedMember})`
                : currentBeneficiary.name;
            detId.textContent = currentBeneficiary.beneficiary_id;

            const maxWithdrawable = Number(currentBeneficiary.withdrawable_now ?? currentBeneficiary.remaining_quantity ?? 0);
            detRemaining.textContent = maxWithdrawable.toFixed(2);

            if (qtyInput) {
                qtyInput.max = maxWithdrawable;
                qtyInput.value = maxWithdrawable.toFixed(2);
            }
            if (confirmDispenseBtn) {
                confirmDispenseBtn.disabled = false;
                confirmDispenseBtn.textContent = t('confirmBtn');
            }
            if (withdrawError) withdrawError.classList.add('hidden');

            showScreen(detailsScreen, 'details');
            speakText(getScreenVoiceCommand('details'));
            if (qtyInput) setTimeout(() => { qtyInput.focus(); qtyInput.select(); }, 50);

        } catch (err) {
            console.error("Biometric verification error:", err);
            stopCamera();
            speakText(t('errFaceMismatch'));
            alert(err.message || t('errFaceMismatch'));
            showScreen(verifyScreen, 'verification');
        }
    }

    // Manual Capture Fallback
    manualSnapBtn.addEventListener('click', () => {
        captureAndAuthenticateFace('livenessManualAuth');
    });

    // Face Auth Cancel Button
    faceCancelBtn.addEventListener('click', () => {
        stopCamera();
        showScreen(verifyScreen, 'verification');
        speakText(getScreenVoiceCommand('verification'));
    });

    // Built-In Touchscreen Keyboard Controller
    function bindVirtualKeyboard(containerId, targetInput, { numericOnly = false } = {}) {
        const container = document.getElementById(containerId);
        if (!container || !targetInput) return;

        container.querySelectorAll('.kbd-key[data-key]').forEach(btn => {
            btn.addEventListener('mousedown', (e) => e.preventDefault());
            btn.addEventListener('click', (e) => {
                e.preventDefault();
                const key = btn.getAttribute('data-key');
                const val = targetInput.value || '';
                if (key === 'CLEAR') {
                    targetInput.value = '';
                } else if (key === 'BACKSPACE') {
                    targetInput.value = val.slice(0, -1);
                } else if (key === '.' && numericOnly) {
                    if (!val.includes('.')) {
                        targetInput.value = (val === '' ? '0.' : `${val}.`);
                    }
                } else {
                    targetInput.value = `${val}${key}`;
                }
                targetInput.dispatchEvent(new Event('input', { bubbles: true }));
                targetInput.focus();
            });
        });
    }

    bindVirtualKeyboard('kiosk-alpha-kbd', idInput, { numericOnly: false });
    bindVirtualKeyboard('kiosk-num-kbd', qtyInput, { numericOnly: true });

    const qtyClearBtn = document.getElementById('qty-clear-btn');
    if (qtyClearBtn && qtyInput) {
        qtyClearBtn.addEventListener('click', () => {
            qtyInput.value = '';
            qtyInput.dispatchEvent(new Event('input', { bubbles: true }));
            qtyInput.focus();
        });
    }

    // Enter key listener on Beneficiary ID input
    idInput.addEventListener('keydown', (e) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            verifyBtn.click();
        }
    });

    verifyBtn.addEventListener('click', async () => {
        const id = idInput.value.trim();
        if(!id) {
            errorMsg.textContent = t('errEmptyId');
            errorMsg.classList.remove('hidden');
            speakText(t('errEmptyId'));
            return;
        }

        errorMsg.classList.add('hidden');
        showScreen(loadScreen, 'loading');

        try {
            const res = await fetch('/api/beneficiaries/verify', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ beneficiary_id: id })
            });

            let data;
            try {
                data = await res.json();
            } catch (e) {
                throw new Error("Invalid response from server.");
            }

            if(!res.ok) {
                let msg = t('errVerifyFailed');
                if (data && data.detail) {
                    msg = Array.isArray(data.detail) ? data.detail[0].msg : data.detail;
                }
                throw new Error(msg);
            }

            currentBeneficiary = data;
            lastMatchedMember = null;
            
            // Transition to Aadhaar Face Liveness Authentication
            faceBenInfo.innerHTML = `${t('faceBenPrefix')} <strong>${data.name}</strong> (${data.beneficiary_id})`;
            showScreen(faceAuthScreen, 'face');
            speakText(getScreenVoiceCommand('face'));
            startFaceAuthentication();

        } catch (err) {
            errorMsg.textContent = err.message;
            errorMsg.classList.remove('hidden');
            showScreen(verifyScreen, 'verification');
            speakText(currentLang === 'hi' ? t('errVerifyFailed') : err.message);
        }
    });

    if (qtyInput) {
        qtyInput.addEventListener('input', () => {
            if (withdrawError) withdrawError.classList.add('hidden');
        });
        qtyInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter') {
                e.preventDefault();
                if (confirmDispenseBtn) confirmDispenseBtn.click();
            }
        });
    }

    if (confirmDispenseBtn) {
        confirmDispenseBtn.addEventListener('click', () => {
            if (!currentBeneficiary) return;
            const maxWithdrawable = Number(currentBeneficiary.withdrawable_now ?? currentBeneficiary.remaining_quantity ?? 0);
            const qty = qtyInput ? parseFloat(qtyInput.value) : maxWithdrawable;
            if (isNaN(qty) || qty <= 0) {
                const msg = t('errInvalidQty');
                if (withdrawError) {
                    withdrawError.textContent = msg;
                    withdrawError.classList.remove('hidden');
                }
                speakText(msg);
                return;
            }
            if (qty > maxWithdrawable + 1e-6) {
                const msg = t('errMaxQuota', { max: maxWithdrawable.toFixed(2) });
                if (withdrawError) {
                    withdrawError.textContent = msg;
                    withdrawError.classList.remove('hidden');
                }
                speakText(msg);
                return;
            }
            confirmDispenseBtn.disabled = true;
            confirmDispenseBtn.textContent = t('startingBtn');
            startDispensing(currentBeneficiary.beneficiary_id, qty);
        });
    }

    if (detailsCancelBtn) {
        detailsCancelBtn.addEventListener('click', () => {
            showScreen(verifyScreen, 'verification');
            speakText(getScreenVoiceCommand('verification'));
        });
    }

    async function startDispensing(beneficiaryId, requestedQty = null) {
        try {
            const payloadBody = { beneficiary_id: beneficiaryId };
            if (requestedQty !== null && !isNaN(requestedQty)) {
                payloadBody.requested_quantity = requestedQty;
            }
            const res = await fetch('/api/dispense/start', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(payloadBody)
            });
            const data = await res.json();
            if(!res.ok) throw new Error(data.detail);

            currentJobId = data.job_id;
            lastDispenseTarget = Number(data.target_weight || 0);
            
            // Setup dispense screen
            dispUid.textContent = currentBeneficiary.beneficiary_id;
            dispUname.textContent = currentBeneficiary.name;
            dispTarget.textContent = data.target_weight.toFixed(2) + ' KG';
            dispRemaining.textContent = data.target_weight.toFixed(2) + ' KG';
            dispCurrent.textContent = '0.00 KG';
            dispProgress.style.width = '0%';
            dispPercentage.textContent = '0%';

            connectWebSocket();
            showScreen(dispenseScreen, 'dispensing');
            speakText(getScreenVoiceCommand('dispensing'));

        } catch(err) {
            if (confirmDispenseBtn) {
                confirmDispenseBtn.disabled = false;
                confirmDispenseBtn.textContent = t('confirmBtn');
            }
            alert("Error starting dispense: " + err.message);
            showScreen(verifyScreen, 'verification');
        }
    }

    function handleWeightUpdate(payload) {
        const { currentWeight, targetWeight, status } = payload;
        
        dispCurrent.textContent = currentWeight.toFixed(2) + ' KG';
        const rem = Math.max(0, targetWeight - currentWeight);
        dispRemaining.textContent = rem.toFixed(2) + ' KG';
        
        const pct = Math.min(100, Math.round((currentWeight / targetWeight) * 100));
        dispProgress.style.width = pct + '%';
        dispPercentage.textContent = pct + '%';

        if(status === 'COMPLETED') {
            if (pollInterval) {
                clearInterval(pollInterval);
                pollInterval = null;
            }
            setTimeout(() => {
                showCompletionScreen(payload);
            }, 1000);
        }
    }

    function showCompletionScreen(payload) {
        lastCompletionPayload = payload;
        compTarget.textContent = payload.targetWeight.toFixed(2) + ' KG';
        compActual.textContent = payload.currentWeight.toFixed(2) + ' KG';
        if (compRemaining && currentBeneficiary) {
            const remAfter = Math.max(0, Number(currentBeneficiary.remaining_quantity || 0) - payload.currentWeight);
            compRemaining.textContent = remAfter.toFixed(2) + ' KG';
        }
        compTxid.textContent = payload.jobId;
        compUid.textContent = payload.beneficiaryId;
        compDatetime.textContent = new Date().toLocaleString('en-IN', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true }).toUpperCase();

        showScreen(completeScreen, 'completion');
        speakText(getScreenVoiceCommand('completion'));
        if(ws) ws.close();
    }

    resetBtn.addEventListener('click', async () => {
        try {
            await fetch('/api/dispense/reset', { method: 'POST' });
        } catch(e) {}

        idInput.value = '';
        errorMsg.classList.add('hidden');
        currentBeneficiary = null;
        currentJobId = null;
        lastMatchedMember = null;
        lastDispenseTarget = null;
        lastCompletionPayload = null;
        showScreen(verifyScreen, 'verification');
        speakText(getScreenVoiceCommand('verification'));
    });

    // Startup Boot Splash Sequence -> reveal Kiosk dashboard after animation (~2.45s)
    const bootSplash = document.getElementById('kiosk-boot-splash');
    if (bootSplash) {
        setTimeout(() => {
            bootSplash.classList.add('boot-exit');
            setTimeout(() => {
                bootSplash.style.display = 'none';
            }, 520);
        }, 2450);
    }
});
