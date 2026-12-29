// Clinic page (templates/clinic.html). Small, no libraries. Every value from
// the server or the visitor goes in with textContent, never as HTML.
(function () {
    'use strict';
    var $ = function (id) { return document.getElementById(id); };
    var TIMEOUT_MS = 90000;
    var BUSY_RETRIES = 20;  // about 2 to 3 minutes in the queue

    // Short sample adverts for people who haven't found a job yet. Marked as samples.
    var SAMPLES = {
        ai: 'SAMPLE ADVERT. Junior AI / Machine Learning Practitioner. We are looking for an entry-level practitioner to help build and test AI features. You will prepare and clean data, evaluate models, write prompts for generative AI tools, document results and explain them to non-technical colleagues. Requirements: Python, SQL, basic machine learning concepts (training, evaluation, overfitting), experience with a generative AI tool, good communication. Nice to have: a cloud certification, experience with data visualisation, a portfolio of projects.',
        ba: 'SAMPLE ADVERT. Business Analyst (graduate or junior). You will gather requirements from stakeholders, map current and future processes, write user stories with acceptance criteria and support testing. Requirements: requirements elicitation, process modelling (BPMN or similar), stakeholder management, Excel, clear written and spoken communication. Nice to have: SQL, Jira or a similar tool, Agile or Scrum experience, a business analysis certification.',
        security: 'SAMPLE ADVERT. Information Security Analyst (ISO 27001). You will help run the information security management system, keep the risk register, collect evidence for internal audits, review access controls and support staff awareness training. Requirements: knowledge of ISO/IEC 27001 controls, risk assessment, policy writing, attention to detail, communication. Nice to have: Lead Implementer or Lead Auditor certification, experience with an audit or GRC tool, incident response basics.'
    };

    function show(el, on) { el.hidden = !on; }
    function text(el, value) { el.textContent = value == null ? '' : String(value); }
    function li(list, value) { var item = document.createElement('li'); text(item, value); list.appendChild(item); return item; }

    // ---- Code ----
    $('codeForm').addEventListener('submit', function (e) {
        e.preventDefault();
        var code = $('clinicCode').value.trim();
        var err = $('codeError');
        if (!code) { text(err, 'Type the code from the screen.'); show(err, true); return; }
        $('codeBtn').disabled = true;
        show(err, false);
        fetch('/api/clinic/enter', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ code: code }), credentials: 'same-origin' })
            .then(function (r) { return r.json().catch(function () { return null; }).then(function (d) { return { ok: r.ok && !!d, d: d }; }); })
            .then(function (res) {
                if (res.ok) { show($('codeStep'), false); show($('scanStep'), true); $('jobDescription').focus(); }
                else { text(err, (res.d && res.d.error) || 'Your code could not be checked. Please try again.'); show(err, true); }
            })
            .catch(function () { text(err, 'No connection. Check your Wi-Fi or data and try again.'); show(err, true); })
            .then(function () { $('codeBtn').disabled = false; });
    });

    // ---- Sample advert ----
    $('sampleBtn').addEventListener('click', function () {
        var picked = document.querySelector('input[name=role]:checked');
        $('jobDescription').value = SAMPLES[picked ? picked.value : 'ba'];
        $('jobDescription').focus();
    });

    // ---- Progress ----
    // held: waiting in the queue, so no step is under way and none is marked.
    var QUEUED = "The clinic is busy. You're in the queue; trying again in a moment.";
    var RETRYING = 'Trying again now. This can take up to a minute.';
    var VERY_BUSY = 'The clinic is very busy. Wait a minute, then try again.';
    var REWRITE_FAILED = 'The Canva-ready version could not be made. Please try again.';
    var stepTimer = null;
    function progress(on, message, held) {
        show($('progress'), on);
        clearInterval(stepTimer);
        if (!on) return;
        text($('progressText'), message || 'Working on it…');
        var steps = document.querySelectorAll('.steps li');
        var i = held ? -1 : 0;
        function mark() {
            for (var k = 0; k < steps.length; k++) {
                steps[k].className = k < i ? 'done' : (k === i ? 'now' : '');
            }
        }
        mark();
        if (held) return;
        stepTimer = setInterval(function () { if (i < steps.length - 1) { i++; mark(); } }, 6000);
    }

    function fail(message, canRetry) {
        progress(false);
        text($('scanErrorText'), message);
        show($('retryBtn'), !!canRetry);
        show($('scanError'), true);
        $('scanError').focus();
    }

    function openFallback() { $('fallback').open = true; }

    // ---- Requests with a timeout and a queue for "busy". A timeout or a
    // dropped connection is not retried by itself: the server may already
    // have counted the go and paid for the AI call, so the person chooses.
    // say.queued() shows that it is waiting for its next try, say.retrying() that
    // the try is under way (the page can't tell yet if it got in). say.stale() is
    // true once nobody is waiting for the answer, so no more tries are sent.
    // say.beforeTry(signal) can get the body ready, or stop the try. ----
    function send(url, options, say) {
        var busyLeft = BUSY_RETRIES;
        return new Promise(function (resolve, reject) {
            function attempt() {
                if (say.stale && say.stale()) { resolve({ ok: false, status: 0, d: {} }); return; }
                var ctrl = window.AbortController ? new AbortController() : null;
                var timer = setTimeout(function () { if (ctrl) ctrl.abort(); }, TIMEOUT_MS);
                // Not at once, or a quick "still busy" would make the message flicker.
                var retrying = busyLeft < BUSY_RETRIES ? setTimeout(say.retrying, 2000) : null;
                var opts = Object.assign({ credentials: 'same-origin' }, options);
                if (ctrl) opts.signal = ctrl.signal;
                Promise.resolve(say.beforeTry && say.beforeTry(opts.signal)).then(function () { return fetch(url, opts); }).then(function (r) {
                    clearTimeout(timer); clearTimeout(retrying);
                    return r.json().catch(function () { return null; }).then(function (d) {
                        // An answer that isn't ours (a gateway's error page) is a fault, not a result.
                        if (!d) { resolve({ ok: false, status: 500, d: {} }); return; }
                        if (r.status === 503 && d.busy && busyLeft > 0) {
                            busyLeft--; say.queued();
                            setTimeout(attempt, 4000 + Math.random() * 5000);
                            return;
                        }
                        resolve({ ok: r.ok, status: r.status, d: d });
                    });
                }).catch(function (err) {
                    clearTimeout(timer); clearTimeout(retrying);
                    reject(err.message === 'file unreadable' ? err : new Error('network'));
                });
            }
            attempt();
        });
    }

    function handleProblem(res) {
        var d = res.d || {};
        if (d.reenter) {
            show($('scanStep'), false); show($('codeStep'), true);
            text($('codeError'), d.error); show($('codeError'), true);
            $('clinicCode').focus();
            return;
        }
        if (d.limit) { openFallback(); fail(d.error, false); return; }
        if (d.busy) { openFallback(); fail(VERY_BUSY, true); return; }
        fail(d.error || 'Your CV could not be checked. Please try again.', res.status >= 500);
        if (res.status >= 500) openFallback();
    }

    // ---- Scan ----
    $('resumeFile').addEventListener('change', function () {
        var file = this.files[0];
        var tooLarge = !!file && file.size > 5 * 1024 * 1024;
        if (tooLarge) this.value = '';
        text($('fileError'), tooLarge ? 'Your CV is too large. Please choose a file under 5MB or paste your CV text.' : '');
        show($('fileError'), tooLarge);
    });

    // A chosen file is sent instead of the text, so newer text must replace it.
    $('resumeText').addEventListener('input', function () {
        if (this.value.trim()) $('resumeFile').value = '';
    });

    // Browsers can't send a file that was edited, moved or deleted after it was
    // chosen. Chromium fails the request as if there were no connection, and
    // Firefox sends a broken one. Reading the whole file first finds out, and
    // the copy it read is what gets sent.
    function readCV(file, signal) {
        return new Promise(function (resolve, reject) {
            var reader = new FileReader();
            reader.onload = function () { resolve(new Blob([reader.result], { type: file.type })); };
            // Offline, a file kept in the cloud can't be read either, so that is a connection problem.
            reader.onerror = function () { reject(new Error(navigator.onLine === false ? 'offline' : 'file unreadable')); };
            reader.onabort = function () { reject(new Error('too slow')); };
            if (signal) signal.addEventListener('abort', function () { reader.abort(); });
            reader.readAsArrayBuffer(file);
        });
    }

    var last = null;
    function scan() {
        var jd = $('jobDescription').value.trim();
        var cv = $('resumeText').value.trim();
        var file = $('resumeFile').files[0];
        // Chinese and Japanese have no spaces to count, so the server checks those.
        if (jd.split(/\s+/).length < 10 && !/[\u3040-\u30ff\u3400-\u9fff]/.test(jd)) { fail('Please paste the full job advert first.', false); $('jobDescription').focus(); return; }
        if (!cv && !file) { fail('Please paste your CV or choose a file.', false); $('resumeText').focus(); return; }
        var role = document.querySelector('input[name=role]:checked');
        var form = new FormData();
        form.append('job_description', jd);
        form.append('role', role ? role.value : '');
        if (!file) form.append('resume_text', cv);

        show($('scanError'), false); show($('fileError'), false); show($('results'), false);
        $('scanBtn').disabled = true;
        progress(true, 'Checking your CV…');
        send('/api/clinic/scan', { method: 'POST', body: form },
            { queued: function () { progress(true, QUEUED, true); }, retrying: function () { progress(true, RETRYING); },
                // Before every try, so a scan that waited in the queue can't send an old version.
                beforeTry: file && function (signal) {
                    return readCV(file, signal).then(function (copy) { form.set('resume_file', copy, file.name); });
                } })
            .then(function (res) {
                progress(false);
                if (!res.ok) {
                    // A refused file can't work a second time. Drop it, or it
                    // would be sent again in place of the text they paste.
                    var refused = file && (res.status === 413 || res.d.bad_file);
                    if (refused && $('resumeFile').files[0] === file) $('resumeFile').value = '';
                    handleProblem(res);
                    return;
                }
                last = { cv: res.d.resume_text, jd: jd, role: role ? role.value : '' };
                render(res.d);
            })
            .catch(function (err) {
                if (err.message === 'file unreadable') {
                    // The same file can't work a second time.
                    if ($('resumeFile').files[0] === file) $('resumeFile').value = '';
                    fail('Your CV file could not be read. It may have been changed, moved or deleted. Please choose it again or paste your CV text.', false);
                    return;
                }
                openFallback();
                fail(err.message === 'network' ? 'No connection, or the connection is too slow. Your text is still here: try again.' : 'Your CV could not be checked. Your text is still here: try again.', true);
            })
            .then(function () { $('scanBtn').disabled = false; });
    }
    $('scanForm').addEventListener('submit', function (e) { e.preventDefault(); scan(); });
    $('retryBtn').addEventListener('click', scan);

    function render(d) {
        text($('scoreValue'), d.match_score == null ? 'Not scored' : Math.round(d.match_score) + '%');
        text($('scoreNote'), d.score_explanation);
        var ai = d.ai_suggestions || {};
        text($('aiSummary'), ai.summary);
        show($('aiNote'), !ai.ai_powered || !!ai.partial_note);
        text($('aiNote'), ai.ai_powered ? ai.partial_note : 'AI suggestions are not available right now, so these are rule-based tips.');

        var fixes = $('fixList'); fixes.textContent = '';
        (d.ranked_fixes || []).forEach(function (f) {
            var item = document.createElement('li');
            var head = document.createElement('strong');
            text(head, f.title || f.display || f.keyword || '');
            item.appendChild(head);
            if (f.suggestion) { item.appendChild(document.createTextNode(': ' + f.suggestion)); }
            fixes.appendChild(item);
        });
        (ai.critical_improvements || []).forEach(function (c) {
            if (c && c.suggestion) li(fixes, (c.section ? c.section + ': ' : '') + c.suggestion);
        });

        var missing = $('missingList'); missing.textContent = '';
        var shown = d.keyword_display || {};
        var miss = d.missing_keywords || {};
        ['technical_skills', 'certifications', 'soft_skills'].forEach(function (cat) {
            (miss[cat] || []).forEach(function (k) { li(missing, shown[k] || k); });
        });
        show($('missingCard'), missing.children.length > 0);

        var wins = $('winsList'); wins.textContent = '';
        (ai.quick_wins || []).forEach(function (w) { li(wins, w); });
        show($('winsCard'), wins.children.length > 0);

        $('rewrite').textContent = ''; show($('rewrite'), false); text($('rewriteStatus'), '');
        $('rewriteBtn').disabled = false;
        show($('results'), true);
        $('resultsTitle').focus();
    }

    $('againBtn').addEventListener('click', function () {
        show($('results'), false);
        $('jobDescription').value = '';
        $('jobDescription').focus();
    });

    // ---- Canva-ready version ----
    // Resolves to true only when the text was copied.
    function copyText(value) {
        if (!navigator.clipboard || !navigator.clipboard.writeText) return Promise.resolve(false);
        return navigator.clipboard.writeText(value).then(function () { return true; }, function () { return false; });
    }

    function copyButton(getText, label) {
        var b = document.createElement('button');
        b.type = 'button';
        text(b, 'Copy ' + label);
        var timer = null;
        b.addEventListener('click', function () {
            text($('copyStatus'), '');
            copyText(getText()).then(function (copied) {
                clearTimeout(timer);
                text(b, copied ? 'Copied' : 'Could not copy. Select the text');
                text($('copyStatus'), b.textContent); // a new button name on its own is not read out
                if (copied) timer = setTimeout(function () { text(b, 'Copy ' + label); }, 2000);
            });
        });
        return b;
    }

    function addSection(box, title, body) {
        var sec = document.createElement('div'); sec.className = 'section';
        var head = document.createElement('div'); head.className = 'section-head';
        var h = document.createElement('h4'); text(h, title);
        var pre = document.createElement('pre'); text(pre, body);
        head.appendChild(h); head.appendChild(copyButton(function () { return pre.textContent; }, title.toLowerCase()));
        sec.appendChild(head); sec.appendChild(pre); box.appendChild(sec);
    }

    $('rewriteBtn').addEventListener('click', function () {
        if (!last) return;
        var btn = $('rewriteBtn');
        var asked = last;
        // A new scan can finish first. This version is then for another job, so drop it.
        var stale = function () { return asked !== last; };
        var say = function (message) { if (!stale()) text($('rewriteStatus'), message); };
        btn.disabled = true;
        say('Laying out your CV… this takes up to a minute.');
        send('/api/clinic/rewrite', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ resume_text: last.cv, job_description: last.jd, role: last.role }) },
            { queued: function () { say(QUEUED); }, retrying: function () { say(RETRYING); }, stale: stale })
            .then(function (res) {
                if (stale()) return;
                if (!res.ok) {
                    if (res.d && res.d.reenter) { say(''); handleProblem(res); return; }
                    say(res.d && res.d.busy ? VERY_BUSY : (res.d && res.d.error) || REWRITE_FAILED);
                    return;
                }
                var s = res.d.sections || {};
                var box = $('rewrite'); box.textContent = '';
                if (s.summary) addSection(box, 'Summary', s.summary);
                if (s.skills && s.skills.length) addSection(box, 'Skills', s.skills.join('\n'));
                if (s.experience && s.experience.length) {
                    addSection(box, 'Experience', s.experience.map(function (r) {
                        return [r.heading].concat((r.bullets || []).map(function (b) { return '• ' + b; })).join('\n');
                    }).join('\n\n'));
                }
                if (s.education && s.education.length) addSection(box, 'Education', s.education.join('\n'));
                say((res.d.note ? res.d.note + ' ' : '') + 'Check every line is true before you use it. Add your name and contact details in Canva.');
                show(box, true);
            })
            .catch(function (e) { say(e.message === 'network' ? 'No connection. Please try again.' : REWRITE_FAILED); })
            .then(function () { if (!stale()) btn.disabled = false; });
    });

    // ---- Fallback prompt ----
    $('copyPrompt').addEventListener('click', function () {
        copyText($('fallbackPrompt').textContent).then(function (copied) {
            text($('copyPromptStatus'), copied ? 'Copied.' : 'Could not copy. Select the text and copy it.');
        });
    });
}());
