/**
 * ResumeRadar — Frontend Application
 * Handles form interaction, API calls, results rendering,
 * and report generation (copy, download, email).
 */

// Sanitize AI text — strip JSON/markdown artifacts that may leak through
function sanitizeAIText(text) {
    if (!text) return '';
    if (text.includes('```') || text.includes('"summary"') || text.trim().startsWith('{')) {
        text = text.replace(/```json/g, '').replace(/```/g, '').replace(/[{}]/g, '')
            .replace(/"summary"\s*:/g, '').replace(/"strengths"\s*:/g, '')
            .replace(/"critical_improvements"\s*:/g, '').replace(/"quick_wins"\s*:/g, '')
            .replace(/"keyword_suggestions"\s*:/g, '').replace(/"rewrite_suggestions"\s*:/g, '')
            .trim().replace(/^"|"$/g, '').trim();
    }
    return text;
}

// Escape HTML before interpolating ANY AI- or user-derived string into
// innerHTML. AI output is steered by the pasted job description, so a
// poisoned JD can prompt-inject markup into suggestions (XSS otherwise).
function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text == null ? '' : String(text);
    return div.innerHTML;
}

document.addEventListener('DOMContentLoaded', () => {
    // ============================================================
    // FUNNEL ANALYTICS (fire-and-forget via sendBeacon)
    // ============================================================
    let journeyId = '';
    try {
        journeyId = sessionStorage.getItem('resumeradar_journey_id') || crypto.randomUUID();
        sessionStorage.setItem('resumeradar_journey_id', journeyId);
    } catch (e) { /* analytics must never block scanning */ }
    function trackEvent(eventName) {
        try {
            var blob = new Blob([JSON.stringify({ event: eventName, journey_id: journeyId })], { type: 'application/json' });
            navigator.sendBeacon('/api/event', blob);
        } catch (e) { /* best-effort */ }
    }
    window._rr_trackEvent = trackEvent;
    try {
        if (!sessionStorage.getItem('resumeradar_visit_recorded')) {
            if (localStorage.getItem('resumeradar_visited')) trackEvent('repeat_visit');
            localStorage.setItem('resumeradar_visited', '1');
            sessionStorage.setItem('resumeradar_visit_recorded', '1');
        }
    } catch (e) { /* optional local repeat-use signal, no persistent server identity */ }
    let activeJobKey = '';


    // Per-scan event deduplication
    let currentScanId = null;
    const firedEvents = new Set();

    function trackOncePerScan(eventName) {
        if (!currentScanId) { trackEvent(eventName); return; }
        const key = currentScanId + ':' + eventName;
        if (firedEvents.has(key)) return;
        firedEvents.add(key);
        trackEvent(eventName);
    }

    // ============================================================
    // SUBSCRIBER STATE — localStorage (persists across sessions)
    // ============================================================
    // Any use of storage throws when the browser blocks site data. An error out
    // here would stop the whole script, so each one is caught (#139).
    function markSubscribed() {
        try {
            localStorage.setItem('resumeradar_subscribed', 'true');
            sessionStorage.removeItem('resumeradar_subscribed');
        } catch (e) { /* not remembered; signing up still works */ }
    }

    function isSubscribed() {
        try {
            return localStorage.getItem('resumeradar_subscribed') === 'true';
        } catch (e) {
            return false;
        }
    }

    // One-time migration from sessionStorage to localStorage
    try {
        if (sessionStorage.getItem('resumeradar_subscribed') === 'true') markSubscribed();
    } catch (e) { /* storage blocked: nothing to move */ }

    function gateSkipped() {
        try {
            return sessionStorage.getItem('resumeradar_gate_skipped') === '1';
        } catch (e) {
            return false;
        }
    }


    // ============================================================
    // DOM ELEMENTS
    // ============================================================
    const scanForm = document.getElementById('scanForm');
    const scanBtn = document.getElementById('scanBtn');
    const scanProgress = document.getElementById('scanProgress');
    const errorMessage = document.getElementById('errorMessage');
    const uploadError = document.getElementById('uploadError');
    const resultsSection = document.getElementById('results');
    const scanAgainBtn = document.getElementById('scanAgainBtn');

    // File upload elements
    const dropZone = document.getElementById('dropZone');
    const resumeFile = document.getElementById('resumeFile');
    const fileSelected = document.getElementById('fileSelected');
    const fileName = document.getElementById('fileName');
    const removeFileBtn = document.getElementById('removeFile');

    // Tab elements
    const tabBtns = document.querySelectorAll('.tab-btn');
    const tabContents = document.querySelectorAll('.tab-content');

    // Report action buttons
    const copyReportBtn = document.getElementById('copyReportBtn');
    const downloadReportBtn = document.getElementById('downloadReportBtn');
    const emailReportBtn = document.getElementById('emailReportBtn');

    // Email modal
    const emailModal = document.getElementById('emailModal');
    const closeModalBtn = document.getElementById('closeModal');
    const cancelModalBtn = document.getElementById('cancelModal');
    const sendEmailBtn = document.getElementById('sendEmailBtn');
    const emailInput = document.getElementById('emailInput');
    const emailFormStep = document.getElementById('emailFormStep');
    const emailWaitStep = document.getElementById('emailWaitStep');
    const emailWaitText = document.getElementById('emailWaitText');
    const emailWaitActions = document.getElementById('emailWaitActions');

    // Store the last scan data for report generation
    let lastScanData = null;
    let lastJobText = ''; // the job description the report on screen is about
    let showingExample = false;
    let comparisonBaseline = null;
    let rescanningSameCv = false; // from "Rescan my updated CV" until the next report
    // Job description segments for "View in job description". Kept apart from
    // lastScanData so the job text is never posted back with a report request.
    let lastJobView = [];
    let jobTermIndex = ResumeRadarScan.jobTermIndex([]);
    // Keep the optional newsletter after the complete report and free rescan action.
    resultsSection.appendChild(document.getElementById('inlineGateCard'));

    // Show a recognised term the way people write it (CDN, not cdn). The
    // server sends the display names with each scan; matching stays lower-case.
    function kw(term) {
        const names = (lastScanData && lastScanData.keyword_display) || {};
        return Object.prototype.hasOwnProperty.call(names, term) ? names[term] : term;
    }

    // ============================================================
    // SOCIAL PROOF COUNTER
    // ============================================================
    const socialProof = document.getElementById('socialProof');
    const scanCountEl = document.getElementById('scanCount');

    function scanCountText(count) {
        return `${count.toLocaleString('en-GB')} scans so far`;
    }

    // Used on first load and again after each scan, so the banner keeps its words.
    async function refreshScanCount() {
        if (!socialProof || !scanCountEl) return;
        try {
            const resp = await fetch('/api/scan-count');
            const data = await resp.json();
            const count = data.count || 0;
            const velocity = data.velocity || 0;
            if (count < 10) return;
            scanCountEl.textContent = scanCountText(count);

            // Show velocity badge when traffic is active
            const velocityEl = document.getElementById('scanVelocity');
            if (velocity >= 5 && velocityEl) {
                velocityEl.textContent = `${velocity} scans this hour`;
                velocityEl.style.display = 'inline';
            }

            socialProof.style.display = 'block';
        } catch (e) {
            // Silently fail — social proof is non-critical
        }
    }
    refreshScanCount();

    // ============================================================
    // INLINE GATE HANDLERS
    // ============================================================
    const inlineGateForm = document.getElementById('inlineGateForm');

    if (inlineGateForm) {
        inlineGateForm.addEventListener('submit', async (e) => {
            e.preventDefault();
            // Not the disabled property: that would drop keyboard focus from the button.
            const submitBtn = inlineGateForm.querySelector('.inline-gate-btn');
            if (submitBtn.getAttribute('aria-disabled') === 'true') return; // one sign-up at a time

            const firstName = document.getElementById('inlineGateFirstName').value.trim();
            const email = document.getElementById('inlineGateEmail').value.trim();

            if (!firstName) {
                document.getElementById('inlineGateFirstName').style.borderColor = 'var(--danger)';
                document.getElementById('inlineGateFirstName').focus();
                return;
            }
            if (!email || !email.includes('@')) {
                document.getElementById('inlineGateEmail').style.borderColor = 'var(--danger)';
                document.getElementById('inlineGateEmail').focus();
                return;
            }

            // Reset borders
            document.getElementById('inlineGateFirstName').style.borderColor = '';
            document.getElementById('inlineGateEmail').style.borderColor = '';

            const btnText = submitBtn.querySelector('.gate-btn-text');
            const btnLoading = submitBtn.querySelector('.gate-btn-loading');
            const signUpError = document.getElementById('inlineGateError');
            const skipBtn = document.getElementById('inlineGateSkip');
            signUpError.textContent = '';
            btnText.style.display = 'none';
            btnLoading.style.display = 'inline';
            submitBtn.setAttribute('aria-disabled', 'true');
            skipBtn.disabled = true; // or the card could go before a failure is said
            // The button's new name is not read out, and the wait can be about 7 seconds.
            announce(document.getElementById('toastLive'), 'Subscribing...');

            let failure = '';
            let accepted = false;
            try {
                const incomingUtm = new URLSearchParams(window.location.search).get('utm_source') || 'resumeradar';
                const response = await fetch('/api/subscribe', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ email, first_name: firstName, utm_source: incomingUtm }),
                });

                const result = await response.json();
                // The server answers only once Beehiiv has (#159), and records subscribe_completed.
                if (!response.ok || result.success !== true) {
                    failure = result.error;
                    throw new Error(failure || 'Unexpected reply');
                }
                markSubscribed();
                // The same words for a new address and one already on the list.
                showToast('Sign-up received. If you’re new to Shola’s Tech Notes, check your inbox for an email.');
                accepted = true;
            } catch (err) {
                console.error('Inline gate signup error:', err);
                announce(document.getElementById('toastLive'), '');
                const message = failure || 'We could not confirm your sign-up. Please try again in a few minutes.';
                signUpError.textContent = message;
                // Not in sight: scrolled away, back at the form, or under the bar on phones.
                const box = signUpError.getBoundingClientRect();
                const inSight = [box.top + 2, box.bottom - 2].every(
                    (y) => document.elementFromPoint(box.left + box.width / 2, y) === signUpError);
                if (!inSight) showToast(message, true);
            } finally {
                skipBtn.disabled = false;
                btnText.style.display = 'inline';
                btnLoading.style.display = 'none';
                submitBtn.removeAttribute('aria-disabled');
            }
            if (accepted && lastScanData) renderDeepResults(lastScanData);
        });
    }

    // Skip-for-now: session-only unlock, deliberately low-key styling.
    // History: removed in 14b9ef1 (Mar 12, gate-primary funnel decision);
    // owner reinstated it 26 Aug 2026 — "there, but not prominent".
    const inlineGateSkip = document.getElementById('inlineGateSkip');
    if (inlineGateSkip) {
        inlineGateSkip.addEventListener('click', () => {
            try {
                sessionStorage.setItem('resumeradar_gate_skipped', '1');
            } catch (e) { /* private mode — unlock still works this render */ }
            trackOncePerScan('gate_skipped');
            if (lastScanData) renderDeepResults(lastScanData);
        });
    }

    // ============================================================
    // COLLAPSIBLE SECTIONS (deep results)
    // ============================================================
    document.addEventListener('click', (e) => {
        const toggle = e.target.closest('.card-header-toggle');
        if (!toggle) return;

        const targetId = toggle.dataset.target;
        const section = toggle.dataset.section;
        const content = document.getElementById(targetId);
        const icon = toggle.querySelector('.toggle-icon');
        if (!content) return;

        const isHidden = content.style.display === 'none';
        content.style.display = isHidden ? 'block' : 'none';
        if (icon) icon.textContent = isHidden ? '−' : '+';
        toggle.setAttribute('aria-expanded', isHidden ? 'true' : 'false');

        // Fire section expand event (once per scan)
        if (isHidden && section) {
            trackOncePerScan('section_expanded_' + section);
        }
    });

    // ============================================================
    // MOBILE STICKY CTA (visible when results are in viewport)
    // ============================================================
    const stickyCta = document.getElementById('stickyCta');
    if (stickyCta && resultsSection && window.IntersectionObserver) {
        // Show the bar only after the reader has scrolled past the score and the
        // improvement cards, so it never covers a report they have not read yet.
        let resultsInView = false;
        function updateStickyCta() {
            const deep = document.getElementById('deepResults');
            const passedImprovements = !!deep && deep.offsetParent !== null && deep.getBoundingClientRect().top < 0;
            stickyCta.style.display = resultsInView && passedImprovements ? 'block' : 'none';
        }
        const stickyObserver = new IntersectionObserver((entries) => {
            entries.forEach(entry => { resultsInView = entry.isIntersecting; });
            updateStickyCta();
        }, { threshold: 0 });
        stickyObserver.observe(resultsSection);
        window.addEventListener('scroll', updateStickyCta, { passive: true });

        // Track sticky CTA click
        stickyCta.querySelector('button').addEventListener('click', () => {
            trackOncePerScan('sticky_cta_clicked');
        });
    }

    // ============================================================
    // JUMP MENU (results) + in-page links to folded sections
    // ============================================================
    function openSection(el) {
        // Unfold a collapsed card, or a <details>, before scrolling to it.
        if (!el) return;
        if (el.tagName === 'DETAILS') { el.open = true; return; }
        const toggle = el.querySelector('.card-header-toggle');
        const content = toggle && document.getElementById(toggle.dataset.target);
        if (content && content.style.display === 'none') toggle.click();
    }

    function jumpTarget(link) {
        const target = document.querySelector(link.getAttribute('href'));
        return target && target.offsetParent !== null ? target : null;
    }

    function updateJumpMenu() {
        document.querySelectorAll('#resultsJump a').forEach(link => { link.hidden = !jumpTarget(link); });
    }

    document.addEventListener('click', (e) => {
        const link = e.target.closest('#resultsJump a, a[href="#privacy"]');
        if (!link) return;
        const target = link.closest('#resultsJump') ? jumpTarget(link) : document.querySelector(link.getAttribute('href'));
        if (!target) return;
        e.preventDefault();
        openSection(target);
        target.scrollIntoView({ behavior: 'smooth', block: 'start' });
    });

    // ============================================================
    // TAB SWITCHING
    // ============================================================
    tabBtns.forEach(btn => {
        btn.addEventListener('click', () => {
            const targetTab = btn.dataset.tab;

            tabBtns.forEach(b => b.classList.remove('active'));
            tabContents.forEach(c => c.classList.remove('active'));

            btn.classList.add('active');
            document.getElementById(`tab-${targetTab}`).classList.add('active');
            uploadError.hidden = true; // an old file error no longer applies
        });
    });

    // ============================================================
    // FILE UPLOAD HANDLING
    // ============================================================

    // Click to upload
    dropZone.addEventListener('click', () => resumeFile.click());

    // Drag and drop
    dropZone.addEventListener('dragover', (e) => {
        e.preventDefault();
        dropZone.classList.add('dragover');
    });

    dropZone.addEventListener('dragleave', () => {
        dropZone.classList.remove('dragover');
    });

    dropZone.addEventListener('drop', (e) => {
        e.preventDefault();
        dropZone.classList.remove('dragover');
        const files = e.dataTransfer.files;
        if (files.length > 0) {
            handleFileSelect(files[0]);
        }
    });

    // File input change
    resumeFile.addEventListener('change', (e) => {
        if (e.target.files.length > 0) {
            handleFileSelect(e.target.files[0]);
        }
    });

    // Remove file
    removeFileBtn.addEventListener('click', () => {
        resumeFile.value = '';
        fileSelected.style.display = 'none';
        dropZone.style.display = 'block';
        uploadError.hidden = true; // it was about the file just removed
        dropZone.focus();
    });

    function handleFileSelect(file) {
        const allowedTypes = [
            'application/pdf',
            'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
        ];
        const allowedExtensions = ['.pdf', '.docx'];
        const ext = '.' + file.name.split('.').pop().toLowerCase();

        if (!allowedTypes.includes(file.type) && !allowedExtensions.includes(ext)) {
            resumeFile.value = ''; // or the Scan button would still send it
            showUploadError("That file isn't a PDF or DOCX. Please choose one of those or paste your CV text.");
            return;
        }

        if (file.size > 5 * 1024 * 1024) {
            resumeFile.value = '';
            showUploadError('Your CV is too large. Please choose a file under 5MB or paste your CV text.');
            return;
        }

        // Transfer file to the input
        const dataTransfer = new DataTransfer();
        dataTransfer.items.add(file);
        resumeFile.files = dataTransfer.files;

        // Show file selected UI
        fileName.textContent = file.name;
        fileSelected.style.display = 'flex';
        dropZone.style.display = 'none';
        hideError();
    }

    // Browsers can't send a file that was edited, moved or deleted after it was
    // chosen. Chromium fails the request as if there were no connection, and
    // Firefox sends a broken one. Reading the whole file first finds out, and
    // the copy it read is what gets sent.
    function readCV(file, signal) {
        return new Promise((resolve, reject) => {
            const reader = new FileReader();
            reader.onload = () => resolve(new Blob([reader.result], { type: file.type }));
            // Offline, a file kept in the cloud can't be read either, so that is a connection problem.
            reader.onerror = () => reject(new Error(navigator.onLine === false ? 'offline' : 'file unreadable'));
            reader.onabort = () => reject(new DOMException('Too slow', 'AbortError'));
            signal.addEventListener('abort', () => reader.abort());
            reader.readAsArrayBuffer(file);
        });
    }

    // ============================================================
    // FORM SUBMISSION
    // ============================================================
    scanForm.addEventListener('submit', async (e) => {
        e.preventDefault();
        hideError();

        // Validate inputs
        const jobDescription = document.getElementById('jobDescription').value.trim();
        const resumeText = document.getElementById('resumeText').value.trim();
        const hasFile = resumeFile.files.length > 0;
        const activeTab = document.querySelector('.tab-btn.active').dataset.tab;

        if (!jobDescription) {
            showError('Please paste a job description.', document.getElementById('jobDescription'));
            return;
        }

        if (activeTab === 'upload' && !hasFile) {
            showUploadError('Please upload your CV, or switch to the "Paste text" tab.', dropZone);
            return;
        }

        if (activeTab === 'paste' && !resumeText) {
            showError('Please paste your CV text.', document.getElementById('resumeText'));
            return;
        }

        if (activeTab === 'upload') await runScan(jobDescription, 'resume_file', resumeFile.files[0]);
        else await runScan(jobDescription, 'resume_text', resumeText);
    });

    // cvField is 'resume_file' or 'resume_text', the names /api/scan expects.
    async function runScan(jobDescription, cvField, cv, isExample = false) {
        // Reset per-scan events
        firedEvents.clear();
        trackEvent('scan_started');

        // Show loading state. The last report goes first, so a failed scan leaves none of it on screen.
        resultsSection.style.display = 'none';
        setLoading(true);

        let answered = false; // the server replied, so a fault after that is not the visitor's connection
        try {
            const formData = new FormData();
            formData.append('job_description', jobDescription);
            formData.append('journey_id', journeyId);
            // The example is not someone's CV, so it stays out of the public scan count.
            if (isExample) formData.append('example', '1');

            const sentFile = cvField === 'resume_file' ? cv : null;
            if (!sentFile) formData.append(cvField, cv);

            const controller = new AbortController();
            const timeoutId = setTimeout(() => controller.abort(), 60000);

            let response;
            try {
                if (sentFile) formData.append('resume_file', await readCV(sentFile, controller.signal), sentFile.name);
                response = await fetch('/api/scan', {
                    method: 'POST',
                    body: formData,
                    signal: controller.signal,
                });
            } catch (err) {
                clearTimeout(timeoutId);
                if (err.name === 'AbortError') {
                    trackEvent('scan_failed');
                    setLoading(false); // bring the form back first, so the error is not pushed off screen
                    showError('The scan is taking longer than usual. Please try again in a moment. Your text is still here.');
                    return;
                }
                if (err.message === 'file unreadable') {
                    trackEvent('scan_failed');
                    // The same file can't work a second time.
                    if (resumeFile.files[0] === sentFile) removeFileBtn.click();
                    setLoading(false);
                    showUploadError('Your CV file could not be read. It may have been changed, moved or deleted. Please choose it again or paste your CV text.', dropZone);
                    return;
                }
                throw err;
            }
            clearTimeout(timeoutId);
            answered = true;

            const data = await response.json();

            if (!response.ok || data.error) {
                trackEvent('scan_failed');
                setLoading(false);
                const message = data.error || 'Something went wrong. Please try again.';
                if (data.bad_file) showUploadError(message, removeFileBtn);
                else showError(message);
                return;
            }

            // Store data for report generation
            lastJobView = data.job_description_view || [];
            delete data.job_description_view;
            lastScanData = data;
            ageMissedError();
            lastJobText = jobDescription;
            setExample(isExample);
            document.dispatchEvent(new CustomEvent('rr:new-scan')); // before drawing, which can fail part-way
            try { activeJobKey = await ResumeRadarScan.jobKey(jobDescription); } catch (e) { activeJobKey = ''; }

            // Set scan ID for event deduplication
            currentScanId = data.scan_id || data.request_id || String(Date.now());

            // Update social proof counter after successful scan (not awaited: non-critical)
            refreshScanCount();

            // Every scan includes the complete free report; signup is optional.
            try {
                renderResults(data);
            } catch (err) {
                // Not a connection fault: the scan came back, but the page could not draw it.
                console.error('Scan error:', err);
                trackEvent('scan_failed');
                resultsSection.style.display = 'none';
                setLoading(false);
                showError('Your scan finished, but this page could not show the report. Please try again. Your text is still here.');
            }

        } catch (err) {
            console.error('Scan error:', err);
            trackEvent('scan_failed');
            setLoading(false);
            showError(answered
                ? 'The scan could not be finished. Please try again in a moment. Your text is still here.'
                : 'We could not reach ResumeRadar. Check your connection and try again. Your text is still here.');
        } finally {
            setLoading(false);
        }
    }

    // Scan Again button — clear everything so user starts fresh
    scanAgainBtn.addEventListener('click', () => {
        comparisonBaseline = null;
        rescanningSameCv = false;
        document.getElementById('rescanHint').hidden = true;
        resultsSection.style.display = 'none';

        // Clear form fields
        const resumeTextarea = document.getElementById('resumeText');
        const jobTextarea = document.getElementById('jobDescription');
        if (resumeTextarea) resumeTextarea.value = '';
        if (jobTextarea) jobTextarea.value = '';

        // Clear file upload
        if (resumeFile) resumeFile.value = '';
        if (fileSelected) fileSelected.style.display = 'none';
        if (dropZone) dropZone.style.display = 'block';

        // Switch back to Upload tab
        const uploadTabBtn = document.querySelector('.tab-btn[data-tab="upload"]');
        if (uploadTabBtn) {
            tabBtns.forEach(b => b.classList.remove('active'));
            tabContents.forEach(c => c.classList.remove('active'));
            uploadTabBtn.classList.add('active');
            document.getElementById('tab-upload').classList.add('active');
        }

        hideError();
        window.scrollTo({ top: 0, behavior: 'smooth' });
    });

    function scanSnapshot(data) {
        return {score: data.match_score, jobKey: activeJobKey, scoreVersion: data.score_version || '2',
            matchedKeywords: Object.values(data.matched_keywords || {}).flat()};
    }

    // Labels the example report, and changes or hides what only makes sense for the
    // visitor's own CV (the rest is hidden by .is-example in style.css).
    function setExample(on) {
        showingExample = on;
        resultsSection.classList.toggle('is-example', on);
        document.getElementById('exampleNote').hidden = !on;
        document.getElementById('scoreHeadingText').textContent = on ? 'Example keyword coverage' : 'Your keyword coverage';
        document.getElementById('stickyRescanBtn').textContent = on ? 'Scan my CV' : 'Rescan my updated CV for free';
    }

    function showForm() {
        resultsSection.style.display = 'none';
        hideError();
        document.getElementById('scanForm').scrollIntoView({behavior:'smooth', block:'start'});
        const target = document.querySelector('.tab-btn.active');
        if (target) target.focus({preventScroll:true});
    }
    document.getElementById('exampleScanBtn').addEventListener('click', showForm);

    function rescanUpdatedCV() {
        if (showingExample) { showForm(); return; }
        if (lastScanData) comparisonBaseline = scanSnapshot(lastScanData);
        rescanningSameCv = true;
        // Keep the target job and pasted text available for editing; replace an uploaded file.
        if (resumeFile) resumeFile.value = '';
        if (fileSelected) fileSelected.style.display = 'none';
        if (dropZone) dropZone.style.display = 'block';
        document.getElementById('rescanHint').hidden = false;
        showForm();
    }
    document.getElementById('rescanUpdatedBtn').addEventListener('click', rescanUpdatedCV);
    document.getElementById('stickyRescanBtn').addEventListener('click', rescanUpdatedCV);

    // ============================================================
    // EXAMPLE REPORT: scans a sample CV and job
    // ============================================================
    const demoScanBtn = document.getElementById('demoScanBtn');

    const DEMO_RESUME = `JAMIE SMITH
London, UK | jamie.smith@example.com | +44 7700 900123 | linkedin.com/in/jamiesmith-demo

PROFESSIONAL SUMMARY
Software Engineer with 4 years of experience building web applications and APIs for growing product teams. Skilled in Python, Django and React, with a focus on clean code, automated testing and fast, reliable releases.

EXPERIENCE

Software Engineer | TechStream Solutions | Jan 2022 - Present
- Built and maintained a Django and PostgreSQL booking platform used by 40,000 customers a month
- Designed REST APIs consumed by web and mobile apps, cutting page load time by 35%
- Set up CI/CD pipelines with GitHub Actions, reducing release time from a day to 20 minutes
- Introduced pytest and unit testing standards, raising test coverage from 30% to 85%
- Moved background jobs to Redis queues, removing timeouts at peak traffic
- Added monitoring and alerting that cut the time to spot incidents by half

Junior Developer | DataFlow Inc | Jun 2020 - Dec 2021
- Built React components and JavaScript features for a customer dashboard
- Wrote SQL reports and Python scripts that saved the support team 15 hours a week
- Packaged services with Docker so new developers could set up in under an hour
- Took part in code reviews and Agile sprint planning

EDUCATION
BSc Computer Science | University of Manchester | 2020

SKILLS
Python, Django, Flask, JavaScript, React, HTML, CSS
PostgreSQL, SQL, Redis, REST, Docker, Git, GitHub Actions, Linux
CI/CD, pytest, unit testing, Agile, Scrum`;

    const DEMO_JOB = `Senior Software Engineer

About the Role
We are looking for a Senior Software Engineer to join our Product team and help us build features our customers love. You will design, build and run the web services and interfaces behind our booking platform.

Responsibilities
- Build new features across our Python back end and TypeScript front end
- Design and maintain REST and GraphQL APIs used by our web and mobile apps
- Write well-tested code and keep our CI/CD pipelines fast and reliable
- Run services in Docker and Kubernetes and improve how we deploy them
- Monitor performance and fix issues before customers notice them
- Work closely with product managers and designers to shape new features
- Review code, mentor junior engineers and help set engineering standards

Requirements
- 5+ years of experience in software engineering
- Strong Python skills with a web framework (Django, FastAPI or Flask)
- Commercial experience with TypeScript and React
- Solid knowledge of PostgreSQL and SQL
- Experience with Docker and Kubernetes
- Experience building and running microservices
- Experience designing GraphQL or REST APIs
- Experience with CI/CD tools (GitHub Actions, Jenkins or CircleCI)
- Knowledge of monitoring tools (Prometheus, Grafana or similar)
- Excellent communication and collaboration skills
- Problem-solving mindset with attention to detail

Nice to Have
- Experience with Kafka or other event streaming tools
- Knowledge of OAuth and web security best practices
- Understanding of GDPR and handling personal data
- Experience with Elasticsearch
- Familiarity with Terraform`;

    if (demoScanBtn) {
        demoScanBtn.addEventListener('click', () => {
            if (scanBtn.disabled) return;
            hideError();
            trackEvent('demo_scan');
            // The form is left alone, so the visitor keeps any text or file already in it.
            runScan(DEMO_JOB, 'resume_text', DEMO_RESUME, true);
        });
    }

    // ============================================================
    // REPORT GENERATION
    // ============================================================

    /**
     * Generate a clean, readable text report from the scan data.
     */
    function generateTextReport(data) {
        const ai = data.ai_suggestions || {};
        const ats = data.ats_formatting || {};
        const now = ResumeRadarScan.dateTimeText(new Date());

        let report = [];

        report.push('═══════════════════════════════════════════');
        report.push('  RESUMERADAR: ATS SCAN REPORT');
        report.push('  Make your experience clear.');
        report.push('═══════════════════════════════════════════');
        report.push(`  Generated: ${now}`);
        report.push('');

        // Score
        report.push('───────────────────────────────────────────');
        report.push(`  JOB-DESCRIPTION MATCH ESTIMATE: ${ResumeRadarScan.scoreText(data.match_score)}`);
        report.push('───────────────────────────────────────────');
        report.push(`  Keywords Matched: ${data.total_matched}`);
        report.push(`  Keywords Missing: ${data.total_missing}`);
        report.push(`  Total Job Keywords: ${data.total_job_keywords}`);
        report.push('');

        // AI Summary
        if (ai.summary) {
            report.push('SUMMARY');
            report.push(sanitizeAIText(ai.summary));
            report.push('');
        }
        if (ai.partial_note) report.push(ai.partial_note, '');

        // Category Breakdown
        report.push('───────────────────────────────────────────');
        report.push('  CATEGORY BREAKDOWN');
        report.push('───────────────────────────────────────────');
        const catLabels = {
            technical_skills: 'Technical Skills',
            soft_skills: 'Soft Skills',
            certifications: 'Certifications',
            education: 'Education',
            action_verbs: 'Action Verbs',
        };
        for (const [key, info] of Object.entries(data.category_scores || {})) {
            if (info.total >= MIN_TERMS_FOR_CATEGORY_SCORE) {
                report.push(`  ${catLabels[key] || key}: ${ResumeRadarScan.categoryCount(key, info)}`);
            }
        }
        report.push('');

        // Missing Keywords
        const missingEntries = Object.entries(data.missing_keywords || {}).filter(([, v]) => v && v.length > 0);
        if (missingEntries.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  KEYWORDS NOT FOUND IN YOUR CV');
            report.push('  (Already have these? Add them. Don\'t? Consider learning them.)');
            report.push('───────────────────────────────────────────');
            for (const [cat, words] of missingEntries) {
                report.push(`  ${catLabels[cat] || cat}: ${words.map(kw).join(', ')}`);
            }
            report.push('');
        }

        // Matched Keywords
        const matchedEntries = Object.entries(data.matched_keywords || {}).filter(([, v]) => v && v.length > 0);
        if (matchedEntries.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  MATCHED KEYWORDS');
            report.push('───────────────────────────────────────────');
            for (const [cat, words] of matchedEntries) {
                report.push(`  ${catLabels[cat] || cat}: ${words.map(kw).join(', ')}`);
            }
            report.push('');
        }

        // Strengths
        if (ai.strengths && ai.strengths.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  YOUR STRENGTHS');
            report.push('───────────────────────────────────────────');
            ai.strengths.forEach(s => report.push(`  + ${s}`));
            report.push('');
        }

        // Key Improvements
        if (ai.critical_improvements && ai.critical_improvements.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  KEY IMPROVEMENTS');
            report.push('───────────────────────────────────────────');
            ai.critical_improvements.forEach(item => {
                report.push(`  [${(item.priority || 'medium').toUpperCase()}] ${item.section}: ${item.issue}`);
                report.push(`    ${item.suggestion}`);
                report.push('');
            });
        }

        // Keyword Suggestions
        if (ai.keyword_suggestions && ai.keyword_suggestions.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  HOW TO ADD MISSING KEYWORDS');
            report.push('───────────────────────────────────────────');
            ai.keyword_suggestions.forEach(item => {
                report.push(`  "${item.keyword}": add to ${item.where_to_add}`);
                report.push(`    ${item.how_to_add}`);
                report.push('');
            });
        }

        // Quick Wins
        if (ai.quick_wins && ai.quick_wins.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  QUICK WINS');
            report.push('───────────────────────────────────────────');
            ai.quick_wins.forEach(w => report.push(`  * ${w}`));
            report.push('');
        }

        // ATS Formatting
        if (ats.issues && ats.issues.length > 0) {
            report.push('───────────────────────────────────────────');
            report.push('  ATS FORMATTING ISSUES');
            report.push('───────────────────────────────────────────');
            ats.issues.forEach(issue => {
                const icons = { critical: '[!!]', warning: '[!]', info: '[i]' };
                report.push(`  ${icons[issue.type] || '[i]'} ${issue.message}`);
                report.push(`    ${issue.detail}`);
            });
            report.push('');
        }

        report.push('═══════════════════════════════════════════');
        report.push('  Report by ResumeRadar');
        report.push('  Built by Olushola Oladipupo');
        report.push('  https://www.linkedin.com/in/olushola-oladipupo/');
        report.push('  Check your own CV free at');
        report.push('  https://resumeradar.sholastechnotes.com');
        report.push('═══════════════════════════════════════════');

        return report.join('\n');
    }

    // ============================================================
    // COPY REPORT
    // ============================================================
    copyReportBtn.addEventListener('click', async () => {
        if (!lastScanData) return;

        const reportText = generateTextReport(lastScanData);

        if (await ResumeRadarScan.copyText(reportText)) showToast('Report copied to clipboard!');
        else showToast('Could not copy the report. Use Download report instead.', true);
    });

    // ============================================================
    // DOWNLOAD REPORT (PDF)
    // ============================================================
    downloadReportBtn.addEventListener('click', async () => {
        if (!lastScanData) return;

        const scan = lastScanData; // a new scan can finish while this waits
        showToast('Generating PDF...', 'progress');
        downloadReportBtn.disabled = true;

        try {
            const response = await fetch('/api/download-report', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(ResumeRadarScan.reportPayload(scan)),
            });

            if (!response.ok) {
                // A 403 means the signed result is too old or was changed;
                // the server says what to do, so show its message.
                let serverError = '';
                try { serverError = (await response.json()).error || ''; } catch (e) { /* not JSON */ }
                const failure = new Error('PDF generation failed');
                failure.serverError = serverError;
                throw failure;
            }

            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const date = new Date().toISOString().split('T')[0];
            a.download = `ResumeRadar_Report_${date}.pdf`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);

            showToast('PDF report downloaded!');
        } catch (err) {
            console.error('PDF download error:', err);
            showToast(err.serverError
                ? err.serverError + ' Downloading a text version for now.'
                : 'Failed to generate PDF. Downloading text version...', true);

            // Fallback to text download
            const reportText = generateTextReport(scan);
            const blob = new Blob([reportText], { type: 'text/plain;charset=utf-8' });
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            const date = new Date().toISOString().split('T')[0];
            a.download = `ResumeRadar_Report_${date}.txt`;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);
        } finally {
            downloadReportBtn.disabled = false;
        }
    });

    // ============================================================
    // EMAIL REPORT (via mailto)
    // ============================================================
    let modalReturnFocus = null;
    function openEmailModal() {
        modalReturnFocus = document.activeElement;
        emailModal.style.display = 'flex';
        fitModalToViewport();
        clearToast();
        if (reportsGoingOut) {
            // A blank form here could send the same report a second time.
            showEmailStep('wait');
            return;
        }
        if (sendEmailBtn.disabled) {
            // The last press of Send is still being answered: keep its address in the form.
            showEmailStep('form');
            emailInput.focus();
            return;
        }
        const wait = emailConfirmWait || unconfirmedWaits[unconfirmedWaits.length - 1];
        // A second try for the newest report was refused, while the first one's link may still
        // work: say why it was refused, which the wait's words don't.
        const refused = wait && wait.unconfirmed && missedSendError && missedSendError.scan === wait.scan
            && missedSendError.msg !== EMAIL_UNCONFIRMED;
        if (wait && !refused) {
            // Still waiting for a click on the confirm link: show that, not a blank form.
            showWait(wait, wait.scan !== lastScanData);
            return;
        }
        showEmailStep('form');
        emailInput.value = '';
        clearEmailError();
        emailSendError.hidden = true;
        if (!showMissedError()) emailInput.focus();
    }

    // A message that stays would cover this box's buttons. Move it to the top, and start the
    // box below it if the two would still overlap.
    function clearToast() {
        const toast = document.getElementById('toast');
        const dialog = emailModal.querySelector('.modal');
        emailModal.style.removeProperty('--toast-room');
        dialog.style.scrollPaddingTop = '';
        if (toast.style.display !== 'flex' || toastClose.hidden) return;
        toast.classList.add('toast-top');
        const message = toast.getBoundingClientRect();
        const box = dialog.getBoundingClientRect();
        if (message.bottom <= box.top || message.left >= box.right || message.right <= box.left) return;
        const room = message.bottom - emailModal.getBoundingClientRect().top;
        if (emailModal.offsetHeight - room >= 200) emailModal.style.setProperty('--toast-room', `${room}px`);
        // Above a phone's keyboard there is no space for both: only keep the field clear of it.
        else dialog.style.scrollPaddingTop = `${message.bottom - box.top}px`;
    }

    function showEmailStep(step) {
        emailFormStep.hidden = step !== 'form';
        emailWaitStep.hidden = step !== 'wait';
        if (step === 'wait') emailWaitText.focus();
    }
    emailReportBtn.addEventListener('click', openEmailModal);
    // The same dialog, offered beside the score where people first see their result.
    const scoreEmailBtn = document.getElementById('scoreEmailBtn');
    if (scoreEmailBtn) scoreEmailBtn.addEventListener('click', openEmailModal);

    closeModalBtn.addEventListener('click', closeModal);
    cancelModalBtn.addEventListener('click', closeModal);
    const emailChangeBtn = document.getElementById('emailChangeBtn');
    emailChangeBtn.addEventListener('click', () => {
        // "Use a different address": a mistyped address must not get the report, so that wait
        // ends now. "Email the newest instead" (shown with Cancel request) keeps the earlier
        // request until the newer one's link goes out (startConfirmWait). Go by what the button
        // says: another scan can finish while the box is open.
        clearEmailError();
        emailSendError.hidden = true; // it was about another try
        const another = emailDropBtn.hidden;
        if (another) {
            stopWait(shownWait);
            dropMissedError();
        }
        showEmailStep('form');
        if (another || !showMissedError()) emailInput.focus();
    });

    // Only for a request from an earlier scan: it may have gone to a mistyped address.
    const emailDropBtn = document.getElementById('emailDropBtn');
    emailDropBtn.addEventListener('click', () => {
        stopWait(shownWait);
        closeModal();
        showToast('The report from your earlier scan will not be sent.');
    });

    // Close modal on backdrop click
    emailModal.addEventListener('click', (e) => {
        if (e.target === emailModal) closeModal();
    });

    // Close modal on Escape key, and keep Tab focus inside the dialog
    document.addEventListener('keydown', (e) => {
        if (emailModal.style.display !== 'flex') return;
        if (e.key === 'Escape') {
            closeModal();
            return;
        }
        if (e.key !== 'Tab') return;
        // A message that stays until it is closed sits above the box, so its button is included.
        const focusable = [toastClose, ...emailModal.querySelectorAll('button, input, a[href]')]
            .filter(el => !el.disabled && el.offsetParent !== null);
        if (!focusable.length) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (!focusable.includes(document.activeElement) && !emailModal.contains(document.activeElement)) {
            e.preventDefault();
            first.focus();
        } else if (e.shiftKey && document.activeElement === first) {
            e.preventDefault();
            last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
            e.preventDefault();
            first.focus();
        }
    });

    // On a phone the on-screen keyboard shrinks the visible area but not the layout
    // viewport the fixed overlay is sized to, so Send ended up behind the keyboard.
    // Size the overlay to the visible area instead (the CSS keeps Send pinned).
    const visualViewport = window.visualViewport;
    function fitModalToViewport() {
        if (!visualViewport || emailModal.style.display !== 'flex') return;
        // Compare widths, not visualViewport.scale: Safari's Page Zoom also changes the
        // scale, but then the visible area is still as wide as the page.
        if (Math.abs(visualViewport.width - document.documentElement.clientWidth) > 1) {
            // Pinch-zoomed: leave the overlay at full size rather than squash the dialog.
            emailModal.style.removeProperty('--modal-top');
            emailModal.style.removeProperty('--modal-height');
            return;
        }
        emailModal.style.setProperty('--modal-top', `${visualViewport.offsetTop}px`);
        emailModal.style.setProperty('--modal-height', `${visualViewport.height}px`);
        clearToast();
        // The keyboard has just shrunk the dialog: keep the field being typed in on screen.
        if (document.activeElement === emailInput) keepTypingInView();
    }
    function keepTypingInView() {
        // The buttons pinned below the field are taller when they stack.
        const pinned = emailModal.querySelector('#emailFormStep .modal-actions');
        emailModal.querySelector('.modal').style.scrollPaddingBottom = `${pinned.offsetHeight}px`;
        (emailError.textContent ? emailError : emailInput).scrollIntoView({ block: 'nearest' });
    }
    if (visualViewport) {
        visualViewport.addEventListener('resize', fitModalToViewport);
        visualViewport.addEventListener('scroll', fitModalToViewport);
    }

    // Beside the field, not in the toast: focus stays in the field, so a phone's
    // keyboard stays open and would hide the toast.
    const EMAIL_INVALID = 'Please provide a valid email address.';
    const emailError = document.getElementById('emailError');
    function showEmailError(msg) {
        emailInput.setAttribute('aria-invalid', 'true');
        emailInput.focus();
        emailError.textContent = '';
        // A moment later, so screen readers read the same message again on a second try.
        setTimeout(() => {
            emailError.textContent = msg;
            keepTypingInView();
        }, 50);
    }
    function clearEmailError() {
        emailInput.removeAttribute('aria-invalid');
        emailError.textContent = '';
    }
    emailInput.addEventListener('input', () => {
        clearEmailError();
        emailSendError.hidden = true;
        // A changed address must not get the report of the last try.
        stopUnconfirmedWait();
    });
    // Checked on leaving the field too. The server has the last word.
    const looksLikeEmail = (value) => /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(value);
    function checkLeftEmail() {
        const email = emailInput.value.trim();
        // Still the active element: only the window lost focus, or Send put focus back.
        if (!email || looksLikeEmail(email) || document.activeElement === emailInput) return;
        if (emailModal.style.display !== 'flex' || emailFormStep.hidden) return;
        emailInput.setAttribute('aria-invalid', 'true');
        emailError.textContent = EMAIL_INVALID;
        keepTypingInView();
    }
    // The error moves the buttons down, so when a press took focus away, wait for
    // it to finish: otherwise a press on Cancel would miss.
    let pressing = false;
    document.addEventListener('mousedown', () => { pressing = true; }, true);
    document.addEventListener('mouseup', () => { pressing = false; }, true);
    emailInput.addEventListener('blur', () => {
        if (pressing) document.addEventListener('mouseup', () => setTimeout(checkLeftEmail), { once: true });
        else checkLeftEmail();
    });

    // Why the email didn't go, above the buttons until the next try or a changed address.
    const emailSendError = document.getElementById('emailSendError');
    let missedSendError = null; // { email, msg, earlier, scan, said }: it came while the box was closed
    function dropMissedError() {
        // Gone from the page too, or it would contradict what happens next.
        if (missedSendError && document.getElementById('toastMessage').textContent === missedSendError.said) hideToast();
        missedSendError = null;
    }
    // A new scan has finished, so "try again" or "download" would now be about the wrong report.
    function ageMissedError() {
        if (!missedSendError) return;
        const { earlier, said } = missedSendError;
        missedSendError = null;
        const toast = document.getElementById('toast');
        if (toast.style.display === 'flex' && document.getElementById('toastMessage').textContent === said) showToast(earlier, 'keep');
    }
    // Puts it in the form and returns true, if there is one.
    function showMissedError() {
        if (!missedSendError) return false;
        const { email, msg } = missedSendError;
        dropMissedError();
        emailInput.value = email;
        focusSendError(msg);
        return true;
    }
    // On the message, not on Send, or a key pressed at this moment would send again. Not on the
    // field either: a phone's keyboard would open over the message.
    function focusSendError(msg) {
        emailSendError.hidden = false;
        emailSendError.textContent = msg;
        emailSendError.focus({ preventScroll: true });
        // Centred: on a phone the buttons are pinned over the bottom of the box.
        setTimeout(() => emailSendError.scrollIntoView({ block: 'center' }), 60);
    }
    // earlier: what to say instead if another scan has finished by the time it is read.
    function showSendError(email, msg, earlier) {
        if (emailModal.style.display !== 'flex') {
            // Never open the box by itself: the visitor may be typing on the page, and their
            // next key would press a button. A message that stays says why instead.
            const said = msg === EMAIL_INVALID ? `The email to ${email} wasn't sent. ${msg}` : msg;
            missedSendError = { email, msg, earlier, scan: lastScanData, said };
            showToast(said, 'keep');
            return;
        }
        // Their own press of Send, which had focus. Anything else came by itself.
        const pressedSend = sendEmailBtn.disabled;
        // Disabling Send can drop its focus to the page. Anywhere else, the visitor moved it.
        const movedOn = ![sendEmailBtn, document.body].includes(document.activeElement);
        if (emailFormStep.hidden) emailInput.value = email;
        clearEmailError();
        showEmailStep('form');
        if (msg === EMAIL_INVALID) {
            showEmailError(msg);
            return;
        }
        if (!pressedSend) {
            focusSendError(msg);
            return;
        }
        emailSendError.hidden = false;
        announce(emailSendError, msg);
        sendEmailBtn.disabled = false; // it can't take focus while disabled
        if (!movedOn) sendEmailBtn.focus({ preventScroll: true });
        setTimeout(() => emailSendError.scrollIntoView({ block: 'center' }), 60);
    }

    // Return in the email field sends, as it would in a form.
    emailInput.addEventListener('keydown', (e) => {
        // keyCode 229: Safari's Return that confirms an input-method word.
        if (e.key !== 'Enter' || e.isComposing || e.keyCode === 229) return;
        e.preventDefault();
        if (!sendEmailBtn.disabled) sendEmailBtn.click();
    });

    function closeModal() {
        emailModal.style.display = 'none';
        emailModal.style.removeProperty('--modal-top');
        emailModal.style.removeProperty('--modal-height');
        emailModal.style.removeProperty('--toast-room');
        if (modalReturnFocus && document.contains(modalReturnFocus)) modalReturnFocus.focus();
        modalReturnFocus = null;
    }

    // ------------------------------------------------------------
    // Waiting for the address to be confirmed. The first email is only a
    // confirm link; once its owner presses Confirm, this page sends the report.
    // ------------------------------------------------------------
    // Every 5 seconds for the first 5 minutes, then every 15, then every 60
    // if the server says to slow down: well inside the status route's limit.
    const CONFIRM_WAIT_MS = 60 * 60 * 1000; // the link's own lifetime
    let emailConfirmWait = null; // { email, scan, timer, until, started, busy, slow, unconfirmed, linkOnly }
    const unconfirmedWaits = []; // the same, for links that may not have gone out: one per scan, newest last
    let shownWait = null; // the one the box shows
    let reportsGoingOut = 0; // confirmed, and the email is being sent

    function confirmPollDelay(wait) {
        if (wait.slow) return 60000;
        return Date.now() - wait.started < 5 * 60 * 1000 ? 5000 : 15000;
    }

    function stopWait(wait) {
        if (!wait) return;
        clearTimeout(wait.timer);
        if (wait === emailConfirmWait) emailConfirmWait = null;
        if (unconfirmedWaits.includes(wait)) unconfirmedWaits.splice(unconfirmedWaits.indexOf(wait), 1);
    }

    // earlier: asked for from a scan that is no longer the newest.
    function showWait(wait, earlier = false) {
        shownWait = wait;
        emailWaitText.textContent = wait.unconfirmed
            ? `We couldn't confirm the email to ${wait.email}${earlier ? ' about your earlier scan' : ''} was sent. Check your inbox and spam folder for a confirmation link.`
            : earlier ? `The report from your earlier scan is waiting for you to confirm ${wait.email}.`
            : `We've sent a confirmation link to ${wait.email}. Check your inbox (and spam folder).`;
        emailChangeBtn.textContent = earlier ? 'Email the newest instead' : 'Use a different address';
        emailDropBtn.hidden = !earlier;
        emailWaitActions.hidden = false;
        showEmailStep('wait');
    }

    function newWait(email, scan, unconfirmed) {
        const now = Date.now();
        return { email, scan, timer: null, until: now + CONFIRM_WAIT_MS, started: now, busy: false, slow: false, unconfirmed, linkOnly: !unconfirmed };
    }

    // The link went out. This request replaces any other.
    function startConfirmWait(email, scan) {
        stopWait(emailConfirmWait);
        [...unconfirmedWaits].forEach(stopWait);
        emailConfirmWait = newWait(email, scan, false);
        showWait(emailConfirmWait);
        scheduleConfirmCheck(emailConfirmWait);
    }

    // We don't know if the link went out. The form stays up with its message, and if
    // the link did arrive and is pressed, the report still follows. Requests from
    // earlier scans carry on beside it.
    // linkOnly: the lost email can only have been the link, not the report itself.
    function startUnconfirmedWait(email, scan, linkOnly) {
        stopWait(unconfirmedWaits.find(wait => wait.scan === scan));
        const wait = newWait(email, scan, true);
        wait.linkOnly = linkOnly;
        unconfirmedWaits.push(wait);
        scheduleConfirmCheck(wait);
    }

    // Ends the newest report's, and returns it. An earlier scan's is for another report,
    // and is still wanted.
    function stopUnconfirmedWait() {
        const wait = unconfirmedWaits.find(each => each.scan === lastScanData);
        if (!wait) return null;
        stopWait(wait);
        return wait;
    }

    function scheduleConfirmCheck(wait) {
        wait.timer = setTimeout(() => checkConfirmed(wait), confirmPollDelay(wait));
    }

    // Has this address confirmed it wants this scan's report? null if we couldn't find out.
    // reportSent: this scan's report has been emailed, or may have been.
    async function askConfirmed(email, scan) {
        try {
            const response = await fetch('/api/email-report/status', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email, scan_data: ResumeRadarScan.reportPayload(scan) }),
            });
            const result = response.ok ? await response.json() : null;
            return { confirmed: result && result.confirmed === true, reportSent: Boolean(result && result.report_sent), slow: response.status === 429 };
        } catch (err) {
            return { confirmed: null, reportSent: false, slow: false }; // network blip
        }
    }

    const isWaiting = (wait) => wait === emailConfirmWait || unconfirmedWaits.includes(wait);
    async function checkConfirmed(wait) {
        if (!isWaiting(wait) || wait.busy) return;
        // A new scan doesn't end the wait: the report that was asked for is still sent.
        if (Date.now() > wait.until) {
            stopWait(wait);
            if (emailModal.style.display === 'flex' && wait === shownWait) showEmailStep('form');
            return;
        }
        wait.busy = true;
        const { confirmed, reportSent, slow } = await askConfirmed(wait.email, wait.scan);
        wait.slow = slow;
        wait.busy = false;
        if (!isWaiting(wait)) return;
        // The server emails a report only to a confirmed address, so whatever was lost was the link.
        if (confirmed === false) wait.linkOnly = true;
        if (confirmed) {
            stopWait(wait);
            if (!wait.linkOnly && reportSent) {
                // The lost email may have been the report: don't send it twice.
                const shown = emailModal.style.display === 'flex' && wait === shownWait && !emailWaitStep.hidden;
                if (wait.scan !== lastScanData) {
                    if (shown) closeModal();
                    showToast(EARLIER_UNCONFIRMED, 'keep');
                } else if (shown || emailModal.style.display !== 'flex') {
                    showSendError(wait.email, EMAIL_UNCONFIRMED, EARLIER_UNCONFIRMED);
                }
                return;
            }
            if (wait.unconfirmed && wait.scan === lastScanData && emailModal.style.display === 'flex') showEmailStep('wait');
            emailWaitText.textContent = `Address confirmed. Sending your report to ${wait.email}...`;
            // Too late to cancel or change the address, so don't offer it.
            if (emailWaitActions.contains(document.activeElement)) emailWaitText.focus();
            emailWaitActions.hidden = true;
            reportsGoingOut += 1;
            try {
                await sendReportEmail(wait.email, wait.scan, true);
            } finally {
                reportsGoingOut -= 1;
            }
            // The box was showing another request: put that back.
            if (!reportsGoingOut && !emailWaitStep.hidden && isWaiting(shownWait)) showWait(shownWait, shownWait.scan !== lastScanData);
        } else {
            scheduleConfirmCheck(wait);
        }
    }

    // Coming back from the inbox: check straight away rather than on the next tick.
    function checkConfirmedNow() {
        if (document.visibilityState !== 'visible') return;
        [emailConfirmWait, ...unconfirmedWaits].forEach(wait => {
            if (!wait || wait.busy) return;
            clearTimeout(wait.timer);
            checkConfirmed(wait);
        });
    }
    document.addEventListener('visibilitychange', checkConfirmedNow);
    window.addEventListener('focus', checkConfirmedNow);

    const EMAIL_UNCONFIRMED = "We couldn't confirm the email was sent. Check your inbox and spam folder before trying again.";
    const EARLIER_UNCONFIRMED = 'We could not confirm that the report from your earlier scan was sent. Check your inbox before running that scan again.';
    // Returns true when the email surely wasn't sent.
    // confirmed: what askConfirmed said just before. If false, this email can only be the confirm link.
    async function sendReportEmail(email, scan, confirmed) {
        const response = await fetch('/api/email-report', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email, scan_data: ResumeRadarScan.reportPayload(scan) }),
        }).catch(() => null);
        let result = {};
        try { result = response ? await response.json() : {}; } catch (e) { result = {}; }

        if (response && response.ok && result.status === 'confirm_sent') {
            startConfirmWait(email, scan);
            return;
        }
        // An earlier scan's report can finish while the box is being used for the newest one.
        const earlier = scan !== lastScanData;
        const boxIsOurs = !earlier || (!emailWaitStep.hidden && !emailConfirmWait);
        if (response && response.ok && result.success) {
            if (!earlier) missedSendError = null;
            if (boxIsOurs) {
                if (emailModal.style.display === 'flex') closeModal();
                showEmailStep('form');
            }
            showToast(earlier ? `The report from your earlier scan was sent to ${email}.` : `Report sent to ${email}!`);
            return;
        }

        // No answer, or one that isn't ours (a gateway's error page): it may have gone.
        const unconfirmed = result.unconfirmed || (!result.error && (!response || response.ok || response.status >= 500));
        const message = result.error || (unconfirmed
            ? EMAIL_UNCONFIRMED
            : "The email wasn't sent. Please try again in a few minutes, or download your report instead.");
        const earlierMessage = unconfirmed ? EARLIER_UNCONFIRMED
            : `The report from your earlier scan was not sent. ${response.status < 500 && result.error ? result.error : 'To get it, run that scan again.'}`;
        // If the API isn't configured, fall back to mailto
        if (message.includes('not configured')) {
            showToast('Email service not set up yet. Opening email client...', true);
            const reportText = generateShortReport(scan);
            const score = ResumeRadarScan.scoreText(scan.match_score);
            const subject = encodeURIComponent(`ResumeRadar Report (match estimate: ${score})`);
            const mailtoUrl = `mailto:${encodeURIComponent(email)}?subject=${subject}&body=${encodeURIComponent(reportText)}`;
            window.location.href = mailtoUrl;
            closeModal();
            return;
        }
        if (earlier) {
            // Send in the box would send the newest report, so this can't go beside it. A
            // sending fault's own advice (try again, download) is about the newest one too.
            if (boxIsOurs) {
                if (emailModal.style.display === 'flex') closeModal();
                showEmailStep('form');
            }
            showToast(earlierMessage, 'keep');
        } else {
            showSendError(email, message, earlierMessage);
        }
        // Not after a lost report: that may have gone, and the message says to check the inbox.
        if (unconfirmed && confirmed !== true && emailInput.value.trim() === email) startUnconfirmedWait(email, scan, confirmed === false);
        return !unconfirmed;
    }

    sendEmailBtn.addEventListener('click', async () => {
        const email = emailInput.value.trim();

        if (!looksLikeEmail(email)) {
            showEmailError(EMAIL_INVALID);
            return;
        }

        if (!lastScanData) return;
        dropMissedError();
        // Paused while this try runs, so the report can't be sent twice.
        const paused = stopUnconfirmedWait();

        // Show loading state
        const sendText = sendEmailBtn.querySelector('.send-text');
        const sendLoading = sendEmailBtn.querySelector('.send-loading');
        sendText.style.display = 'none';
        sendLoading.style.display = 'inline';
        sendEmailBtn.disabled = true;
        clearEmailError();
        emailSendError.hidden = true;

        try {
            const scan = lastScanData;
            const { confirmed } = await askConfirmed(email, scan);
            const refused = await sendReportEmail(email, scan, confirmed);
            // Nothing went out this time, but the last try's link may still arrive.
            if (refused && paused && confirmed !== true && emailInput.value.trim() === paused.email) startUnconfirmedWait(paused.email, scan, paused.linkOnly);
        } finally {
            sendText.style.display = 'inline';
            sendLoading.style.display = 'none';
            sendEmailBtn.disabled = false;
        }
    });

    /**
     * Generate a shorter report for email (mailto has URL length limits)
     */
    function generateShortReport(data) {
        const ai = data.ai_suggestions || {};
        let report = [];

        report.push('RESUMERADAR: ATS SCAN REPORT');
        report.push(`Generated: ${ResumeRadarScan.dateTimeText(new Date())}`);
        report.push('');
        report.push(`JOB-DESCRIPTION MATCH ESTIMATE: ${ResumeRadarScan.scoreText(data.match_score)}`);
        report.push(`Keywords matched: ${data.total_matched} of ${data.total_job_keywords}`);
        report.push('');

        if (ai.summary) {
            report.push(sanitizeAIText(ai.summary));
            report.push('');
        }
        if (ai.partial_note) report.push(ai.partial_note, '');

        // Missing keywords (compact)
        const missing = Object.entries(data.missing_keywords || {})
            .filter(([, v]) => v && v.length > 0)
            .map(([, words]) => words.map(kw).join(', '));
        if (missing.length > 0) {
            report.push('MISSING KEYWORDS: ' + missing.join(', '));
            report.push('');
        }

        // Quick wins
        if (ai.quick_wins && ai.quick_wins.length > 0) {
            report.push('QUICK WINS:');
            ai.quick_wins.forEach(w => report.push(`* ${w}`));
            report.push('');
        }

        report.push('---');
        report.push('Built by Olushola Oladipupo');
        report.push('Check your own CV free at https://resumeradar.sholastechnotes.com');

        return report.join('\n');
    }

    // ============================================================
    // TOAST NOTIFICATION
    // ============================================================
    // kind: false (it worked), true (it failed), 'keep' (it failed, and the message stays until
    // it is closed: the visitor may be in their inbox) or 'progress' (still working: no tick,
    // and it stays until the result's own message replaces it).
    let toastTimer = null;
    function showToast(message, kind = false) {
        const isError = kind === true || kind === 'keep';
        const toast = document.getElementById('toast');
        const toastMessage = document.getElementById('toastMessage');
        const toastIcon = toast.querySelector('.toast-icon');

        toastMessage.textContent = message;
        toastIcon.textContent = isError ? '!' : '✓';
        toastIcon.hidden = kind === 'progress';
        toast.className = isError ? 'toast toast-error' : 'toast';
        toast.style.display = 'flex';
        announce(document.getElementById('toastLive'), message);

        toastClose.hidden = kind !== 'keep';
        if (emailModal.style.display === 'flex') {
            clearToast();
            if (document.activeElement === emailInput) keepTypingInView();
        }

        clearTimeout(toastTimer); // or the last message's timer would hide this one early
        if (kind === 'progress' || kind === 'keep') return;
        // Auto-hide after 3 seconds
        toastTimer = setTimeout(hideToast, 3000);
    }
    function hideToast() {
        document.getElementById('toast').style.display = 'none';
        if (emailModal.style.display === 'flex') clearToast(); // the box takes the space back
        // Don't leave the message (which can hold an email address) in the page.
        const live = document.getElementById('toastLive');
        if (live && live.textContent === document.getElementById('toastMessage').textContent) live.textContent = '';
    }
    const toastClose = document.getElementById('toastClose');
    let toastReturnFocus = null;
    toastClose.addEventListener('focus', (e) => { toastReturnFocus = e.relatedTarget; });
    toastClose.addEventListener('click', () => {
        hideToast();
        if (toastReturnFocus && document.contains(toastReturnFocus)) toastReturnFocus.focus();
        toastReturnFocus = null;
    });

    // ============================================================
    // RENDER RESULTS
    // ============================================================
    function renderResults(data) {
        // Show results section
        resultsSection.style.display = 'block';
        trackOncePerScan('partial_results_viewed');
        try {
            if (sessionStorage.getItem('resumeradar_ref')) trackOncePerScan('referred_scan_completed');
        } catch (e) { /* optional aggregate count */ }

        // ===== FREE TIER =====
        // 1. Score
        renderScore(data);

        // 2. Top 3 Missing Keywords
        renderTopMissingKeywords(data);

        // 3. Say so when there is no AI advice
        renderAiNotes(data.ai_suggestions);

        renderDeepResults(data);
        if (!isSubscribed() && !gateSkipped()) showInlineGate();
        // Lets feedback.js reset the "Was this useful?" card for each new report.
        document.dispatchEvent(new CustomEvent('rr:results-rendered'));
        const comparison = document.getElementById('rescanComparison');
        // The example is not compared; a rescan's baseline waits for the visitor's own scan.
        const baseline = showingExample ? null : comparisonBaseline;
        if (baseline) {
            // For one report, so a later scan is not compared with an older one, nor is one promised.
            comparisonBaseline = null;
            document.getElementById('rescanHint').hidden = true;
        }
        comparison.hidden = !baseline;
        document.getElementById('sharePrompt').hidden = true;
        if (baseline) {
            const change = ResumeRadarScan.compareScan(scanSnapshot(data), baseline);
            if (change) {
                comparison.innerHTML = `<h2>What changed for this job</h2><p>Keyword coverage ${change.delta > 0 ? 'increased by ' : change.delta < 0 ? 'decreased by ' : 'changed by '}${Math.abs(change.delta).toFixed(1)} percentage points.</p>
                    <details><summary>Review keyword changes</summary><p>Newly found: ${escapeHtml(change.added.map(kw).join(', ') || 'none')}.</p><p>No longer found: ${escapeHtml(change.removed.map(kw).join(', ') || 'none')}.</p></details>
                    <p>This measures keyword evidence, not your chances of being hired.</p>`;
                // Best moment to ask: the user has just seen the tool help them.
                if (change.delta > 0) {
                    document.getElementById('sharePrompt').hidden = false;
                    trackOncePerScan('share_prompt_shown');
                }
            } else {
                comparison.textContent = 'This scan uses a different job description, scoring version, or has no numeric estimate, so a score comparison would not be meaningful.';
            }
        }

        // Save last, once per scan: a report that fails to draw is never saved, and
        // renderDeepResults runs on later clicks, so saving there would undo "Clear history" (#121).
        saveScanToHistory(data);
        renderScanHistory();

        updateJumpMenu();

        // Scroll to results, and move keyboard and screen reader focus there too, so the
        // reader says "Your keyword coverage, 59%" and the next Tab starts in the report.
        setTimeout(() => {
            resultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });
            const heading = document.getElementById('scoreHeading');
            if (heading) heading.focus({ preventScroll: true });
        }, 100);
    }

    function renderDeepResults(data) {
        // Idempotent: safe to call multiple times
        const deepContainer = document.getElementById('deepResults');
        if (!deepContainer) return;

        // Hide inline gate if visible
        const gateCard = document.getElementById('inlineGateCard');
        if (gateCard) gateCard.style.display = 'none';

        // Show deep results container
        deepContainer.style.display = 'block';

        // Category Breakdown
        renderCategories(data.category_scores);

        // Sub-score bars (Formatting + Recruiter Tips)
        renderSubScoreBars(data);

        // Job description view first: the keyword lists link into it
        renderJobView(data);

        // Missing Keywords (full)
        renderKeywords('missingKeywords', data.missing_keywords, 'missing');

        // Matched Keywords
        renderKeywords('matchedKeywords', data.matched_keywords, 'matched', data.match_evidence);
        for (const id of ['missingKeywords', 'matchedKeywords']) {
            const card = document.getElementById(id).closest('.result-card');
            if (card) card.style.display = Number.isFinite(data.match_score) ? '' : 'none';
        }

        // AI Suggestions
        renderAISuggestions(data.ai_suggestions);

        // Cover Letter Key Points
        renderCoverLetterPoints(data.ai_suggestions);

        // ATS Formatting
        renderATSFormatting(data.ats_formatting);


        // Scan History
        renderScanHistory();

        trackOncePerScan('deep_results_unlocked');
    }

    const CAREER_MODE_KEY = 'resumeradar_career_mode';
    let lastFixData = null;

    function careerModeOn() {
        try {
            return sessionStorage.getItem(CAREER_MODE_KEY) === 'on';
        } catch (e) {
            return document.getElementById('careerMode').checked; // site data blocked: go by the tick box
        }
    }

    // One fix from the server's ranked list (or an older priority item) as a list item.
    function renderFix(item) {
        const labels = [];
        if (item.kind === 'format' || item.kind === 'evidence') {
            labels.push(item.priority === 'critical' ? 'fix first' : item.kind === 'evidence' ? 'evidence' : 'layout');
        } else {
            labels.push(item.priority === 'unspecified' ? 'mentioned in job' : item.priority);
            if (item.one_of && item.one_of.length) labels.push('one of several options');
            if (item.mentions > 1) labels.push(`mentioned ${item.mentions} times`);
            if (Number.isFinite(item.points) && item.points > 0) labels.push(`+${item.points.toFixed(1)} keyword match points`);
        }
        const name = escapeHtml(item.display || item.keyword || '');
        let title;
        if (item.kind === 'reword') title = `Show ${name} in your own experience`;
        else if (item.kind === 'format' || item.kind === 'evidence') title = escapeHtml(item.title || '');
        else title = name;
        const reason = item.reason ? `<p>${escapeHtml(item.reason)}</p>` : '';
        return `
            <li class="top-missing-item fix-${escapeHtml(item.kind || 'add')}">
                <strong class="top-missing-keyword">${title}</strong>
                ${labels.map(label => `<span class="top-missing-category">${escapeHtml(label)}</span>`).join('\n                ')}
                <div class="recommendation-detail">${reason}<p>${escapeHtml(item.suggestion || '')}</p></div>
            </li>`;
    }

    function renderTopMissingKeywords(data, fromToggle) {
        const card = document.getElementById('topMissingKeywords');
        const list = document.getElementById('topMissingList');
        if (!card || !list) return;
        lastFixData = data;

        const career = careerModeOn();
        const toggle = document.getElementById('careerMode');
        if (toggle) toggle.checked = career;
        const fixes = (career ? data.ranked_fixes_career : data.ranked_fixes) || data.priority_recommendations || [];
        // Count only rewording fixes that made the list, so the message matches what is shown.
        const rewords = fixes.filter(item => item.kind === 'reword').length;
        const status = document.getElementById('careerStatus');
        if (status) {
            status.textContent = !career ? ''
                : rewords ? `Found ${rewords} ${rewords === 1 ? 'place' : 'places'} where your CV may already show what this job asks for, in other words. Each is moved up within its priority group.`
                : 'No wording from another field matched the terms this job is missing. The list is unchanged.';
        }
        const more = document.getElementById('moreFixes');
        if (!fixes.length) {
            list.innerHTML = '';
            if (more) more.hidden = true;
            // Keep the card for the toggle's answer, and while focus is on the toggle.
            card.style.display = career || fromToggle ? 'block' : 'none';
            return;
        }
        list.innerHTML = fixes.slice(0, 3).map(renderFix).join('');
        if (more) {
            const rest = fixes.slice(3);
            more.hidden = !rest.length;
            document.getElementById('moreFixesList').innerHTML = rest.map(renderFix).join('');
            document.getElementById('moreFixesSummary').textContent = `${rest.length} more to check`;
        }
        card.style.display = 'block';
    }

    const careerToggle = document.getElementById('careerMode');
    if (careerToggle) {
        careerToggle.addEventListener('change', () => {
            // Session storage: the privacy page promises visit settings go when the tab closes.
            try { sessionStorage.setItem(CAREER_MODE_KEY, careerToggle.checked ? 'on' : 'off'); } catch (e) { /* this page only */ }
            if (careerToggle.checked) trackOncePerScan('career_mode_on');
            if (lastFixData) renderTopMissingKeywords(lastFixData, true);
        });
    }

    // Say so when there is no AI advice, or only part of it.
    function renderAiNotes(suggestions) {
        const aiResting = !!suggestions && !suggestions.ai_powered;
        const restNote = document.getElementById('aiRestNote');
        // Past the visitor's daily scan limit the server sends its own note.
        const limitNote = (aiResting && suggestions.limit_note) || '';
        // Part of the AI reply could not be used: the server names what is missing.
        const partialNote = (suggestions && suggestions.partial_note) || '';
        restNote.dataset.defaultText = restNote.dataset.defaultText || restNote.textContent;
        restNote.textContent = limitNote || partialNote || restNote.dataset.defaultText;
        restNote.hidden = !aiResting && !partialNote;
        // The letter writer has its own limit, so it still works then.
        document.getElementById('coverLetterAiNote').hidden = !aiResting || !!limitNote;
    }

    function showInlineGate() {
        const gateCard = document.getElementById('inlineGateCard');
        if (gateCard) gateCard.style.display = 'block';
    }

    function renderScore(data) {
        const score = data.match_score;
        const scoreNumber = document.getElementById('scoreNumber');
        const scoreFill = document.getElementById('scoreFill');
        const scoreSummary = document.getElementById('scoreSummary');
        const scoreStats = document.getElementById('scoreStats');

        // Reset circle for re-scans
        scoreFill.style.strokeDashoffset = 339.292;

        const scored = Number.isFinite(score);
        scoreNumber.classList.toggle('unscored', !scored);
        if (scored) animateNumber(scoreNumber, score);
        else scoreNumber.textContent = 'Not scored';
        // The visible number counts up; screen readers get the final figure with the heading.
        const headingValue = document.getElementById('scoreHeadingValue');
        if (headingValue) headingValue.textContent = scored ? `, ${Math.round(score)}%` : ', not scored';
        const explanation = document.getElementById('scoreExplanation');
        const method = document.getElementById('scoreMethod');
        if (method) method.hidden = !scored;
        if (explanation) explanation.textContent = data.score_explanation || 'A keyword match estimate, not an employer ATS score or hiring prediction.';

        // Animate circle
        const circumference = 339.292;
        const offset = circumference - ((Number.isFinite(score) ? score : 0) / 100) * circumference;
        setTimeout(() => {
            scoreFill.style.strokeDashoffset = offset;
        }, 100);

        // Color based on score
        let color;
        if (!Number.isFinite(score)) color = 'var(--gray-400)';
        else if (score >= 75) color = 'var(--success)';
        else if (score >= 50) color = 'var(--warning)';
        else color = 'var(--danger)';
        scoreFill.style.stroke = color;

        // Summary text
        let summaryText = '';
        if (data.ai_suggestions && data.ai_suggestions.summary) {
            summaryText = sanitizeAIText(data.ai_suggestions.summary);
        }
        // Fallback if AI summary is empty or was all artifacts
        if (!summaryText) {
            const N = data.total_missing || 0;
            if (score >= 75) {
                summaryText = `Your CV covers many recognised terms in this job description. Review the ${N} missing term${N !== 1 ? 's' : ''} and prioritise requirements you can support with evidence.`;
            } else if (score >= 50) {
                summaryText = `Your CV covers some recognised terms. Review the priorities below and describe relevant experience you already have.`;
            } else {
                summaryText = `We found ${N} terms not mentioned in your CV. This may reflect missing wording, unfamiliar vocabulary, or experience to develop.`;
            }
        }
        if (!scored) summaryText = 'There is not enough recognised job information to give a useful estimate. You can still review the writing suggestions and check the requirements manually.';
        scoreSummary.innerHTML = `<p>${escapeHtml(summaryText)}</p>`;

        // Stats boxes
        scoreStats.innerHTML = `
            <div class="stat-box">
                <span class="stat-number">${data.total_matched}</span>
                <span class="stat-label">Keywords matched</span>
            </div>
            <div class="stat-box">
                <span class="stat-number">${data.total_missing}</span>
                <span class="stat-label">Keywords missing</span>
            </div>
            <div class="stat-box">
                <span class="stat-number">${data.total_job_keywords}</span>
                <span class="stat-label">Total job keywords</span>
            </div>
        `;

        // === Role Fit Meter ===
        renderRoleFitMeter(data);
    }

    function renderRoleFitMeter(data) {
        const meter = document.getElementById('roleFitMeter');
        const fill = document.getElementById('fitMeterFill');
        const marker = document.getElementById('fitMeterMarker');
        const verdict = document.getElementById('fitVerdict');
        if (!meter || !fill || !marker || !verdict) return;

        const score = data.match_score;
        if (!Number.isFinite(score)) { meter.style.display = 'none'; return; }

        // Determine fit tier and messaging
        let tier, tierColor, tierText, tierBg, tierMsg;
        if (score >= 75) {
            tier = 'High keyword coverage';
            tierColor = 'var(--success)';
            tierText = 'var(--primary-dark)';
            tierBg = 'var(--success-light)';
            tierMsg = 'This describes recognised terms, not your suitability for the role. Check required experience and qualifications separately.';
        } else if (score >= 50) {
            tier = 'Moderate keyword coverage';
            tierColor = 'var(--warning)';
            tierText = 'var(--warning-dark)';
            tierBg = 'var(--warning-light)';
            tierMsg = 'This describes recognised terms, not your suitability for the role. Check required experience and qualifications separately.';
        } else if (score >= 30) {
            tier = 'Some keyword coverage';
            tierColor = 'var(--danger)';
            tierText = 'var(--danger)';
            tierBg = 'var(--danger-light)';
            tierMsg = 'This describes recognised terms, not your suitability for the role. Check required experience and qualifications separately.';
        } else {
            tier = 'Low keyword coverage';
            tierColor = 'var(--danger)';
            tierText = 'var(--danger)';
            tierBg = 'var(--danger-light)';
            tierMsg = 'This describes recognised terms, not your suitability for the role. Check required experience and qualifications separately.';
        }

        // Fill width = score percentage
        const fillPercent = Math.min(100, Math.max(2, score));

        // Animate
        setTimeout(() => {
            fill.style.width = fillPercent + '%';
            fill.style.background = tierColor;
            marker.style.left = fillPercent + '%';
            marker.style.borderColor = tierColor;
        }, 300);

        verdict.innerHTML = `
            <div class="fit-verdict-badge" style="background: ${tierBg}; color: ${tierText};">
                <span class="fit-tier">${tier}</span>
            </div>
            <p class="fit-msg">${tierMsg}</p>
        `;

        meter.style.display = 'block';
    }

    function animateNumber(element, target) {
        let current = 0;
        const increment = target / 40;
        const timer = setInterval(() => {
            current += increment;
            if (current >= target) {
                current = target;
                clearInterval(timer);
            }
            element.textContent = `${Math.round(current)}%`;
        }, 30);
    }

    // Category bars are only shown when the job names at least this many terms.
    const MIN_TERMS_FOR_CATEGORY_SCORE = 3;

    function renderCategories(categories) {
        const container = document.getElementById('categoryBars');
        container.innerHTML = '';

        const labels = {
            technical_skills: 'Technical skills',
            soft_skills: 'Soft skills',
            certifications: 'Certifications',
            education: 'Education',
            action_verbs: 'Action verbs',
        };

        let leftOut = false;
        for (const [key, data] of Object.entries(categories)) {
            if (data.total === 0) continue;
            // A bar built on one or two job terms misleads, so skip it.
            if (data.total < MIN_TERMS_FOR_CATEGORY_SCORE) { leftOut = true; continue; }

            // The share found, to match the count beside it. data.score is weighted for the overall estimate.
            const score = data.matched / data.total * 100;
            let barClass = 'high';
            if (score < 50) barClass = 'low';
            else if (score < 75) barClass = 'medium';

            const bar = document.createElement('div');
            bar.className = 'category-bar';
            bar.innerHTML = `
                <div class="category-header">
                    <span class="category-name">${labels[key] || key}</span>
                    <span class="category-score">${ResumeRadarScan.categoryCount(key, data)}</span>
                </div>
                <div class="bar-bg">
                    <div class="bar-fill ${barClass}" style="width: 0%"></div>
                </div>
            `;
            container.appendChild(bar);

            // Animate bar fill
            setTimeout(() => {
                bar.querySelector('.bar-fill').style.width = `${score}%`;
            }, 200);
        }
        if (leftOut) {
            const note = document.createElement('p');
            note.className = 'category-note';
            note.textContent = 'Groups where this job names fewer than three terms are left out.';
            container.appendChild(note);
        }
    }

    function renderSubScoreBars(data) {
        const container = document.getElementById('categoryBars');
        if (!container) return;

        // Formatting score bar
        const ats = data.ats_formatting;
        if (ats && typeof ats.formatting_score === 'number') {
            renderSubScoreBar(container, 'ATS formatting', ats.formatting_score, ats.checklist, null);
        }

        // Recruiter Tips bar
        const rt = data.recruiter_tips;
        if (rt && typeof rt.score === 'number') {
            renderSubScoreBar(container, 'Recruiter tips', rt.score, rt.checklist, rt.quantification);
        }
    }

    function renderSubScoreBar(container, label, score, checklist, quantification) {
        let barClass = 'high';
        if (score < 50) barClass = 'low';
        else if (score < 80) barClass = 'medium';

        const bar = document.createElement('div');
        bar.className = 'category-bar subscore-bar';

        // Build checklist HTML
        let detailsHTML = '';
        if (checklist && checklist.length > 0) {
            const items = checklist.map(item => {
                const icon = item.passed ? mark('good', '✓', 'Passed') : mark('bad', '✕', 'Not passed');
                const detail = item.detail ? `: ${escapeHtml(item.detail)}` : '';
                return `<div class="subscore-item">${icon}<span class="subscore-label">${escapeHtml(item.label)}${detail}</span><span class="subscore-pts">${escapeHtml(String(item.points))} pts</span></div>`;
            }).join('');
            detailsHTML = `<div class="subscore-details" style="display:none;">${items}</div>`;
        }

        // Flagged bullets section (for recruiter tips with quantification data)
        let flaggedHTML = '';
        if (quantification && quantification.flagged_bullets && quantification.flagged_bullets.length > 0) {
            const bullets = quantification.flagged_bullets.slice(0, 5).map(b => {
                const truncated = b.length > 100 ? b.substring(0, 100) + '...' : b;
                return `<div class="flagged-bullet"><span>${escapeHtml(truncated)}</span></div>`;
            }).join('');
            flaggedHTML = `<div class="flagged-bullets" style="display:none;">
                <div class="flagged-header">Bullets that could use metrics:</div>
                ${bullets}
            </div>`;
        }

        bar.innerHTML = `
            <button type="button" class="category-header subscore-header" aria-expanded="false">
                <span class="category-name">${label}</span>
                <span class="category-score">${Math.round(score)}%<span class="subscore-toggle" aria-hidden="true"> ▸</span></span>
            </button>
            <div class="bar-bg">
                <div class="bar-fill ${barClass}" style="width: 0%"></div>
            </div>
            ${detailsHTML}
            ${flaggedHTML}
        `;
        container.appendChild(bar);

        // Animate bar fill
        setTimeout(() => {
            bar.querySelector('.bar-fill').style.width = `${score}%`;
        }, 200);

        // Toggle expand/collapse
        const header = bar.querySelector('.subscore-header');
        header.addEventListener('click', () => {
            const details = bar.querySelector('.subscore-details');
            const flagged = bar.querySelector('.flagged-bullets');
            const toggle = bar.querySelector('.subscore-toggle');
            if (details) {
                const visible = details.style.display !== 'none';
                details.style.display = visible ? 'none' : 'block';
                if (flagged) flagged.style.display = visible ? 'none' : 'block';
                toggle.textContent = visible ? ' ▸' : ' ▾';
                header.setAttribute('aria-expanded', String(!visible));
            }
        });
    }

    function renderKeywords(containerId, keywords, type, evidence) {
        const container = document.getElementById(containerId);
        container.innerHTML = '';

        const labels = {
            technical_skills: 'Technical skills',
            soft_skills: 'Soft skills',
            certifications: 'Certifications',
            education: 'Education',
            action_verbs: 'Action verbs',
        };

        let hasAny = false;

        for (const [category, words] of Object.entries(keywords)) {
            if (!words || words.length === 0) continue;
            hasAny = true;

            const section = document.createElement('div');
            section.className = 'keywords-section';
            section.innerHTML = `
                <div class="keywords-section-title">${labels[category] || category}</div>
                <div class="keyword-tags">
                    ${words.map(w => category !== 'action_verbs' && jobTermIndex.positions[w]
                        ? `<button type="button" class="keyword-tag keyword-jump ${type}" data-jd-keyword="${escapeHtml(w)}" aria-label="${escapeHtml(kw(w))}: show in job description">${escapeHtml(kw(w))}</button>`
                        : `<span class="keyword-tag ${type}">${escapeHtml(kw(w))}</span>`).join('')}
                </div>
                ${whyLines(category, words, evidence)}
            `;
            container.appendChild(section);
        }

        if (!hasAny) {
            container.innerHTML = `<p class="no-keywords">${
                type === 'missing'
                    ? 'No missing recognised terms detected. This does not confirm that all job requirements are met.'
                    : 'No keyword matches found.'
            }</p>`;
        }
    }

    // Why a matched term counts when the CV words it differently from the
    // job ("K8s" for Kubernetes). From the scan itself, so it shows with no AI.
    function whyLines(category, words, evidence) {
        const terms = (evidence && evidence[category]) || {};
        const lines = words.map(w => {
            const item = terms[w];
            if (!item || item.status !== 'matched' || item.how === 'same words' || !item.how) return '';
            const said = item.cv_wording
                ? `your CV says “${escapeHtml(item.cv_wording)}”`
                : 'your CV has an equivalent qualification';
            return `<li><strong>${escapeHtml(kw(w))}</strong>: ${said}</li>`;
        }).filter(Boolean);
        return lines.length
            ? `<ul class="keyword-why" aria-label="Matched in other words">${lines.join('')}</ul>`
            : '';
    }

    // ============================================================
    // VIEW IN JOB DESCRIPTION
    // ============================================================
    function renderJobView(data) {
        const card = document.getElementById('jobViewCard');
        const text = document.getElementById('jobViewText');
        if (!card || !text) return;
        jobTermIndex = ResumeRadarScan.jobTermIndex(lastJobView);
        const marked = jobTermIndex.matched + jobTermIndex.missing;
        card.hidden = !marked || !Number.isFinite(data.match_score);
        text.textContent = '';
        if (card.hidden) { jobTermIndex = ResumeRadarScan.jobTermIndex([]); return; }
        const notes = {matched: ' (found in your CV)', missing: ' (not found in your CV)'};
        // Browsers submit line breaks as CRLF; show them as single breaks.
        const clean = (value) => String(value).replace(/\r\n?/g, '\n');
        const markFor = (piece, id) => {
            const mark = document.createElement('mark');
            mark.className = `jd-term ${piece.status}`;
            mark.id = id;
            mark.tabIndex = -1;
            return mark;
        };
        const noteFor = (status) => {
            const note = document.createElement('span');
            note.className = 'jd-term-note';
            note.textContent = notes[status];
            return note;
        };
        lastJobView.forEach((segment, index) => {
            if (!notes[segment.status]) { text.append(clean(segment.text)); return; }
            const mark = markFor(segment, `jd-term-${index}`);
            if (Array.isArray(segment.parts)) {
                segment.parts.forEach((part, partIndex) => {
                    if (!notes[part.status]) { mark.append(clean(part.text)); return; }
                    const inner = markFor(part, `jd-term-${index}-${partIndex}`);
                    inner.append(clean(part.text), noteFor(part.status));
                    mark.appendChild(inner);
                });
            } else {
                mark.append(clean(segment.text));
            }
            mark.appendChild(noteFor(segment.status));
            text.appendChild(mark);
        });
        const count = (n) => `${n} ${n === 1 ? 'term' : 'terms'}`;
        document.getElementById('jobViewMatchedCount').textContent = count(jobTermIndex.matched);
        document.getElementById('jobViewMissingCount').textContent = count(jobTermIndex.missing);
        document.getElementById('jobViewDetails').open = false;
    }

    // A keyword in the lists jumps to where the job mentions it; selecting it
    // again moves to the next mention.
    const jobJumpCursor = {};
    document.getElementById('deepResults').addEventListener('click', (event) => {
        const tag = event.target.closest('.keyword-jump');
        if (!tag) return;
        const keyword = tag.dataset.jdKeyword;
        const positions = jobTermIndex.positions[keyword];
        if (!positions) return;
        const visit = (jobJumpCursor[keyword] || 0) % positions.length;
        jobJumpCursor[keyword] = visit + 1;
        const mark = document.getElementById(positions[visit]);
        if (!mark) return;
        document.getElementById('jobViewDetails').open = true;
        document.querySelectorAll('.jd-term.active').forEach(el => el.classList.remove('active'));
        mark.classList.add('active');
        mark.focus({preventScroll: true});
        const calm = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        mark.scrollIntoView({behavior: calm ? 'instant' : 'smooth', block: 'center'});
    });

    function renderAISuggestions(suggestions) {
        const card = document.getElementById('aiCard');
        const container = document.getElementById('aiSuggestions');
        container.innerHTML = '';

        // Without AI this card would only repeat the "Priorities for this
        // job" card under another name. Hide it; the note under the score
        // says AI advice is missing and that the rest of the report is whole.
        // The rule-based text still goes into the copied report and the PDF.
        const aiPowered = !!(suggestions && suggestions.ai_powered);
        if (card) card.style.display = aiPowered ? '' : 'none';
        if (!aiPowered) return;

        // Strengths
        if (suggestions.strengths && suggestions.strengths.length > 0) {
            const section = document.createElement('div');
            section.className = 'ai-section';
            section.innerHTML = `
                <h3>Your strengths</h3>
                ${suggestions.strengths.map(s => `<div class="strength-item">${escapeHtml(s)}</div>`).join('')}
            `;
            container.appendChild(section);
        }

        // Critical Improvements
        if (suggestions.critical_improvements && suggestions.critical_improvements.length > 0) {
            const section = document.createElement('div');
            section.className = 'ai-section';
            section.innerHTML = `<h3>Key improvements</h3>`;
            suggestions.critical_improvements.forEach(item => {
                const priority = item.priority || 'medium';
                const div = document.createElement('div');
                div.className = `ai-item ${priority}-priority`;
                div.innerHTML = `
                    <p><span class="label">${escapeHtml(item.section)}:</span> ${escapeHtml(item.issue)}</p>
                    <p class="advice">${escapeHtml(item.suggestion)}</p>
                `;
                section.appendChild(div);
            });
            container.appendChild(section);
        }

        // Keyword Suggestions
        if (suggestions.keyword_suggestions && suggestions.keyword_suggestions.length > 0) {
            const section = document.createElement('div');
            section.className = 'ai-section';
            section.innerHTML = `<h3>How to add these keywords to your CV</h3>`;
            suggestions.keyword_suggestions.forEach(item => {
                const div = document.createElement('div');
                div.className = 'ai-item';
                div.innerHTML = `
                    <p><span class="label">"${escapeHtml(item.keyword)}"</span> Add to: ${escapeHtml(item.where_to_add)}</p>
                    <p>${escapeHtml(item.how_to_add)}</p>
                `;
                section.appendChild(div);
            });
            container.appendChild(section);
        }

        // Rewrite Suggestions
        if (suggestions.rewrite_suggestions && suggestions.rewrite_suggestions.length > 0) {
            const section = document.createElement('div');
            section.className = 'ai-section';
            section.innerHTML = `<h3>Section rewrite suggestions</h3>`;
            suggestions.rewrite_suggestions.forEach(item => {
                const div = document.createElement('div');
                div.className = 'ai-item';
                div.innerHTML = `
                    <p><span class="label">${escapeHtml(item.section)}:</span> ${escapeHtml(item.current_issue)}</p>
                    <p class="advice">${escapeHtml(item.suggested_approach)}</p>
                `;
                section.appendChild(div);
            });
            container.appendChild(section);
        }

        // Quick wins
        if (suggestions.quick_wins && suggestions.quick_wins.length > 0) {
            const section = document.createElement('div');
            section.className = 'ai-section';
            section.innerHTML = `
                <h3>Quick wins</h3>
                ${suggestions.quick_wins.map(win => `<div class="ai-item"><p>${escapeHtml(sanitizeAIText(win))}</p></div>`).join('')}
            `;
            container.appendChild(section);
        }

        if (!container.children.length) {
            container.innerHTML = '<p class="no-keywords">No extra suggestions for this scan.</p>';
        }
    }

    function renderCoverLetterPoints(suggestions) {
        const card = document.getElementById('coverLetterCard');
        const container = document.getElementById('coverLetterPoints');
        const copyBtn = document.getElementById('copyCoverLetterBtn');
        if (!card || !container) return;

        const points = (suggestions && suggestions.cover_letter_points) || [];
        if (!points.length) {
            card.style.display = 'none';
            return;
        }

        card.style.display = 'block';
        container.innerHTML = points.map((point, i) => `
            <div class="cover-point">
                <span class="cover-point-num">${i + 1}</span>
                <p class="cover-point-text">${escapeHtml(point)}</p>
            </div>
        `).join('');

        // Copy handler
        if (copyBtn) {
            copyBtn.onclick = function () {
                const text = points.map((p, i) => `${i + 1}. ${p}`).join('\n\n');
                const fullText = 'Cover Letter Key Points (from ResumeRadar)\n' + '='.repeat(45) + '\n\n' + text;
                ResumeRadarScan.copyText(fullText).then(copied => copied
                    ? showToast('Cover letter points copied!')
                    : showToast('Could not copy. Try selecting the text manually', true));
            };
        }
    }

    // ============================================================
    // COVER LETTER GENERATOR
    // ============================================================
    (function initCoverLetterGenerator() {
        const btn = document.getElementById('generateCoverLetterBtn');
        if (!btn) return;

        // A letter goes with the next scan, even if it is still being written: that scan may be
        // another job or another person's CV. It stays, with any edits, only after "Rescan my
        // updated CV" for the same job.
        let letterJob = '';
        let run = 0; // goes up when a letter being written is no longer wanted

        function showWriting(on) {
            document.getElementById('coverLetterLoading').style.display = on ? 'flex' : 'none';
            btn.disabled = on;
            btn.querySelector('.cl-btn-text').textContent = on ? 'Writing...' : 'Write a first draft';
        }

        document.addEventListener('rr:new-scan', () => {
            const output = document.getElementById('coverLetterOutput');
            const hasLetter = btn.disabled || output.style.display === 'block'; // being written, or shown
            const sameCv = rescanningSameCv;
            rescanningSameCv = false;
            if (sameCv && hasLetter && letterJob === lastJobText) return;
            run += 1;
            output.style.display = 'none';
            document.getElementById('coverLetterBody').textContent = '';
            document.getElementById('coverLetterError').style.display = 'none';
            showWriting(false);
        });

        btn.addEventListener('click', async () => {
            const output = document.getElementById('coverLetterOutput');
            const errorDiv = document.getElementById('coverLetterError');
            const body = document.getElementById('coverLetterBody');
            // isNote: about a letter that was written, so not in the error style.
            const showMessage = (message, isNote = false) => {
                errorDiv.className = isNote ? 'cl-note' : 'cl-error';
                errorDiv.style.display = 'block';
                announce(errorDiv, message);
            };

            // The CV and job description of the report on screen
            const resumeText = lastScanData && lastScanData.resume_text;
            const jobDesc = lastJobText;

            if (!resumeText || !jobDesc) {
                showMessage('Please complete a scan first so we have your CV and job description.');
                return;
            }

            // Show loading, hide others
            const thisRun = run += 1;
            letterJob = jobDesc;
            showWriting(true);
            output.style.display = 'none';
            errorDiv.style.display = 'none';
            trackEvent('cover_letter_started');

            let answered = false;
            try {
                const resp = await fetch('/api/generate/cover-letter', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ resume_text: resumeText, job_description: jobDesc }),
                });

                answered = true;
                const data = await resp.json();
                if (thisRun !== run) return;

                if (!resp.ok || data.error) {
                    // Show the server's own text: a 429 can be the daily cap or
                    // the per-minute limit, and the server says which.
                    let message = data.error || 'Something went wrong. Please try again.';
                    // A 503 is the AI budget; a 500 with the tool's own error is
                    // a failed AI call. Either way the rest of the report is
                    // whole, so say what still works. The route's catch-all 500
                    // ("Something went wrong") is not about AI, so it is left as is.
                    const aiFailed = resp.status === 503 || (resp.status === 500 && data.error && !/^Something went wrong/.test(data.error));
                    // The note under the button already says it when it shows.
                    const letterNote = document.getElementById('coverLetterAiNote');
                    if (aiFailed && (!letterNote || letterNote.hidden)) message += ' The cover letter key points above work without AI.';
                    showMessage(message);
                    return;
                }

                // AI is back, so the "AI was not available" note no longer holds.
                const letterNote = document.getElementById('coverLetterAiNote');
                if (letterNote) letterNote.hidden = true;

                // Render cover letter — escape BEFORE converting newlines to markup
                body.innerHTML = escapeHtml(data.cover_letter).replace(/\n\n/g, '</p><p>').replace(/\n/g, '<br>');
                body.innerHTML = '<p>' + body.innerHTML + '</p>';
                output.style.display = 'block';
                if (data.note) showMessage(data.note, true);

                // Copy handler
                document.getElementById('copyCoverLetterFull').onclick = () => {
                    const text = body.innerText;
                    ResumeRadarScan.copyText(text).then(copied => copied
                        ? showToast('Cover letter copied!')
                        : showToast('Could not copy. Try selecting the text manually', true));
                };

                // Download handler
                document.getElementById('downloadCoverLetterTxt').onclick = () => {
                    const text = body.innerText;
                    const blob = new Blob([text], { type: 'text/plain' });
                    const url = URL.createObjectURL(blob);
                    const a = document.createElement('a');
                    a.href = url;
                    a.download = 'cover-letter.txt';
                    a.click();
                    URL.revokeObjectURL(url);
                    showToast('Cover letter downloaded!');
                };
            } catch (err) {
                if (thisRun !== run) return;
                showMessage(answered
                    ? 'The cover letter could not be written. Please try again in a moment.'
                    : 'Network error. Please check your connection and try again.');
            } finally {
                if (thisRun === run) {
                    showWriting(false);
                    // Disabling the button dropped keyboard focus to the top of the page.
                    if (document.activeElement === document.body) btn.focus({ preventScroll: true });
                }
            }
        });
    })();

    // A tick, cross or "!" with the same meaning in words for screen readers.
    function mark(kind, symbol, meaning) {
        return `<span class="mark mark-${kind}" aria-hidden="true">${symbol}</span><span class="sr-only">${meaning}: </span>`;
    }

    function renderATSFormatting(ats) {
        const container = document.getElementById('atsFormatting');
        container.innerHTML = '';

        // Contact info check
        const contactInfo = ats.has_contact_info;
        const contactDiv = document.createElement('div');
        contactDiv.className = 'contact-check';
        contactDiv.innerHTML = `
            <span class="contact-item ${contactInfo.email ? 'found' : 'missing'}">
                ${contactInfo.email ? mark('good', '✓', 'Found') : mark('bad', '✕', 'Not found')} Email
            </span>
            <span class="contact-item ${contactInfo.phone ? 'found' : 'missing'}">
                ${contactInfo.phone ? mark('good', '✓', 'Found') : mark('bad', '✕', 'Not found')} Phone
            </span>
            <span class="contact-item ${contactInfo.linkedin ? 'found' : 'missing'}">
                ${contactInfo.linkedin ? mark('good', '✓', 'Found') : mark('bad', '✕', 'Not found')} LinkedIn
            </span>
        `;
        container.appendChild(contactDiv);

        // Issues
        if (ats.issues && ats.issues.length > 0) {
            ats.issues.forEach(issue => {
                const icons = { critical: mark('bad', '✕', 'Problem'), warning: mark('warn', '!', 'Warning') };
                const div = document.createElement('div');
                div.className = `ats-issue ${issue.type}`;
                div.innerHTML = `
                    ${icons[issue.type] || mark('good', 'i', 'Note')}
                    <div class="ats-issue-content">
                        <div class="ats-issue-title">${escapeHtml(issue.message)}</div>
                        <div class="ats-issue-detail">${escapeHtml(issue.detail)}</div>
                    </div>
                `;
                container.appendChild(div);
            });
        } else {
            const success = document.createElement('div');
            success.className = 'ats-issue success';
            success.innerHTML = `
                ${mark('good', '✓', 'Passed')}
                <div class="ats-issue-content">
                    <div class="ats-issue-title">No major ATS formatting issues detected</div>
                    <div class="ats-issue-detail">Your CV structure looks good for ATS systems.</div>
                </div>
            `;
            container.appendChild(success);
        }

        // Tips
        if (ats.tips && ats.tips.length > 0) {
            const tipsDiv = document.createElement('div');
            tipsDiv.className = 'ats-tips';
            tipsDiv.innerHTML = `
                <h3>Tips</h3>
                ${ats.tips.map(t => `<div class="ats-tip">${escapeHtml(t)}</div>`).join('')}
            `;
            container.appendChild(tipsDiv);
        }
    }

    // ============================================================
    // SCAN HISTORY (localStorage)
    // ============================================================
    const HISTORY_KEY = 'resumeradar_scan_history';
    const MAX_HISTORY = 20;
    let unsavedScanId = null; // the last scan the browser would not save

    function saveScanToHistory(data) {
        if (showingExample) return; // not the visitor's own scan
        try {
            const history = getScanHistory();
            if (history.some(entry => entry.id === currentScanId)) return;

            // Label the entry with the job title: the first line of the job description.
            const jdSnippet = ResumeRadarScan.jobTitle(lastJobText);

            const entry = {
                id: currentScanId,
                jobKey: activeJobKey,
                scoreVersion: data.score_version || '2',
                date: new Date().toISOString(),
                score: Number.isFinite(data.match_score) ? Math.round(data.match_score) : null,
                matched: data.total_matched,
                missing: data.total_missing,
                total: data.total_job_keywords,
                jdSnippet: jdSnippet,
            };

            history.unshift(entry); // newest first
            if (history.length > MAX_HISTORY) history.length = MAX_HISTORY;
            localStorage.setItem(HISTORY_KEY, JSON.stringify(history));
        } catch (e) {
            // localStorage is full or blocked. The history card says so if it shows.
            unsavedScanId = currentScanId;
        }
    }

    function getScanHistory() {
        try {
            const entries = JSON.parse(localStorage.getItem(HISTORY_KEY) || '[]');
            return Array.isArray(entries) ? entries.filter(entry => entry && typeof entry.jdSnippet === 'string') : [];
        } catch (e) {
            return [];
        }
    }

    function renderScanHistory() {
        const card = document.getElementById('scanHistoryCard');
        const chart = document.getElementById('historyChart');
        const list = document.getElementById('historyList');
        const clearBtn = document.getElementById('clearHistoryBtn');
        if (!card || !chart || !list) return;

        const history = getScanHistory();

        // Show the card from one saved scan, so that scan can be cleared.
        if (history.length === 0) {
            card.style.display = 'none';
            return;
        }

        card.style.display = 'block';

        // --- Mini bar chart (last 10 scans, oldest to newest) ---
        // "This job" is the scan on screen, not the newest one saved: another tab may have
        // saved a later scan, and this one may not be saved at all (#146).
        const current = history.find(entry => entry.id === currentScanId);
        const chartData = !current ? [] : history.slice(history.indexOf(current))
            .filter(entry => ResumeRadarScan.scoreDelta(current, entry) !== null).slice(0, 10).reverse();
        chart.innerHTML = !current ? (unsavedScanId !== currentScanId ? '' :
            '<p>This scan could not be saved to your history. Clearing your history may make room for the next one.</p>') : `
            <p class="history-chart-title">This job: ${escapeHtml(ResumeRadarScan.jobTitle(current.jdSnippet))}</p>
            ${chartData.length < 2 ? '' : `<div class="history-bars">
                ${chartData.map((entry, i) => {
                    let barColor = entry.score >= 75 ? 'var(--success)' : entry.score >= 50 ? 'var(--warning)' : 'var(--danger)';
                    const isLatest = i === chartData.length - 1;
                    return `
                        <div class="history-bar-wrap ${isLatest ? 'latest' : ''}" title="${entry.score}%, ${ResumeRadarScan.dateTimeText(entry.date)}">
                            <span class="history-bar-score">${entry.score}%</span>
                            <div class="history-bar" style="--score: ${Math.max(4, entry.score) / 100}; background: ${barColor};"></div>
                        </div>
                    `;
                }).join('')}
            </div>`}
            ${Number.isFinite(current.score) ? _trendIndicator(chartData) : ''}
        `;

        // --- History list (last 5) ---
        const recent = history.slice(0, 5);
        list.innerHTML = '<p class="history-list-title">Recent scans, all jobs</p>' + recent.map((entry, i) => {
            const timeStr = ResumeRadarScan.dateTimeText(entry.date);
            const snippet = ResumeRadarScan.jobTitle(entry.jdSnippet);
            let scoreColor = entry.score >= 75 ? 'var(--success)' : entry.score >= 50 ? 'var(--warning)' : 'var(--danger)';

            let delta = '';
            const previous = history.slice(history.indexOf(entry) + 1).find(other => ResumeRadarScan.scoreDelta(entry, other) !== null);
            const diff = ResumeRadarScan.scoreDelta(entry, previous);
            if (diff > 0) delta = `<span class="history-delta positive">+${diff} points</span>`;
            else if (diff < 0) delta = `<span class="history-delta negative">${diff} points</span>`;

            return `
                <div class="history-entry">
                    <div class="history-entry-score" style="color: ${scoreColor};">${ResumeRadarScan.scoreText(entry.score)} ${delta}</div>
                    <div class="history-entry-detail">
                        <span class="history-entry-snippet">${escapeHtml(snippet)}</span>
                        <span class="history-entry-time">${timeStr}</span>
                    </div>
                </div>
            `;
        }).join('');

        // Clear button handler
        if (clearBtn) {
            clearBtn.onclick = function () {
                localStorage.removeItem(HISTORY_KEY);
                card.style.display = 'none';
                // The card going away shows it worked. Screen readers need to be told.
                announce(document.getElementById('toastLive'), 'Scan history cleared');
            };
        }
    }

    function _trendIndicator(chartData) {
        if (chartData.length < 2) return '<p class="history-trend neutral">Scan a revision against the same job to compare keyword coverage.</p>';
        const first = chartData[0].score;
        const last = chartData[chartData.length - 1].score;
        const diff = last - first;
        if (diff > 5) return `<div class="history-trend positive">Up ${diff} points across revisions for this job.</div>`;
        if (diff < -5) return `<div class="history-trend negative">Down ${Math.abs(diff)} points for this job. Review the changes before adding any claims.</div>`;
        return `<div class="history-trend neutral">Score is holding steady. Check the missing keywords for your next edit.</div>`;
    }

    // ============================================================
    // HELPERS
    // ============================================================
    // Waiting state: a progress panel takes the place of the form. The steps
    // tick off on a timer (the server sends one answer, not progress events).
    const PROGRESS_STEP_DELAYS = [0, 2000, 5000];
    const SLOW_SCAN_AFTER = 25000;
    const PROGRESS_NOTE = 'Usually about 20 seconds.';
    let loadingTimers = [];

    function setProgressStep(active) {
        scanProgress.querySelectorAll('.scan-progress-steps li').forEach((li, i) => {
            li.classList.toggle('done', i < active);
            li.classList.toggle('active', i === active);
        });
    }

    function setLoading(loading) {
        scanBtn.disabled = loading;
        scanForm.classList.toggle('is-scanning', loading);
        loadingTimers.forEach(t => clearTimeout(t));
        loadingTimers = [];
        if (!scanProgress) return;
        scanProgress.hidden = !loading;
        const note = document.getElementById('scanProgressNote');
        note.textContent = PROGRESS_NOTE;
        if (!loading) return;
        PROGRESS_STEP_DELAYS.forEach((delay, i) => {
            loadingTimers.push(setTimeout(() => setProgressStep(i), delay));
        });
        loadingTimers.push(setTimeout(() => {
            note.textContent = 'This is taking longer than usual. Still working on it.';
        }, SLOW_SCAN_AFTER));
        // A short wait, so a scan that fails at once never starts this smooth scroll:
        // it would carry on after the error message has been focused and scroll it away.
        loadingTimers.push(setTimeout(() => {
            scanProgress.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }, 150));
    }

    // Put text into a live region a moment after it is shown, so screen readers
    // notice the change even when the region has just been unhidden.
    // The newest text wins: without the clearTimeout, a quick failure was followed by
    // "Generating PDF..." for a moment.
    const announceTimers = new Map();
    function announce(region, msg) {
        if (!region) return;
        region.textContent = '';
        clearTimeout(announceTimers.get(region));
        announceTimers.set(region, setTimeout(() => { region.textContent = msg; }, 50));
    }

    // focusEl: the field the error is about. Without one, focus moves to the message
    // itself, because a disabled Scan button has usually dropped focus to the page.
    function showError(msg, focusEl) {
        uploadError.hidden = true;
        errorMessage.style.display = 'block';
        if (focusEl) {
            announce(errorMessage, msg);
            focusEl.focus();
        } else {
            // Moving focus to the message reads it, so fill it in before focusing.
            errorMessage.textContent = msg;
            // An instant scroll first, so a smooth scroll still running from the
            // progress panel can't carry the message off screen after it is focused.
            errorMessage.scrollIntoView({ block: 'center', behavior: 'instant' });
            errorMessage.focus({ preventScroll: true });
        }
    }

    // Errors about the CV file sit beside the upload box, not below the Scan button.
    function showUploadError(msg, focusEl) {
        errorMessage.style.display = 'none';
        uploadError.hidden = false;
        announce(uploadError, msg);
        if (!focusEl) return;
        // An instant scroll first, as in showError.
        uploadError.scrollIntoView({ block: 'center', behavior: 'instant' });
        focusEl.focus({ preventScroll: true });
    }

    function hideError() {
        errorMessage.style.display = 'none';
        uploadError.hidden = true;
    }
});

