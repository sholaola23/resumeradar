/**
 * Referral loop: share buttons, job-description links and ?ref= counting.
 * No accounts and no identity: only daily totals per event reach the server,
 * and a shared job description travels in the URL fragment, which browsers
 * never send to a server. A CV is never part of any link.
 */
(function () {
    'use strict';
    const utils = window.ResumeRadarScan;
    const BASE = 'https://resumeradar.sholastechnotes.com';
    const canNativeShare = typeof navigator.share === 'function';

    function track(eventName) {
        if (typeof window._rr_trackEvent === 'function') return window._rr_trackEvent(eventName);
        try {
            navigator.sendBeacon('/api/event', new Blob([JSON.stringify({event: eventName})], {type: 'application/json'}));
        } catch (e) { /* best-effort */ }
    }

    // Count an arrival from a shared link once per browser session.
    try {
        const ref = utils.refSource(location.search);
        if (ref && !sessionStorage.getItem('resumeradar_ref')) {
            sessionStorage.setItem('resumeradar_ref', ref);
            track('ref_visit_' + ref);
        }
    } catch (e) { /* storage blocked: skip the count, never the page */ }

    function say(origin, message) {
        const scope = origin.closest('.share-card, .share-prompt, .share-page') || document;
        const status = scope.querySelector('[data-share-status]');
        if (status) status.textContent = message;
    }

    // Returns false only when the user's device refused; a cancelled share sheet is not an error.
    async function nativeShare(data) {
        try {
            await navigator.share(data);
            return true;
        } catch (e) {
            return e && e.name === 'AbortError';
        }
    }

    async function shareSite(button) {
        const channel = button.dataset.share;
        const group = button.closest('[data-share-ref]');
        const url = utils.shareUrl(BASE, group ? group.dataset.shareRef : channel);
        const text = utils.shareMessage();
        track('share_clicked');
        if (channel === 'native') {
            if (!(await nativeShare({title: 'ResumeRadar', text, url}))) say(button, 'Sharing is not available here. Use Copy link instead.');
        } else if (channel === 'whatsapp') {
            window.open('https://wa.me/?text=' + encodeURIComponent(text + '\n\n' + url), '_blank', 'noopener');
        } else if (channel === 'linkedin') {
            window.open('https://www.linkedin.com/sharing/share-offsite/?url=' + encodeURIComponent(url), '_blank', 'noopener');
        } else {
            say(button, (await utils.copyText(url)) ? 'Link copied. Paste it to someone who is job hunting.' : 'Could not copy. The link is ' + url);
        }
    }

    async function shareJob(button) {
        const field = document.getElementById('jobDescription');
        const job = field ? field.value.trim() : '';
        // Chinese and Japanese have no spaces: two characters count as a word, as on the server.
        const characters = (job.match(/[\u3040-\u30ff\u3400-\u9fff]/g) || []).length;
        if (job.split(/\s+/).filter(Boolean).length + characters / 2 < 10) {
            say(button, 'Paste a job description into the form first.');
            return;
        }
        const url = await utils.jobLink(BASE, job);
        if (!url) {
            say(button, 'This job description is too long to fit in a link. Send your friend the job advert and the ResumeRadar link instead.');
            return;
        }
        track('job_link_created');
        const text = 'Applying for this role too? Check your CV against it for free. The link has the job description filled in.';
        if (canNativeShare && (await nativeShare({title: 'ResumeRadar', text, url}))) return;
        say(button, (await utils.copyText(url)) ? 'Job link copied. It holds the job description only, never your CV.' : 'Could not copy the link. Send your friend the job advert and the ResumeRadar link instead.');
    }

    async function copyBlock(button) {
        const source = document.getElementById(button.dataset.copyTarget);
        if (!source) return;
        track('share_clicked');
        const status = document.getElementById('copyStatus');
        status.textContent = '';
        const copied = await utils.copyText(source.value || source.textContent);
        button.dataset.label = button.dataset.label || button.textContent;
        clearTimeout(Number(button.dataset.timer));
        button.textContent = copied ? 'Copied' : 'Could not copy. Select the text';
        status.textContent = button.textContent; // a new button name on its own is not read out
        if (copied) button.dataset.timer = setTimeout(() => { button.textContent = button.dataset.label; }, 2000);
    }

    if (canNativeShare) document.querySelectorAll('[data-share="native"]').forEach(button => { button.hidden = false; });

    document.addEventListener('click', event => {
        const button = event.target.closest('[data-share], [data-share-job], [data-copy-target]');
        if (!button) return;
        say(button, ''); // the last press's message is not about this one
        if (button.dataset.share) shareSite(button);
        else if ('shareJob' in button.dataset) shareJob(button);
        else copyBlock(button);
    });

    // "Job link copied" was about the last report's job.
    document.addEventListener('rr:results-rendered', () => {
        document.querySelectorAll('[data-share-status]').forEach(status => { status.textContent = ''; });
    });

    // Opened from a friend's job link: fill in the job description, never overwrite the visitor's own text.
    async function applyJobLink() {
        const field = document.getElementById('jobDescription');
        if (!field || !location.hash.startsWith('#job=')) return;
        const job = await utils.decodeJob(location.hash);
        if (!job || field.value.trim()) return;
        field.value = job;
        field.dispatchEvent(new Event('input', {bubbles: true}));
        const notice = document.getElementById('jobLinkNotice');
        if (notice) notice.hidden = false;
        track('job_link_opened');
    }
    applyJobLink();
})();
