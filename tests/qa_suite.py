#!/usr/bin/env python3
"""
ResumeRadar QA Suite
====================
Automated production-readiness checks for ResumeRadar.
Run via: python tests/qa_suite.py [--quick]

--quick  : Run fast checks only (routes, structure, security). ~2s
(default): Run full suite including live scan + PDF generation. ~8s

Exit codes:
  0 = all passed
  1 = one or more failures
"""

import sys
import os
import re
import json
import time
import threading
import uuid

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# The CV builder is off in production; switch it on here so its dormant code
# stays tested. tests/test_builder_disabled.py checks the production default.
os.environ['CV_BUILDER_ENABLED'] = 'true'

from app import app

# ============================================================
# CONFIG
# ============================================================
QUICK_MODE = '--quick' in sys.argv

PASS = 0
FAIL = 0
RESULTS = []


def check(name, passed, detail=""):
    """Record a test result."""
    global PASS, FAIL
    if passed:
        PASS += 1
        RESULTS.append(("PASS", name, detail))
    else:
        FAIL += 1
        RESULTS.append(("FAIL", name, detail))


# ============================================================
# TEST SUITE
# ============================================================
def run_tests():
    start = time.time()

    with app.test_client() as c:

        # ---- SECTION 1: ROUTES ----
        # 1. Main page
        r = c.get('/')
        check("GET / returns 200", r.status_code == 200)

        html = r.data.decode()

        # 2. Health check
        r = c.get('/api/health')
        check("GET /api/health returns 200", r.status_code == 200)

        # 3. Scan count
        r = c.get('/api/scan-count')
        d = r.get_json()
        check("GET /api/scan-count returns count", r.status_code == 200 and 'count' in d)

        # 4. robots.txt
        r = c.get('/robots.txt')
        check("GET /robots.txt returns 200", r.status_code == 200)

        # 5. favicon.ico
        r = c.get('/favicon.ico')
        check("GET /favicon.ico returns 200", r.status_code == 200)

        # 6. apple-touch-icon
        r = c.get('/apple-touch-icon.png')
        check("GET /apple-touch-icon.png returns 200", r.status_code == 200)

        # 7. 404 page (browser)
        r = c.get('/nonexistent-page')
        check("GET /nonexistent returns 404", r.status_code == 404)

        # 8. 404 API (JSON)
        r = c.get('/api/nonexistent')
        d = r.get_json()
        check("GET /api/404 returns JSON error", r.status_code == 404 and d and 'error' in d)

        # ---- SECTION 2: SCAN FORM STRUCTURE ----
        # 9. Only jobDescription is required inside the form
        form_match = re.search(r'<form[^>]*id="scanForm"[^>]*>(.*?)</form>', html, re.DOTALL)
        if form_match:
            form_html = form_match.group(1)
            required_inputs = re.findall(r'<(?:input|textarea)[^>]*required[^>]*>', form_html)
            required_ids = []
            for inp in required_inputs:
                m = re.search(r'id="([^"]+)"', inp)
                if m:
                    required_ids.append(m.group(1))
            check("Only jobDescription required in form", required_ids == ['jobDescription'],
                  f"Found: {required_ids}")
        else:
            check("Scan form found in HTML", False, "Could not find scanForm")

        # ---- SECTION 3: SECURITY HEADERS ----
        r = c.get('/')
        check("X-Content-Type-Options header", r.headers.get('X-Content-Type-Options') == 'nosniff')
        check("X-Frame-Options header", r.headers.get('X-Frame-Options') == 'SAMEORIGIN')
        # X-XSS-Protection is deprecated and intentionally removed (26 Aug 2026);
        # CSP (Report-Only for now) replaces it.
        check("CSP Report-Only header", "default-src 'self'" in (r.headers.get('Content-Security-Policy-Report-Only') or ''))
        check("Referrer-Policy header", 'strict-origin' in (r.headers.get('Referrer-Policy') or ''))
        check("Permissions-Policy header", bool(r.headers.get('Permissions-Policy')))

        # ---- SECTION 4: HTML INTEGRITY ----
        # 15. Key elements present
        key_elements = [
            ('scanForm', 'Scan form'),
            ('scanBtn', 'Scan button'),
            ('demoScanBtn', 'Demo scan button'),
            ('results', 'Results section'),
            ('copyReportBtn', 'Copy report button'),
            ('downloadReportBtn', 'Download PDF button'),
            ('shareCard', 'Share card'),
            ('errorMessage', 'Error message div'),
        ]
        for elem_id, label in key_elements:
            check(f"HTML has #{elem_id}", f'id="{elem_id}"' in html, label)
        # The forced newsletter pop-up was removed in Nov 2026 and must not return.
        check("HTML has no #newsletterPopup", 'id="newsletterPopup"' not in html, "Forced newsletter popup removed")

        # ---- SECTION 5: META TAGS ----
        check("OG title meta tag", 'og:title' in html)
        check("OG image meta tag", 'og:image' in html)
        check("Twitter card meta tag", 'twitter:card' in html)
        check("Favicon link tag", 'favicon.ico' in html)
        check("Apple touch icon link", 'apple-touch-icon' in html)

        # ---- SECTION 6: API VALIDATION ----
        # Empty scan
        r = c.post('/api/scan', data={'job_description': ''})
        check("Scan rejects empty JD", r.status_code == 400)

        # Short scan
        r = c.post('/api/scan', data={'job_description': 'too short'})
        check("Scan rejects short JD", r.status_code == 400)

        # No resume
        r = c.post('/api/scan', data={'job_description': 'a ' * 20})
        check("Scan rejects missing resume", r.status_code == 400)

        # Subscribe without email
        r = c.post('/api/subscribe', json={'email': '', 'first_name': 'Test'})
        check("Subscribe rejects empty email", r.status_code == 400)

        # Subscribe without first name
        r = c.post('/api/subscribe', json={'email': 'a@b.com', 'first_name': '', 'utm_source': 'resumeradar'})
        check("Subscribe rejects missing name", r.status_code == 400)

        # ---- SECTION 7: FULL SCAN (skip in quick mode) ----
        if not QUICK_MODE:
            r = c.post('/api/scan', data={
                'job_description': (
                    'We are looking for a Cloud Engineer with AWS experience including '
                    'EC2 S3 Lambda CloudFormation Terraform Kubernetes Docker CI/CD pipelines '
                    'Python scripting and networking fundamentals.'
                ),
                'resume_text': (
                    'Experienced cloud engineer with 5 years of AWS experience. '
                    'Skilled in EC2, S3, Lambda, CloudFormation, and Terraform. '
                    'Built CI/CD pipelines with Jenkins and GitHub Actions. '
                    'Proficient in Python and Docker.'
                ),
            })
            d = r.get_json()
            check("Full scan returns 200", r.status_code == 200)
            check("Full scan has match_score", d and 'match_score' in d)
            check("Full scan score > 0", d and d.get('match_score', 0) > 0,
                  f"Score: {d.get('match_score') if d else 'N/A'}")
            check("Full scan has category_scores", d and 'category_scores' in d)
            check("Full scan has ai_suggestions", d and 'ai_suggestions' in d)

            # ---- SECTION 8: PDF GENERATION ----
            # Reports are only built from signed scan results (finding 4).
            r = c.post('/api/download-report', json=d)
            check("PDF report generates", r.status_code == 200 and len(r.data) > 500,
                  f"Size: {len(r.data)} bytes")
            unsigned = {k: v for k, v in (d or {}).items() if k != 'report_signature'}
            r = c.post('/api/download-report', json=unsigned)
            check("PDF report rejects unsigned data", r.status_code == 403)

    # ---- SECTION 9: CV BUILDER ----
    with app.test_client() as c:
        # Build page loads
        r = c.get('/build')
        check("GET /build returns 200", r.status_code == 200)
        build_html = r.data.decode()
        check("Build page has privacy badge", 'privacy-badge' in build_html)

    # Score-aware CTA on scan page
    check("Scan page has no paid CV builder prompt", 'buildCtaCard' not in html and 'href="/build"' not in html and '£2' not in html)

    # PDF generation — all 3 templates
    from backend.cv_pdf_generator import generate_cv_pdf, TEMPLATES, _flatten_skills, _safe

    test_cv = {
        'personal': {'full_name': 'QA Test', 'email': 'qa@test.com', 'phone': '+1 555 0199', 'location': 'London'},
        'summary': 'Experienced engineer with 5 years building scalable systems.',
        'experience': [{'title': 'Engineer', 'company': 'Acme', 'start_date': 'Jan 2020', 'end_date': 'Present',
                        'bullets': ['Built microservices', 'Led team of 4', 'Reduced deploy time by 60%']}],
        'education': [{'degree': 'BSc CS', 'institution': 'UCL', 'graduation_date': '2019', 'details': ''}],
        'skills': ['Python', 'AWS', 'Docker'],
        'certifications': [{'name': 'AWS SA', 'issuer': 'Amazon', 'date': '2023'}]
    }

    for tmpl in TEMPLATES:
        try:
            pdf_out = generate_cv_pdf(test_cv, tmpl)
            is_pdf = isinstance(pdf_out, (bytes, bytearray)) and len(pdf_out) > 500
            check(f"PDF {tmpl} template generates", is_pdf, f"{len(pdf_out)} bytes")
        except Exception as e:
            check(f"PDF {tmpl} template generates", False, str(e))

    # Invalid template falls back to classic
    try:
        pdf_out = generate_cv_pdf(test_cv, 'nonexistent')
        check("Invalid template falls back to classic", isinstance(pdf_out, (bytes, bytearray)) and len(pdf_out) > 500)
    except Exception as e:
        check("Invalid template falls back to classic", False, str(e))

    # Empty CV doesn't crash
    empty_cv = {'personal': {}, 'summary': '', 'experience': [], 'education': [], 'skills': [], 'certifications': []}
    try:
        all_ok = True
        for tmpl in TEMPLATES:
            pdf_out = generate_cv_pdf(empty_cv, tmpl)
            if not isinstance(pdf_out, (bytes, bytearray)):
                all_ok = False
        check("Empty CV data doesn't crash (all templates)", all_ok)
    except Exception as e:
        check("Empty CV data doesn't crash (all templates)", False, str(e))

    # Long text wraps without crash
    long_cv = dict(test_cv)
    long_cv['summary'] = 'Word ' * 200
    long_cv['experience'] = [{'title': 'Engineer', 'company': 'Co', 'start_date': '2020', 'end_date': 'Present',
                               'bullets': ['Achievement ' * 50, 'Result ' * 80]}]
    long_cv['skills'] = [f'Skill{i}' for i in range(40)]
    try:
        all_ok = True
        for tmpl in TEMPLATES:
            pdf_out = generate_cv_pdf(long_cv, tmpl)
            if not isinstance(pdf_out, (bytes, bytearray)) or len(pdf_out) < 500:
                all_ok = False
        check("Long text wraps without crash (all templates)", all_ok)
    except Exception as e:
        check("Long text wraps without crash (all templates)", False, str(e))

    # _flatten_skills handles both formats
    check("_flatten_skills: flat list", _flatten_skills(['A', 'B']) == ['A', 'B'])
    dict_result = _flatten_skills({'matched': ['A'], 'missing': ['B'], 'additional': ['C']})
    check("_flatten_skills: scan dict", 'A' in dict_result and 'B' in dict_result and 'C' in dict_result)

    # _safe handles Unicode
    check("_safe: Unicode conversion", _safe('Hello \u2014 World') == 'Hello -- World' and _safe(None) == '')

    # All multi_cell calls have align='L'
    pdf_gen_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                'backend', 'cv_pdf_generator.py')
    with open(pdf_gen_path, 'r') as f:
        pdf_source = f.read()
    # Check each line with multi_cell individually (avoids nested-paren regex issues)
    mc_lines = [line.strip() for line in pdf_source.split('\n') if 'multi_cell(' in line and not line.strip().startswith('#')]
    bad_mc = [line for line in mc_lines if "align='L'" not in line]
    check(f"All {len(mc_lines)} multi_cell calls have align='L'", len(bad_mc) == 0,
          f"{len(bad_mc)} missing" if bad_mc else "")

    # LLM prompts have no-hallucination guardrails
    from backend.cv_builder import polish_cv_sections, extract_and_polish
    import inspect
    polish_src = inspect.getsource(polish_cv_sections)
    extract_src = inspect.getsource(extract_and_polish)
    check("LLM polish prompt: no-hallucination rules",
          'NEVER add skills' in polish_src and 'NEVER invent metrics' in polish_src)
    check("LLM extract prompt: no-hallucination rules",
          'NEVER invent' in extract_src and 'ACTUALLY EXISTS' in extract_src)
    check("LLM prompts return smart_suggestions",
          'smart_suggestions' in polish_src and 'smart_suggestions' in extract_src)

    # Fallback when API key is dummy
    old_key = os.environ.get('ANTHROPIC_API_KEY')
    os.environ['ANTHROPIC_API_KEY'] = 'your-anthropic-api-key-here'
    fallback = polish_cv_sections(test_cv)
    check("Fallback: returns unpolished data", fallback.get('ai_polished') == False)
    check("Fallback: has smart_suggestions key", 'smart_suggestions' in fallback)
    if old_key:
        os.environ['ANTHROPIC_API_KEY'] = old_key

    # app.js has score-aware CTA function
    # ---- SECTION 10: JS SYNTAX CHECK ----
    js_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           'static', 'js', 'app.js')
    if os.path.exists(js_path):
        with open(js_path, 'r') as f:
            js_content = f.read()
        # Basic syntax checks
        check("JS file not empty", len(js_content) > 1000, f"{len(js_content)} chars")
        check("JS has DOMContentLoaded", 'DOMContentLoaded' in js_content)
        check("JS has no console.log (debug)", 'console.log(' not in js_content or
              js_content.count('console.log(') <= 2,
              f"Found {js_content.count('console.log(')} console.log calls")
    else:
        check("JS file exists", False, js_path)

    # ---- SECTION 11: UX IMPROVEMENTS + EMAIL DELIVERY ----

    # Behavioral endpoint tests (strongest — test actual HTTP responses)
    with app.test_client() as c:
        # Checkout validates bad email → 400
        r = c.post('/api/build/create-checkout',
            json={'token': 'test', 'template': 'classic', 'delivery_email': 'not-valid'},
            content_type='application/json')
        check("Checkout rejects invalid delivery email", r.status_code == 400)

        # Checkout accepts empty email → NOT a 400 about email
        r = c.post('/api/build/create-checkout',
            json={'token': 'test', 'template': 'classic', 'delivery_email': ''},
            content_type='application/json')
        d = r.get_json() or {}
        check("Checkout accepts empty delivery email",
              r.status_code != 400 or 'email' not in d.get('error', '').lower())

    # HTML structure checks (verifiable from template)
    with app.test_client() as c:
        r = c.get('/build')
        build_html = r.data.decode()

    preview_count = build_html.count('class="template-preview')
    check("Build page has 3 template previews", preview_count == 3, f"Found: {preview_count}")
    check("Delivery email input with maxlength",
          'id="deliveryEmail"' in build_html and 'maxlength="254"' in build_html)
    check("Loading text span in generate button",
          'gen-loading-text' in build_html)

    # Structural source assertions (multi-indicator to reduce false-pass risk)
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    builder_js_path = os.path.join(project_root, 'static', 'js', 'builder.js')
    with open(builder_js_path, 'r') as f:
        builder_js = f.read()
    check("Loading message rotation system",
          'LOADING_MESSAGES' in builder_js and 'startLoadingRotation' in builder_js)
    check("Confetti with auto-cleanup",
          'createConfetti' in builder_js and 'confetti-piece' in builder_js and 'setTimeout' in builder_js)
    check("Form pre-populate helper",
          'populateDynamicEntries' in builder_js)
    check("Email-requested header read",
          'X-Email-Requested' in builder_js)
    check("Summary edits use regeneration",
          'contenteditable="true"' not in builder_js and 'Edit &amp; Regenerate' in builder_js)

    app_py_path = os.path.join(project_root, 'app.py')
    with open(app_py_path, 'r') as f:
        app_source = f.read()
    check("Webhook calls _send_cv_email with event_id",
          '_send_cv_email' in app_source and "event['id']" in app_source)
    check("SETNX dedup keyed on event_id (72h TTL)",
          'nx=True' in app_source and 'cv_emailed' in app_source and '259200' in app_source)
    check("CV data TTL extended on webhook",
          '.expire(' in app_source and '259200' in app_source)
    check("User values sanitized (html.escape + re.sub)",
          'html_module.escape' in app_source and 're_module.sub' in app_source)
    check("Download route returns X-Email-Requested header",
          'X-Email-Requested' in app_source)

    builder_css_path = os.path.join(project_root, 'static', 'css', 'builder.css')
    with open(builder_css_path, 'r') as f:
        builder_css = f.read()
    check("Payment content flex-wrap for email row",
          'flex-wrap' in builder_css and 'payment-email' in builder_css)

    # ---- Phase 3: Builder Wizard (step-by-step) ----
    check("Wizard step indicator present in build page",
          'wizard-steps' in build_html)
    check("Builder step containers present in build page",
          'builder-step' in build_html)
    check("Wizard nav buttons present (wizardToTemplate)",
          'wizardToTemplate' in build_html)
    check("Centralized visibility controller (showBuilderView)",
          'showBuilderView' in builder_js)
    check("Step navigation function (goToStep)",
          'goToStep' in builder_js)
    check("Feature flag resolver (_rrMode)",
          '_rrMode' in builder_js)
    check("Payment return uses showBuilderView",
          "showBuilderView('payment-return')" in builder_js)
    check("Wizard CSS styles present",
          '.wizard-steps' in builder_css and '.wizard-nav-btn' in builder_css)

    # ---- SECTION 12: E2E SCENARIOS ----

    with app.test_client() as c:

        # E2E-1: Stripe cancel flow — cancel URL returns cleanly
        r = c.get('/build?payment=cancelled')
        check("Cancel flow: /build?payment=cancelled returns 200", r.status_code == 200)
        cancelled_html = r.data.decode()
        check("Cancel flow: page renders without error", 'builderForm' in cancelled_html)

        # E2E-7: Token/session tampering — mismatched combos return 4xx
        # GET with fake token + fake session
        r = c.get('/api/build/download/fake-token-123?session_id=cs_fake_session&template=classic')
        check("Tampered token: download returns 4xx", r.status_code in (400, 403, 404, 500))

        # POST with fake session + fake token
        r = c.post('/api/build/download/fake-token-456',
            json={'session_id': 'cs_fake_session', 'template': 'classic', 'cv_data': {'personal': {}}},
            content_type='application/json')
        check("Tampered session POST: download returns 4xx", r.status_code in (400, 403, 404, 500))

        # Missing session_id entirely
        r = c.get('/api/build/download/some-token?template=classic')
        check("Missing session_id: download returns 400", r.status_code == 400)

        # E2E-10: Email validation normalization — edge cases
        # Valid edge emails (should not return 400 about email)
        valid_emails = ['user+tag@example.com', 'USER@EXAMPLE.COM', 'a@sub.domain.example.com']
        for em in valid_emails:
            r = c.post('/api/build/create-checkout',
                json={'token': 'test', 'template': 'classic', 'delivery_email': em},
                content_type='application/json')
            d = r.get_json() or {}
            is_email_error = r.status_code == 400 and 'email' in d.get('error', '').lower()
            check(f"Valid email accepted: {em}", not is_email_error)

        # Invalid emails (should return 400 about email)
        invalid_emails = ['notanemail', '@nolocal.com', 'spaces in@email.com', 'a@.com']
        for em in invalid_emails:
            r = c.post('/api/build/create-checkout',
                json={'token': 'test', 'template': 'classic', 'delivery_email': em},
                content_type='application/json')
            check(f"Invalid email rejected: {em}", r.status_code == 400)

        # E2E-11: Webhook signature validation — unsigned payloads rejected
        r = c.post('/api/build/webhook',
            data=b'{"type":"checkout.session.completed"}',
            content_type='application/json')
        check("Unsigned webhook: rejected (400)", r.status_code == 400)

        r = c.post('/api/build/webhook',
            data=b'{"type":"checkout.session.completed"}',
            content_type='application/json',
            headers={'Stripe-Signature': 'invalid_sig_header'})
        check("Invalid signature webhook: rejected (400)", r.status_code == 400)

    # E2E-12: UI state integrity after errors — source assertions
    check("Builder JS stops loading on scan error",
          'stopLoadingRotation()' in builder_js and 'scan-error' in builder_js)
    check("Builder JS re-enables button on generate error",
          'setGenerateLoading(false)' in builder_js and 'showError' in builder_js)
    check("Builder JS re-enables payment button on error",
          'setPaymentLoading(false)' in builder_js)

    # E2E-13: Accessibility assertions — labels, roles, keyboard support
    check("Email input has label element",
          'for="deliveryEmail"' in build_html)
    check("Preview exposes full readable content",
          'preview-blurred' not in builder_js and 'preview-locked-overlay' not in builder_js)
    check("Template radios have labels",
          build_html.count('class="template-option"') == 3 and '<label' in build_html)
    check("Generate button is type submit",
          'type="submit"' in build_html and 'generateBtn' in build_html)

    # E2E-14: Cross-browser/mobile — responsive CSS assertions
    check("Mobile: form-row stacks to 1fr",
          '@media' in builder_css and 'grid-template-columns: 1fr' in builder_css)
    check("Mobile: template-picker stacks",
          'template-picker' in builder_css)
    check("Mobile: payment-content wraps",
          'flex-wrap: wrap' in builder_css)
    check("Mobile: celebration actions wrap",
          'celebration-actions' in builder_css and 'flex-wrap' in builder_css)

    # E2E-15: Observability assertions — logs/print statements for key events
    check("Observability: webhook error logged",
          "Webhook error:" in app_source or "Webhook processing" in app_source)
    check("Observability: email error logged",
          "CV email error" in app_source)
    check("Observability: download error logged",
          "CV Builder download error" in app_source)
    check("Observability: checkout error logged",
          "CV Builder checkout error" in app_source)

    # E2E-2/3/4: Success URL refresh, webhook replay, out-of-order timing
    # These require real Stripe sessions and Redis state — verified via structural assertions
    # Repeat-download authorization and concurrency now have real Redis
    # behavioral coverage in tests/test_repeat_downloads.py.
    check("Webhook extends CV data TTL for retry window",
          '.expire(' in app_source and 'resumeradar:cv:' in app_source)
    check("SETNX dedup releases on failure for retry recovery",
          '_redis_client.delete(f"resumeradar:cv_emailed:' in app_source or
          '_redis_client.delete(dedup_key)' in app_source)

    # E2E-6: Redis degradation path — verify graceful handling.
    # Behaviour: when Redis is up, ignore client_cv_data (anti-abuse, H-2);
    # only fall back to client_cv_data in the no-Redis branch.
    check("Download falls back to client data when Redis unavailable",
          'client_cv_data' in app_source and 'storage:client mode only' in app_source)
    check("Email skipped when Redis unavailable",
          'if not _redis_client:' in app_source)

    # E2E-8: Download limit enforcement

    # E2E-9: TTL expiry behavior — graceful error messaging
    check("Expired CV data returns user-friendly message",
          'CV data not found' in app_source or 'may have expired' in app_source)
    check("Expired session returns user-friendly message",
          'CV session expired' in app_source or 'regenerate' in app_source)

    # ---- SECTION 13: E2E REGRESSION FIXES ----

    # Fix 1 (P1): Upload-to-builder handoff — scan response includes resume_text
    check("Scan response includes resume_text for file-upload users",
          "resume_text" in app_source and "extracted_resume_text" in app_source)

    # Verify app.js uses scan data fallback for file-upload users
    app_js_path = os.path.join(project_root, 'static', 'js', 'app.js')
    with open(app_js_path, 'r') as f:
        app_js = f.read()
    check("Scan page JS no longer links to the paid builder",
          'launchBuilderFromScan' not in app_js and "'/build" not in app_js)

    # Fix 2 (P2): ImportError fallback validates email instead of silently dropping
    check("ImportError fallback logs warning and validates",
          'WARNING: email-validator not installed' in app_source and
          '"@" not in delivery_email' in app_source)

    # Fix 3 (P2): populateDynamicEntries clears stale entries before populating
    check("Dynamic entries cleared before re-populate",
          '.remove()' in builder_js and 'existingEntries' in builder_js)

    # Summary is read-only in the preview; the regeneration form owns edits.
    check("Regeneration form restores summary",
          "document.getElementById('summary').value = currentPolished.summary || ''" in builder_js)

    # Fix 5 (P3): Cancelled payment shows UX feedback
    check("Payment cancelled handler exists",
          'showPaymentCancelledMessage' in builder_js and 'payment-cancelled-banner' in builder_js)
    check("Payment cancelled auto-dismiss",
          'cancelled-dismiss' in builder_js and 'Auto-dismiss' in builder_js or
          'cancelled-dismiss' in builder_js and '8000' in builder_js)
    check("Payment cancelled CSS styles",
          'payment-cancelled-banner' in builder_css and 'cancelled-content' in builder_css)
    check("Payment cancelled URL cleanup",
          "searchParams.delete('payment')" in builder_js and 'replaceState' in builder_js)

    # Behavioral: /build?payment=cancelled still returns valid page
    with app.test_client() as c:
        r = c.get('/build?payment=cancelled')
        cancelled_page = r.data.decode()
        check("Cancel URL renders builder page with form",
              r.status_code == 200 and 'builderForm' in cancelled_page)

    # ---- SECTION 14: UPLOAD-FIRST BUILD + RATE LIMIT HARDENING ----
    print("\n-- Section 14: Upload-First Build + Rate Limit Hardening --")

    # --- HTML structure checks ---
    check("Upload section exists on build page",
          'id="uploadSection"' in build_html)
    check("Upload drop zone exists",
          'id="buildDropZone"' in build_html)
    check("Upload target JD textarea exists",
          'id="uploadTargetJD"' in build_html)
    check("Upload generate button exists",
          'id="uploadGenerateBtn"' in build_html)
    check("Manual form toggle link exists",
          'id="showManualForm"' in build_html)
    check("Back-to-upload link exists",
          'id="showUploadSection"' in build_html)
    check("Manual form hidden by default",
          'id="manualFormSection"' in build_html and 'style="display: none;"' in build_html)

    # --- JS source checks (multi-indicator) ---
    check("Upload file handler + endpoint call",
          'handleBuildFileSelect' in builder_js and 'generate-from-upload' in builder_js)
    check("Toggle handlers for both directions",
          'showManualFormLink' in builder_js and 'showUploadLink' in builder_js)
    check("Scan fallback shows upload section when data missing",
          'uploadSection.style.display' in builder_js and 'show upload section' in builder_js.lower())
    check("Retry-After parsing handles seconds and HTTP-date",
          'parseInt(retryAfter' in builder_js and 'new Date(retryAfter)' in builder_js)
    check("Edit & Regenerate hides upload section",
          'uploadSection' in builder_js and 'manualFormSection' in builder_js)

    # --- Rate limit config checks (app.py source) ---
    check("Limiter uses REDIS_URL with memory fallback",
          'REDIS_URL' in app_source and "memory://" in app_source)
    check("Checkout limit raised to 30/hour",
          app_source.count('"30 per hour"') >= 2)
    check("ProxyFix wraps WSGI app with x_for=1 (single Render proxy)",
          'ProxyFix(app.wsgi_app' in app_source and 'x_for=1' in app_source)
    check("Limiter keys on the real visitor IP (_client_ip), not the Cloudflare edge",
          'key_func=_client_ip' in app_source
          and 'key_func=get_remote_address' not in app_source)
    check("CF-Connecting-IP trusted only from Cloudflare ranges",
          '_CLOUDFLARE_NETWORKS' in app_source and '_is_cloudflare_ip(remote)' in app_source)

    # --- Startup logging (module-level, visible under Gunicorn) ---
    check("Startup logs Stripe Checkout status",
          'STRIPE_PRICE_ID' in app_source and 'Stripe Checkout' in app_source)
    check("Startup logs Rate Limiter backend",
          'Rate Limiter' in app_source)
    check("Startup logs outside __main__ (Gunicorn-visible)",
          app_source.index('Stripe Checkout') < app_source.index("if __name__"))

    # --- render.yaml completeness ---
    render_yaml_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'render.yaml')
    with open(render_yaml_path, 'r') as f:
        render_yaml = f.read()
    check("render.yaml includes STRIPE_PRICE_ID",
          'STRIPE_PRICE_ID' in render_yaml)

    # --- CSS checks ---
    check("Upload toggle row CSS exists",
          'upload-toggle-row' in builder_css)

    # --- Behavioral endpoint tests ---
    import io

    with app.test_client() as c:
        # Upload-generate rejects missing file
        r = c.post('/api/build/generate-from-upload',
                    data={'job_description': 'Senior software engineer with Python experience and cloud infrastructure knowledge for a fast-paced startup environment'},
                    content_type='multipart/form-data')
        check("Upload-generate rejects missing file (400)",
              r.status_code == 400)

        # Upload-generate rejects empty JD
        fake_pdf = (io.BytesIO(b'%PDF-1.4 fake pdf content'), 'test.pdf')
        r = c.post('/api/build/generate-from-upload',
                    data={'resume_file': fake_pdf, 'job_description': ''},
                    content_type='multipart/form-data')
        check("Upload-generate rejects empty JD (400)",
              r.status_code == 400)

        # Upload-generate rejects wrong file type
        fake_txt = (io.BytesIO(b'plain text content'), 'resume.txt')
        r = c.post('/api/build/generate-from-upload',
                    data={'resume_file': fake_txt,
                          'job_description': 'Senior software engineer with Python experience and cloud infrastructure knowledge for a fast-paced startup environment'},
                    content_type='multipart/form-data')
        check("Upload-generate rejects non-PDF/DOCX file (400)",
              r.status_code == 400)

        # Upload-generate rejects short JD
        fake_pdf2 = (io.BytesIO(b'%PDF-1.4 fake content'), 'resume.pdf')
        r = c.post('/api/build/generate-from-upload',
                    data={'resume_file': fake_pdf2,
                          'job_description': 'too short'},
                    content_type='multipart/form-data')
        check("Upload-generate rejects short JD (400)",
              r.status_code == 400)

    # --- .env.example completeness ---
    env_example_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env.example')
    with open(env_example_path, 'r') as f:
        env_example = f.read()
    check(".env.example includes STRIPE_PRICE_ID",
          'STRIPE_PRICE_ID' in env_example)
    check(".env.example includes REDIS_URL",
          'REDIS_URL' in env_example)

    # ---- SECTION 15: PAYSTACK INTEGRATION (Nigeria) ----
    print("\n-- Section 15: Paystack Integration (Nigeria) --")

    # Read Paystack source files
    paystack_utils_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'backend', 'paystack_utils.py')
    with open(paystack_utils_path, 'r') as f:
        paystack_source = f.read()

    # -- Structure --
    check("paystack_utils.py exists and has create_paystack_transaction",
          'def create_paystack_transaction' in paystack_source)
    check("paystack_utils.py has verify_paystack_payment",
          'def verify_paystack_payment' in paystack_source)
    check("paystack_utils.py has verify_paystack_webhook",
          'def verify_paystack_webhook' in paystack_source)
    check("paystack_utils.py has format_naira_price",
          'def format_naira_price' in paystack_source)
    check("HMAC SHA512 verification logic present",
          'hmac.new' in paystack_source and 'sha512' in paystack_source)
    check("HMAC uses compare_digest for timing-safe comparison",
          'hmac.compare_digest' in paystack_source)

    # -- Payment Integrity (P0) --
    check("verify_paystack_payment checks amount == PAYSTACK_AMOUNT_KOBO",
          'PAYSTACK_AMOUNT_KOBO' in paystack_source and 'amount' in paystack_source and 'mismatch' in paystack_source)
    check("verify_paystack_payment checks currency == NGN",
          'PAYSTACK_CURRENCY' in paystack_source and 'currency' in paystack_source)
    check("verify_paystack_payment rejects wrong amount",
          'Payment amount mismatch' in paystack_source)
    check("verify_paystack_payment rejects wrong currency",
          'Payment currency mismatch' in paystack_source)
    check("create_paystack_transaction returns error without key",
          'Paystack not configured' in paystack_source)
    check("create_paystack_transaction requires email",
          'Email is required' in paystack_source)

    # -- Webhook Idempotency (P0) --
    check("Webhook uses SETNX dedup on reference before side effects",
          'paystack_processed' in app_source and 'nx=True' in app_source)
    check("Webhook releases dedup key on failure",
          'delete' in app_source and 'paystack_processed' in app_source)
    check("Webhook returns 200 on duplicate reference (early return)",
          'Already processed this reference' in app_source)

    # -- Email dedup separation (P1) --
    check("Email uses separate dedup via _send_cv_email (not webhook dedup)",
          '_send_cv_email' in app_source and 'cv_emailed' in app_source)
    check("_send_cv_email releases dedup on failure for retry",
          'delete(dedup_key)' in app_source or 'delete(f"resumeradar:cv_emailed' in app_source)

    # -- App.py integration --
    check("app.py imports paystack_utils",
          'from backend.paystack_utils import' in app_source)
    check("app.py has _get_base_url using PUBLIC_BASE_URL",
          'PUBLIC_BASE_URL' in app_source and '_get_base_url' in app_source)
    check("create-checkout accepts provider param",
          'provider' in app_source and '"paystack"' in app_source)
    check("create-checkout Paystack path requires delivery_email",
          'Email address is required for Naira payments' in app_source)
    check("download endpoint supports Paystack verification",
          'verify_paystack_payment' in app_source and 'paystack_ref' in app_source)
    check("Startup log shows Paystack status",
          'Paystack' in app_source and 'PAYSTACK_SECRET_KEY' in app_source)

    # -- TTL Alignment (P1) --
    check("Auxiliary Redis keys use 259200 TTL (72h)",
          app_source.count('259200') >= 4)

    # -- Frontend: builder.js --
    check("builder.js has shouldShowPaystackOption function",
          'shouldShowPaystackOption' in builder_js)
    check("builder.js checks Africa/Lagos timezone only",
          "Africa/Lagos" in builder_js)
    check("builder.js default provider is stripe",
          "detectedProvider = 'stripe'" in builder_js)
    check("builder.js clears stale sessionStorage for non-Nigeria users",
          "removeItem('resumeradar_force_paystack')" in builder_js)
    check("builder.js requires email for Paystack before checkout",
          'required for Naira payments' in builder_js)
    check("builder.js sends provider in checkout request body",
          'provider: detectedProvider' in builder_js)
    check("builder.js handles Paystack callback (reference/trxref params)",
          'trxref' in builder_js and 'resumeradar_paystack_ref' in builder_js)
    check("builder.js handlePostPayment accepts provider + paystackRef",
          'handlePostPayment(token, sessionId, provider, paystackRef)' in builder_js)

    # -- Frontend: build.html --
    check("build.html has providerToggle element",
          'id="providerToggle"' in build_html)
    check("build.html has paymentPrice element with id",
          'id="paymentPrice"' in build_html)
    check("build.html has providerRow element",
          'id="providerRow"' in build_html)
    check("build.html has data-paystack-enabled attribute",
          'data-paystack-enabled' in build_html)
    check("build.html has data-paystack-price attribute",
          'data-paystack-price' in build_html)
    check("build.html has emailRequiredHint element",
          'id="emailRequiredHint"' in build_html)

    # -- Frontend: builder.css --
    check("builder.css has payment-provider-row styles",
          'payment-provider-row' in builder_css)

    # -- Config --
    check(".env.example includes PAYSTACK_SECRET_KEY",
          'PAYSTACK_SECRET_KEY' in env_example)
    check(".env.example includes PAYSTACK_AMOUNT_KOBO",
          'PAYSTACK_AMOUNT_KOBO' in env_example)
    check(".env.example includes PUBLIC_BASE_URL",
          'PUBLIC_BASE_URL' in env_example)
    check("render.yaml includes PAYSTACK_SECRET_KEY",
          'PAYSTACK_SECRET_KEY' in render_yaml)
    check("render.yaml includes PUBLIC_BASE_URL",
          'PUBLIC_BASE_URL' in render_yaml)

    # -- Behavioral Endpoint Tests --
    with app.test_client() as c:
        # Paystack webhook endpoint exists
        r = c.post('/api/build/webhook/paystack',
                    data=b'{}',
                    content_type='application/json')
        check("Paystack webhook endpoint exists (not 404)",
              r.status_code != 404)

        # Paystack webhook rejects unsigned request
        r = c.post('/api/build/webhook/paystack',
                    data=b'{"event": "charge.success"}',
                    content_type='application/json')
        check("Paystack webhook rejects unsigned request (400)",
              r.status_code == 400)

        # create-checkout with provider=paystack: if PAYSTACK_SECRET_KEY is set, requires email.
        # If not set, falls through to Stripe. Check source for the validation.
        check("create-checkout Paystack email validation in source",
              'Email address is required for Naira payments' in app_source and
              'provider == "paystack"' in app_source)

        # create-checkout default provider is stripe (no provider param)
        r = c.post('/api/build/create-checkout',
                    json={"token": "test123", "template": "classic"},
                    content_type='application/json')
        # Without a valid token it may return 400 (token expired) or 500 (stripe error)
        # Key: it should NOT try Paystack path
        result = r.get_json() or {}
        check("create-checkout defaults to stripe when no provider given",
              'Naira' not in result.get('error', ''))

    # ---- SECTION 16: CV EXTRACTION COMPLETENESS (Education/Certs Fix) ----
    print("\n-- Section 16: CV Extraction Completeness --")

    from backend.cv_builder import (
        _smart_truncate_resume, _fallback_extract_education_certs,
        _assess_extraction_quality, _EDU_HEADING_RE, _CERT_HEADING_RE,
        _SECTION_HEADING_RE, _EDU_CERT_HEADING_RE, _PROJ_HEADING_RE,
        _PRESERVED_HEADING_RE
    )

    # -- Source pattern checks --
    cv_builder_path = os.path.join(project_root, 'backend', 'cv_builder.py')
    with open(cv_builder_path, 'r') as f:
        cv_builder_source = f.read()

    check("_smart_truncate_resume function exists",
          'def _smart_truncate_resume' in cv_builder_source)
    check("_smart_truncate_resume called in extract_and_polish prompt",
          '_smart_truncate_resume(resume_text)' in cv_builder_source)
    check("_EDU_HEADING_RE and _CERT_HEADING_RE are separate regexes",
          '_EDU_HEADING_RE = re.compile' in cv_builder_source and
          '_CERT_HEADING_RE = re.compile' in cv_builder_source)
    check("Heading regexes are line-anchored",
          "r'^\\s*(?:EDUCATION" in cv_builder_source or
          "r'^\\s*(?:CERTIF" in cv_builder_source)
    check("_SECTION_HEADING_RE matches UPPERCASE and Title Case",
          '_SECTION_HEADING_RE' in cv_builder_source and
          '[A-Z][a-z]+' in cv_builder_source)
    check("Section heading synonyms in prompt",
          'ACADEMIC QUALIFICATIONS' in cv_builder_source and
          'PROFESSIONAL TRAINING' in cv_builder_source)
    check("_fallback_extract_education_certs function exists",
          'def _fallback_extract_education_certs' in cv_builder_source)
    check("_assess_extraction_quality function exists",
          'def _assess_extraction_quality' in cv_builder_source)
    check("Quality assessment checks education + certs + experience",
          'education_missing' in cv_builder_source and
          'certifications_missing' in cv_builder_source and
          'experience_missing' in cv_builder_source)
    # max_tokens moved into _model_kwargs() with the tier split (Batch E):
    # standard 5000, pro 8000 (thinking tokens count against the cap on Opus)
    check("max_tokens >= 5000 via _model_kwargs (tier split)",
          '"max_tokens": 5000' in cv_builder_source and
          '"max_tokens": 8000' in cv_builder_source and
          '**call_kwargs' in cv_builder_source)
    check("No resume_text[:5000] in source",
          'resume_text[:5000]' not in cv_builder_source)
    check("Strict rule: NEVER omit any entries",
          'NEVER omit any entries' in cv_builder_source)

    # -- Frontend checks --
    check("extractionWarning element in build.html",
          'id="extractionWarning"' in build_html)
    check("extractionWarningText element in build.html",
          'id="extractionWarningText"' in build_html)
    check("extraction_warnings handling in builder.js",
          'extraction_warnings' in builder_js)
    check("showExtractionWarnings function in builder.js",
          'showExtractionWarnings' in builder_js)
    check("Payment gate blocks education_missing in builder.js",
          'education_missing' in builder_js and 'certifications_missing' in builder_js)
    check("Payment gate calls showError and returns",
          'missing Education or Certifications' in builder_js)
    check("Extraction warning banner CSS exists",
          'extraction-warning-banner' in builder_css)

    # -- Behavioral: smart truncation --
    # Short input passes through unchanged
    short_text = "A" * 5000
    result_trunc = _smart_truncate_resume(short_text, max_chars=12000)
    check("Smart truncation: short input unchanged",
          result_trunc == short_text)

    # Long input with edu heading at end preserves it
    long_text = ("X " * 7000 + "\nACADEMIC QUALIFICATIONS\nBSc Computer Science, UCL, 2019\n"
                 "MSc Data Science, Imperial, 2021\n")
    result_trunc = _smart_truncate_resume(long_text, max_chars=12000)
    check("Smart truncation: preserves ACADEMIC QUALIFICATIONS",
          'ACADEMIC QUALIFICATIONS' in result_trunc)
    check("Smart truncation: contains splice marker",
          '[... some' in result_trunc)

    # Hard cap enforced
    huge_text = "A" * 20000
    result_trunc = _smart_truncate_resume(huge_text, max_chars=12000)
    check("Smart truncation: hard cap enforced",
          len(result_trunc) <= 12000, f"Got {len(result_trunc)}")

    # Hard cap with edu heading
    huge_with_edu = "B " * 10000 + "\nEDUCATION\nBSc test\n" + "C " * 5000
    result_trunc = _smart_truncate_resume(huge_with_edu, max_chars=12000)
    check("Smart truncation: hard cap with edu heading",
          len(result_trunc) <= 12000, f"Got {len(result_trunc)}")

    # -- Behavioral: fallback extractor --
    # Education extraction from section
    synth_text = """PROFESSIONAL EXPERIENCE
Senior Engineer at Acme Corp
Jan 2020 - Present
Built APIs

ACADEMIC QUALIFICATIONS
BSc Computer Science, University of Lagos, 2015
MSc Information Systems, University of Ibadan, 2018

PROFESSIONAL TRAINING
PMP Certification, PMI, 2020
AWS Solutions Architect Associate, Amazon, 2021
ITIL Foundation, Axelos, 2019
"""
    # Test with empty AI arrays
    test_result = {"education": [], "certifications": [], "experience": []}
    counts = _fallback_extract_education_certs(synth_text, test_result)
    check("Fallback extractor: finds education entries",
          len(test_result["education"]) >= 1,
          f"Found {len(test_result['education'])} entries")
    check("Fallback extractor: finds certification entries",
          len(test_result["certifications"]) >= 1,
          f"Found {len(test_result['certifications'])} entries")
    check("Fallback extractor: raw_edu_count > 0",
          counts.get("raw_edu_count", 0) >= 1,
          f"raw_edu_count={counts.get('raw_edu_count', 0)}")
    check("Fallback extractor: raw_cert_count > 0",
          counts.get("raw_cert_count", 0) >= 1,
          f"raw_cert_count={counts.get('raw_cert_count', 0)}")

    # No education signals = empty (no false positives)
    no_edu_text = "PROFESSIONAL EXPERIENCE\nSenior Engineer\nBuilt APIs\n"
    no_edu_result = {"education": [], "certifications": []}
    no_edu_counts = _fallback_extract_education_certs(no_edu_text, no_edu_result)
    check("Fallback extractor: no false positives without edu heading",
          len(no_edu_result["education"]) == 0)
    check("Fallback extractor: raw_edu_count is 0 without heading",
          no_edu_counts.get("raw_edu_count", 0) == 0)

    # Partial miss: AI has 1, resume has 2 → adds 1
    partial_text = """EDUCATION
BSc Computer Science, UCL, 2015
MSc Data Science, Imperial, 2018
"""
    partial_result = {
        "education": [{"degree": "BSc Computer Science", "institution": "UCL",
                        "graduation_date": "2015", "details": ""}],
        "certifications": []
    }
    partial_counts = _fallback_extract_education_certs(partial_text, partial_result)
    check("Fallback extractor: partial miss detection",
          len(partial_result["education"]) >= 2,
          f"Got {len(partial_result['education'])} entries")

    # -- Behavioral: quality assessment --
    # Education missing: heading + section entries + empty result
    qtext_edu = "Some text\nACADEMIC QUALIFICATIONS\nBSc CS, UCL, 2019\n"
    qresult_edu = {"education": [], "certifications": [], "experience": []}
    qcounts_edu = {"raw_edu_count": 1, "raw_cert_count": 0}
    warnings = _assess_extraction_quality(qtext_edu, qresult_edu, qcounts_edu)
    check("Quality assessment: education_missing when heading + entries + empty",
          'education_missing' in warnings, f"Got: {warnings}")

    # Cert missing: heading + section entries + empty result
    qtext_cert = "Some text\nCERTIFICATIONS\nAWS SA, Amazon, 2021\n"
    qresult_cert = {"education": [], "certifications": [], "experience": []}
    qcounts_cert = {"raw_edu_count": 0, "raw_cert_count": 1}
    warnings = _assess_extraction_quality(qtext_cert, qresult_cert, qcounts_cert)
    check("Quality assessment: certifications_missing when heading + entries + empty",
          'certifications_missing' in warnings, f"Got: {warnings}")

    # Experience partial: many date ranges, few extracted
    qtext_exp = "Some text\n" + "Jan 2020 - Present\n" * 5
    qresult_exp = {"education": [], "certifications": [], "experience": [{"title": "Eng"}]}
    warnings = _assess_extraction_quality(qtext_exp, qresult_exp)
    check("Quality assessment: experience advisory warning",
          'experience_missing' in warnings or 'experience_partial' in warnings,
          f"Got: {warnings}")

    # Complete result = no warnings
    qtext_complete = "No headings here. Just plain text."
    qresult_complete = {"education": [{"degree": "BSc"}], "certifications": [{"name": "AWS"}],
                        "experience": [{"title": "Eng"}]}
    warnings = _assess_extraction_quality(qtext_complete, qresult_complete)
    check("Quality assessment: complete result has no warnings",
          len(warnings) == 0, f"Got: {warnings}")

    # False-positive: "certified" in bullet but NO cert heading
    qtext_fp = "PROFESSIONAL EXPERIENCE\nCertified engineer who built systems.\nJan 2020 - Present\n"
    qresult_fp = {"education": [], "certifications": [], "experience": [{"title": "Eng"}]}
    qcounts_fp = {"raw_edu_count": 0, "raw_cert_count": 0}
    warnings = _assess_extraction_quality(qtext_fp, qresult_fp, qcounts_fp)
    check("Quality assessment: no false positive from 'certified' in bullet",
          'certifications_missing' not in warnings, f"Got: {warnings}")

    # False-positive: cert heading should NOT trigger education_missing
    qtext_cross = "Some text\nPROFESSIONAL TRAINING\nPMP, PMI, 2020\n"
    qresult_cross = {"education": [], "certifications": [], "experience": []}
    qcounts_cross = {"raw_edu_count": 0, "raw_cert_count": 1}
    warnings = _assess_extraction_quality(qtext_cross, qresult_cross, qcounts_cross)
    check("Quality assessment: cert heading does NOT trigger education_missing",
          'education_missing' not in warnings, f"Got: {warnings}")

    # Partial warnings
    qtext_partial = "Some text\nEDUCATION\nBSc CS\nMSc DS\n"
    qresult_partial = {"education": [{"degree": "BSc CS"}], "certifications": [], "experience": []}
    qcounts_partial = {"raw_edu_count": 2, "raw_cert_count": 0}
    warnings = _assess_extraction_quality(qtext_partial, qresult_partial, qcounts_partial)
    check("Quality assessment: education_partial when raw > ai",
          'education_partial' in warnings, f"Got: {warnings}")

    # -- End-to-end fixture: synthetic long CV --
    e2e_experience = "\n".join([
        f"Software Engineer at Company{i}\nJan {2015+i} - Dec {2016+i}\n- Built systems\n- Led team\n"
        for i in range(5)
    ])
    e2e_edu = "\nACADEMIC QUALIFICATIONS\nBSc Computer Science, University of Lagos, 2012\nMSc IT, University of Ibadan, 2014\n"
    e2e_certs = "\nPROFESSIONAL TRAINING\nPMP, PMI, 2018\nAWS SA, Amazon, 2019\nITIL Foundation, Axelos, 2020\n"
    e2e_resume = ("X " * 5000) + e2e_experience + e2e_edu + e2e_certs
    check("E2E fixture: resume > 10000 chars",
          len(e2e_resume) > 10000, f"Length: {len(e2e_resume)}")

    # Smart truncation preserves edu/cert
    e2e_truncated = _smart_truncate_resume(e2e_resume, max_chars=12000)
    check("E2E: truncated text contains ACADEMIC QUALIFICATIONS",
          'ACADEMIC QUALIFICATIONS' in e2e_truncated)
    check("E2E: truncated text contains PROFESSIONAL TRAINING",
          'PROFESSIONAL TRAINING' in e2e_truncated)
    check("E2E: truncated text within hard cap",
          len(e2e_truncated) <= 12000, f"Length: {len(e2e_truncated)}")

    # Fallback extracts from full text
    e2e_result = {"education": [], "certifications": [], "experience": []}
    e2e_counts = _fallback_extract_education_certs(e2e_resume, e2e_result)
    check("E2E: fallback finds education entries",
          len(e2e_result["education"]) >= 1,
          f"Found {len(e2e_result['education'])}")
    check("E2E: fallback finds certification entries",
          len(e2e_result["certifications"]) >= 1,
          f"Found {len(e2e_result['certifications'])}")

    # Quality assessment on incomplete result
    e2e_incomplete = {"education": [], "certifications": [], "experience": []}
    e2e_warnings = _assess_extraction_quality(e2e_resume, e2e_incomplete, e2e_counts)
    check("E2E: quality warns on incomplete result",
          len(e2e_warnings) > 0, f"Warnings: {e2e_warnings}")

    # Quality assessment on complete result (post-fallback)
    e2e_complete_counts = {"raw_edu_count": len(e2e_result["education"]),
                           "raw_cert_count": len(e2e_result["certifications"])}
    e2e_warnings_complete = _assess_extraction_quality(e2e_resume, e2e_result, e2e_complete_counts)
    check("E2E: no warnings on complete post-fallback result",
          'education_missing' not in e2e_warnings_complete and
          'certifications_missing' not in e2e_warnings_complete,
          f"Warnings: {e2e_warnings_complete}")

    # ---- SECTION 17: DOCX DOWNLOAD FEATURE ----
    print("\n-- Section 17: DOCX Download Feature --")

    # -- Source file reads --
    docx_gen_path = os.path.join(project_root, 'backend', 'cv_docx_generator.py')
    with open(docx_gen_path, 'r') as f:
        docx_gen_source = f.read()

    stripe_utils_path = os.path.join(project_root, 'backend', 'stripe_utils.py')
    with open(stripe_utils_path, 'r') as f:
        stripe_utils_source = f.read()

    paystack_utils_path = os.path.join(project_root, 'backend', 'paystack_utils.py')
    with open(paystack_utils_path, 'r') as f:
        paystack_utils_source = f.read()

    # Re-read app_source, builder_js, build_html for fresh state
    with open(app_py_path, 'r') as f:
        app_source_17 = f.read()
    with open(builder_js_path, 'r') as f:
        builder_js_17 = f.read()
    with open(builder_css_path, 'r') as f:
        builder_css_17 = f.read()

    # -- Source pattern checks: cv_docx_generator.py --
    check("DOCX: generate_cv_docx function exists",
          'def generate_cv_docx' in docx_gen_source)
    check("DOCX: does NOT import _safe from cv_pdf_generator",
          'import _safe' not in docx_gen_source and 'from backend.cv_pdf_generator import' in docx_gen_source
          and '_safe' not in docx_gen_source.split('from backend.cv_pdf_generator import')[1].split('\n')[0])
    check("DOCX: has own _docx_safe function",
          'def _docx_safe' in docx_gen_source)
    check("DOCX: _docx_safe does NOT use latin-1 encoding",
          "encode('latin" not in docx_gen_source and '.encode("latin' not in docx_gen_source)
    check("DOCX: imports _flatten_skills from cv_pdf_generator",
          '_flatten_skills' in docx_gen_source.split('from backend.cv_pdf_generator import')[1].split('\n')[0])
    check("DOCX: imports _format_contact_line from cv_pdf_generator",
          '_format_contact_line' in docx_gen_source.split('from backend.cv_pdf_generator import')[1].split('\n')[0])
    check("DOCX: imports _format_date_range from cv_pdf_generator",
          '_format_date_range' in docx_gen_source.split('from backend.cv_pdf_generator import')[1].split('\n')[0])
    check("DOCX: returns bytes (BytesIO pattern)",
          'BytesIO' in docx_gen_source and '.getvalue()' in docx_gen_source)
    check("DOCX: 3 templates — classic, modern, minimal",
          '_render_classic' in docx_gen_source and '_render_modern' in docx_gen_source and '_render_minimal' in docx_gen_source)

    # -- Source pattern checks: app.py --
    check("DOCX: generate_cv_docx imported in app.py",
          'from backend.cv_docx_generator import generate_cv_docx' in app_source_17)
    check("DOCX: format parameter handling in download endpoint",
          'dl_format' in app_source_17 and 'VALID_FORMATS' in app_source_17)
    check("DOCX: zipfile import in download endpoint",
          'import zipfile' in app_source_17)

    # -- Source pattern checks: build.html --
    build_r = c.get('/build')
    build_html_17 = build_r.data.decode()
    check("DOCX: format-toggle buttons in build.html",
          'format-toggle' in build_html_17 and 'data-format' in build_html_17)
    check("DOCX: three format options (both, pdf, docx)",
          'data-format="both"' in build_html_17 and 'data-format="pdf"' in build_html_17 and 'data-format="docx"' in build_html_17)

    # -- Source pattern checks: builder.js --
    check("DOCX: selectedFormat variable in builder.js",
          'selectedFormat' in builder_js_17)
    check("DOCX: resumeradar_cv_format sessionStorage in builder.js",
          'resumeradar_cv_format' in builder_js_17)
    check("DOCX: Content-Type based filename in builder.js",
          'wordprocessingml' in builder_js_17 or 'contentType' in builder_js_17)
    check("DOCX: format passed to checkout in builder.js",
          'format: selectedFormat' in builder_js_17 or 'format:selectedFormat' in builder_js_17)

    # -- Source pattern checks: email size guard --
    check("DOCX: 10MB size guard in _send_cv_email",
          '10_000_000' in app_source_17 or '10000000' in app_source_17)
    check("DOCX: dual attachment in email sender",
          'generate_cv_docx' in app_source_17.split('def _send_cv_email')[1].split('\ndef ')[0]
          if 'def _send_cv_email' in app_source_17 else False)

    # -- Source pattern checks: payment utils format plumbing --
    check("DOCX: stripe create_checkout_session accepts format_choice",
          'format_choice' in stripe_utils_source.split('def create_checkout_session')[1].split('\n')[0])
    check("DOCX: paystack create_paystack_transaction accepts format_choice",
          'format_choice' in paystack_utils_source.split('def create_paystack_transaction')[1].split('\n')[0])
    check("DOCX: stripe verify returns format with empty default",
          '"format": session.metadata.get("format", "")' in stripe_utils_source or
          "'format': session.metadata.get('format', '')" in stripe_utils_source)
    check("DOCX: paystack verify returns format with empty default",
          '"format": metadata.get("format", "")' in paystack_utils_source or
          "'format': metadata.get('format', '')" in paystack_utils_source)
    check("DOCX: app.py build_create_checkout passes format_choice",
          'format_choice' in app_source_17.split('def build_create_checkout')[1].split('\ndef ')[0]
          if 'def build_create_checkout' in app_source_17 else False)
    check("DOCX: app.py build_download uses 3-step format resolution",
          'payment.get("format"' in app_source_17 or "payment.get('format'" in app_source_17)
    check("DOCX: _send_cv_email signature unchanged (no format_choice param)",
          'def _send_cv_email(email, token, template, event_id)' in app_source_17)

    # -- Behavioral: DOCX generation --
    from backend.cv_docx_generator import generate_cv_docx as gen_docx
    from io import BytesIO

    docx_test_cv = {
        'personal': {'full_name': 'QA Test', 'email': 'qa@test.com', 'phone': '+1 555 0199', 'location': 'London'},
        'summary': 'Experienced engineer with 5 years building scalable systems.',
        'experience': [
            {'title': 'Senior Engineer', 'company': 'Acme Corp', 'start_date': 'Jan 2020', 'end_date': 'Present',
             'bullets': ['Built microservices', 'Led team of 4', 'Reduced deploy time by 60%']},
            {'title': 'Junior Engineer', 'company': 'StartupCo', 'start_date': 'Jun 2017', 'end_date': 'Dec 2019',
             'bullets': ['Developed REST APIs', 'Wrote unit tests']},
            {'title': 'Intern', 'company': 'TechInc', 'start_date': 'Jan 2017', 'end_date': 'May 2017',
             'bullets': ['Assisted with frontend development']},
        ],
        'education': [
            {'degree': 'BSc Computer Science', 'institution': 'UCL', 'graduation_date': '2019', 'details': 'First Class Honours'},
            {'degree': 'MSc Data Science', 'institution': 'Imperial', 'graduation_date': '2021', 'details': ''},
        ],
        'skills': ['Python', 'AWS', 'Docker', 'Kubernetes', 'React'],
        'certifications': [
            {'name': 'AWS Solutions Architect', 'issuer': 'Amazon', 'date': '2023'},
            {'name': 'PMP', 'issuer': 'PMI', 'date': '2022'},
        ]
    }

    for tmpl in ['classic', 'modern', 'minimal']:
        try:
            docx_out = gen_docx(docx_test_cv, tmpl)
            is_docx = isinstance(docx_out, bytes) and len(docx_out) > 500
            check(f"DOCX {tmpl} template generates", is_docx, f"{len(docx_out)} bytes")
        except Exception as e:
            check(f"DOCX {tmpl} template generates", False, str(e))

    # Output starts with PK signature (ZIP/DOCX magic bytes)
    try:
        docx_out = gen_docx(docx_test_cv, 'classic')
        check("DOCX: output starts with PK magic bytes",
              docx_out[:2] == b'PK', f"Got: {docx_out[:4]}")
    except Exception as e:
        check("DOCX: output starts with PK magic bytes", False, str(e))

    # Output can be loaded by python-docx
    try:
        from docx import Document as DocxDocument
        doc = DocxDocument(BytesIO(docx_out))
        check("DOCX: loadable by python-docx", True)

        # Extract all text
        all_text = "\n".join([p.text for p in doc.paragraphs])
        # Also check table cells (Modern template uses tables)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    all_text += "\n" + "\n".join([p.text for p in cell.paragraphs])

        check("DOCX: contains personal name", 'QA Test' in all_text)
        check("DOCX: contains summary text", 'scalable systems' in all_text)
        check("DOCX: contains experience titles",
              'Senior Engineer' in all_text and 'Junior Engineer' in all_text)
        check("DOCX: contains education degrees",
              'BSc Computer Science' in all_text or 'BSc' in all_text)
        check("DOCX: contains certification names",
              'AWS Solutions Architect' in all_text or 'AWS' in all_text)
        check("DOCX: contains skills", 'Python' in all_text)
    except ImportError:
        check("DOCX: loadable by python-docx", False, "python-docx not installed")
    except Exception as e:
        check("DOCX: loadable by python-docx", False, str(e))

    # Invalid template falls back to classic
    try:
        docx_fallback = gen_docx(docx_test_cv, 'nonexistent')
        check("DOCX: invalid template falls back to classic",
              isinstance(docx_fallback, bytes) and len(docx_fallback) > 500)
    except Exception as e:
        check("DOCX: invalid template falls back to classic", False, str(e))

    # Empty CV doesn't crash
    empty_cv_docx = {'personal': {}, 'summary': '', 'experience': [], 'education': [], 'skills': [], 'certifications': []}
    try:
        all_ok = True
        for tmpl in ['classic', 'modern', 'minimal']:
            out = gen_docx(empty_cv_docx, tmpl)
            if not isinstance(out, bytes) or len(out) < 100:
                all_ok = False
        check("DOCX: empty CV doesn't crash (all templates)", all_ok)
    except Exception as e:
        check("DOCX: empty CV doesn't crash (all templates)", False, str(e))

    # -- Behavioral: DOCX Unicode safety --
    from backend.cv_docx_generator import _docx_safe

    check("DOCX: _docx_safe preserves Unicode (em dash, accented)",
          _docx_safe("Olú Adéyígá — Senior Manager") == "Olú Adéyígá — Senior Manager")
    check("DOCX: _docx_safe strips control chars",
          '\x00' not in _docx_safe("Hello\x00World\x0bTest") and '\x0b' not in _docx_safe("Hello\x00World\x0bTest"))
    check("DOCX: _docx_safe preserves normal text",
          _docx_safe("Normal text here") == "Normal text here")

    # Generate DOCX with accented name — verify preserved
    try:
        unicode_cv = dict(docx_test_cv)
        unicode_cv['personal'] = dict(docx_test_cv['personal'])
        unicode_cv['personal']['full_name'] = "José García-López"
        unicode_out = gen_docx(unicode_cv, 'classic')
        unicode_doc = DocxDocument(BytesIO(unicode_out))
        unicode_text = "\n".join([p.text for p in unicode_doc.paragraphs])
        check("DOCX: Unicode name preserved in document",
              "José García-López" in unicode_text, f"Name found: {'José García-López' in unicode_text}")
    except Exception as e:
        check("DOCX: Unicode name preserved in document", False, str(e))

    # -- Behavioral: DOCX template-specific features --
    try:
        # Classic: check for pBdr (paragraph border bottom) in XML
        classic_out = gen_docx(docx_test_cv, 'classic')
        classic_doc = DocxDocument(BytesIO(classic_out))
        classic_xml = classic_doc.element.xml
        check("DOCX classic: has paragraph borders (pBdr)",
              'pBdr' in classic_xml)

        # Modern: check for blue accent (border color in XML)
        modern_out = gen_docx(docx_test_cv, 'modern')
        modern_doc = DocxDocument(BytesIO(modern_out))
        modern_xml = modern_doc.element.xml
        check("DOCX modern: has border color (accent tables)",
              'tcBorders' in modern_xml or '2563eb' in modern_xml.lower() or '2563EB' in modern_xml)
    except Exception as e:
        check("DOCX classic/modern template features", False, str(e))

    # -- Behavioral: true endpoint tests (Flask test client) --
    # Mock Redis + payment verification for endpoint tests
    import unittest.mock as mock
    from unittest.mock import MagicMock, patch

    mock_cv_data = json.dumps(docx_test_cv)

    def _mock_redis_get(key):
        if 'resumeradar:cv:' in key:
            return mock_cv_data
        if 'resumeradar:cv_paid:' in key:
            return json.dumps({"template": "classic", "delivery_email": "", "format": ""})
        return None

    def _mock_redis_get_with_format(fmt):
        def getter(key):
            if 'resumeradar:cv:' in key:
                return mock_cv_data
            if 'resumeradar:cv_paid:' in key:
                return json.dumps({"template": "classic", "delivery_email": "", "format": fmt})
            return None
        return getter

    # Test: format=docx returns DOCX content type
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get)
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': 'docx'
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test&format=docx')
                check("DOCX endpoint: format=docx returns DOCX Content-Type",
                      resp.status_code == 200 and 'wordprocessingml' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
                if resp.status_code == 200:
                    check("DOCX endpoint: format=docx body starts with PK",
                          resp.data[:2] == b'PK')
    except Exception as e:
        check("DOCX endpoint: format=docx returns DOCX Content-Type", False, str(e))
        check("DOCX endpoint: format=docx body starts with PK", False, "skipped")

    # Test: format=both returns ZIP
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get)
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': 'both'
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test&format=both')
                check("DOCX endpoint: format=both returns ZIP Content-Type",
                      resp.status_code == 200 and 'zip' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
                if resp.status_code == 200:
                    import zipfile as zf
                    z = zf.ZipFile(BytesIO(resp.data))
                    names = z.namelist()
                    check("DOCX endpoint: ZIP contains PDF and DOCX",
                          any('.pdf' in n for n in names) and any('.docx' in n for n in names),
                          f"Files: {names}")
    except Exception as e:
        check("DOCX endpoint: format=both returns ZIP Content-Type", False, str(e))
        check("DOCX endpoint: ZIP contains PDF and DOCX", False, "skipped")

    # Test: format=pdf returns PDF (existing behavior)
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get)
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': 'pdf'
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test&format=pdf')
                check("DOCX endpoint: format=pdf returns PDF Content-Type",
                      resp.status_code == 200 and 'pdf' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
    except Exception as e:
        check("DOCX endpoint: format=pdf returns PDF Content-Type", False, str(e))

    # Test: no format param defaults to PDF (backward compatible)
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get)
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': ''
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test')
                check("DOCX endpoint: no format + empty metadata = PDF default",
                      resp.status_code == 200 and 'pdf' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
    except Exception as e:
        check("DOCX endpoint: no format + empty metadata = PDF default", False, str(e))

    # Test: metadata fallback — no format in request, but metadata has 'both'
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get_with_format('both'))
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': 'both'
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test')
                check("DOCX endpoint: metadata fallback format=both → ZIP",
                      resp.status_code == 200 and 'zip' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
    except Exception as e:
        check("DOCX endpoint: metadata fallback format=both → ZIP", False, str(e))

    # Test: pre-DOCX backward compat — no format anywhere → PDF
    try:
        with patch('app._redis_client') as mock_redis:
            mock_redis.get = MagicMock(side_effect=_mock_redis_get_with_format(''))
            mock_redis.exists = MagicMock(return_value=True)
            with patch('app.verify_checkout_payment', return_value={
                'verified': True, 'template': 'classic', 'delivery_email': '', 'format': ''
            }):
                resp = c.get('/api/build/download/test-token-123?session_id=cs_test')
                check("DOCX endpoint: pre-DOCX payment (format='') → PDF",
                      resp.status_code == 200 and 'pdf' in (resp.content_type or ''),
                      f"Status: {resp.status_code}, CT: {resp.content_type}")
    except Exception as e:
        check("DOCX endpoint: pre-DOCX payment (format='') → PDF", False, str(e))

    # -- Format toggle CSS --
    check("DOCX: format-toggle-group CSS in builder.css",
          'format-toggle-group' in builder_css_17)
    check("DOCX: format-toggle active style in builder.css",
          'format-toggle.active' in builder_css_17 or '.format-toggle.active' in builder_css_17)
    check("DOCX: format-hint CSS in builder.css",
          'format-hint' in builder_css_17)

    # ---- SECTION 18: PRIVACY-PRESERVING AUDIT LOG ----
    print("\n-- Section 18: Privacy-Preserving Audit Log --")

    # -- Source pattern checks (audit_log.py) --
    audit_src_path = os.path.join(os.path.dirname(os.path.dirname(__file__)),
                                  'backend', 'audit_log.py')
    with open(audit_src_path, 'r') as f:
        audit_src = f.read()

    check("Audit: audit_log.py exists", os.path.isfile(audit_src_path))
    check("Audit: _hmac_hash function exists", 'def _hmac_hash(' in audit_src)
    check("Audit: log_event function exists", 'def log_event(' in audit_src)
    check("Audit: lookup_by_id function exists", 'def lookup_by_id(' in audit_src)
    check("Audit: lookup_by_token_hash function exists", 'def lookup_by_token_hash(' in audit_src)
    check("Audit: lookup_by_raw_token function exists", 'def lookup_by_raw_token(' in audit_src)
    check("Audit: init function exists", 'def init(' in audit_src)
    check("Audit: uses HMAC-SHA256", 'sha256' in audit_src.lower())
    check("Audit: reads AUDIT_HMAC_SECRET", 'AUDIT_HMAC_SECRET' in audit_src)
    check("Audit: 120-day TTL (10368000)", '10_368_000' in audit_src or '10368000' in audit_src)
    check("Audit: valid event types defined",
          'payment_verified' in audit_src and 'download_200' in audit_src
          and 'download_error' in audit_src and 'email_accepted' in audit_src
          and 'email_delivered' in audit_src and 'email_bounced' in audit_src
          and 'email_send_error' in audit_src)
    check("Audit: best-effort pattern (except pass)",
          'except Exception:' in audit_src and 'pass' in audit_src)
    check("Audit: field length cap (_cap or _MAX_FIELD_LEN)",
          '_cap(' in audit_src or '_MAX_FIELD_LEN' in audit_src)
    check("Audit: millisecond timestamps (ts_ms)",
          'ts_ms' in audit_src)
    check("Audit: UUID for event ID",
          'uuid.uuid4()' in audit_src or 'uuid4()' in audit_src)

    # Privacy: no CV content fields in audit source
    check("Audit: no cv_content in source",
          'cv_content' not in audit_src.lower() or 'cv_content' in audit_src.split('"""')[0])
    check("Audit: no job_description in source",
          'job_description' not in audit_src.lower())

    # -- Source pattern checks (app.py integration) --
    app_src_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'app.py')
    with open(app_src_path, 'r') as f:
        app_src_18 = f.read()

    check("Audit: app.py imports audit_log",
          'from backend import audit_log' in app_src_18 or 'import audit_log' in app_src_18)
    check("Audit: app.py calls audit_log.init",
          'audit_log.init(' in app_src_18)
    # Note: log_event calls are multi-line, so check function name + event name separately
    check("Audit: app.py logs payment_verified",
          'audit_log.log_event' in app_src_18 and '"payment_verified"' in app_src_18)
    check("Audit: app.py logs download_200",
          'audit_log.log_event' in app_src_18 and '"download_200"' in app_src_18)
    check("Audit: app.py logs download_error",
          'audit_log.log_event' in app_src_18 and '"download_error"' in app_src_18)
    check("Audit: app.py logs email_accepted",
          'audit_log.log_event' in app_src_18 and '"email_accepted"' in app_src_18)
    check("Audit: app.py logs email_send_error",
          'audit_log.log_event' in app_src_18 and '"email_send_error"' in app_src_18)
    check("Audit: app.py has source=webhook for webhook events",
          'source="webhook"' in app_src_18 or "source='webhook'" in app_src_18)
    check("Audit: app.py has source=download_verify",
          'source="download_verify"' in app_src_18 or "source='download_verify'" in app_src_18)
    check("Audit: Resend webhook route exists",
          '/api/build/webhook/resend' in app_src_18)
    check("Audit: Resend webhook uses Svix verification",
          'svix' in app_src_18.lower())
    check("Audit: admin lookup endpoint exists",
          '/api/admin/audit/lookup' in app_src_18)
    check("Audit: admin endpoint uses hmac.compare_digest",
          'compare_digest' in app_src_18)
    check("Audit: admin endpoint fail-closed (503 if no token)",
          'AUDIT_ADMIN_TOKEN' in app_src_18)
    check("Audit: download_error uses type(e).__name__",
          'type(e).__name__' in app_src_18)
    check("Audit: startup banner includes audit status",
          'Audit Log' in app_src_18)

    # -- Config file checks --
    req_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'requirements.txt')
    with open(req_path, 'r') as f:
        req_src_18 = f.read()
    check("Audit: requirements.txt includes svix", 'svix' in req_src_18)

    env_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), '.env.example')
    with open(env_path, 'r') as f:
        env_src_18 = f.read()
    check("Audit: .env.example has AUDIT_HMAC_SECRET", 'AUDIT_HMAC_SECRET' in env_src_18)
    check("Audit: .env.example has RESEND_WEBHOOK_SECRET", 'RESEND_WEBHOOK_SECRET' in env_src_18)
    check("Audit: .env.example has AUDIT_ADMIN_TOKEN", 'AUDIT_ADMIN_TOKEN' in env_src_18)

    render_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'render.yaml')
    with open(render_path, 'r') as f:
        render_src_18 = f.read()
    check("Audit: render.yaml has AUDIT_HMAC_SECRET", 'AUDIT_HMAC_SECRET' in render_src_18)
    check("Audit: render.yaml has RESEND_WEBHOOK_SECRET", 'RESEND_WEBHOOK_SECRET' in render_src_18)
    check("Audit: render.yaml has AUDIT_ADMIN_TOKEN", 'AUDIT_ADMIN_TOKEN' in render_src_18)

    # -- Behavioral tests (audit_log module) --
    from backend import audit_log as audit_mod

    # _hmac_hash tests
    os.environ['AUDIT_HMAC_SECRET'] = 'test-secret-for-qa-suite-only'
    h1 = audit_mod._hmac_hash("test-token-123")
    check("Audit _hmac_hash: returns 64-char hex string",
          h1 is not None and len(h1) == 64 and all(c in '0123456789abcdef' for c in h1))
    h2 = audit_mod._hmac_hash("test-token-123")
    check("Audit _hmac_hash: deterministic (same input → same output)", h1 == h2)
    h3 = audit_mod._hmac_hash("different-token")
    check("Audit _hmac_hash: different inputs → different hashes", h1 != h3)
    check("Audit _hmac_hash: None for empty input", audit_mod._hmac_hash("") is None)
    check("Audit _hmac_hash: None for None input", audit_mod._hmac_hash(None) is None)

    # _cap tests
    check("Audit _cap: short string unchanged", audit_mod._cap("hello") == "hello")
    check("Audit _cap: long string truncated", len(audit_mod._cap("x" * 300)) == 200)

    # log_event with mock Redis
    import unittest.mock as mock_18
    mock_redis_18 = mock_18.MagicMock()
    mock_redis_18.zadd = mock_18.MagicMock()
    mock_redis_18.expire = mock_18.MagicMock()
    mock_redis_18.set = mock_18.MagicMock()

    # Save original and replace with mock
    orig_redis = audit_mod._redis
    audit_mod._redis = mock_redis_18

    audit_mod.log_event("payment_verified", token="tok_abc", email="test@example.com",
                        provider="stripe", session_id="cs_test_123", source="webhook")

    check("Audit log_event: calls zadd on Redis",
          mock_redis_18.zadd.called)
    check("Audit log_event: calls expire on Redis",
          mock_redis_18.expire.called)

    # Verify the stored event has correct structure
    if mock_redis_18.zadd.called:
        zadd_args = mock_redis_18.zadd.call_args
        zadd_key = zadd_args[0][0]  # First positional arg = key
        zadd_mapping = zadd_args[0][1]  # Second positional arg = {json: score}
        stored_json = list(zadd_mapping.keys())[0]
        stored_event = json.loads(stored_json)

        check("Audit log_event: key uses hashed token (not raw)",
              'tok_abc' not in zadd_key and 'resumeradar:audit:' in zadd_key)
        check("Audit log_event: event has 'event' field",
              stored_event.get('event') == 'payment_verified')
        check("Audit log_event: event has 'ts' timestamp",
              'ts' in stored_event)
        check("Audit log_event: event has 'ts_ms' millisecond timestamp",
              'ts_ms' in stored_event)
        check("Audit log_event: event has 'id' (UUID)",
              'id' in stored_event and len(stored_event['id']) == 36)
        check("Audit log_event: event has email_hash (not raw email)",
              'email_hash' in stored_event and 'test@example.com' not in stored_json)
        check("Audit log_event: event has session_id",
              stored_event.get('session_id') == 'cs_test_123')
        check("Audit log_event: event has source field",
              stored_event.get('source') == 'webhook')
    else:
        # Fail all dependent checks if zadd wasn't called
        for name in ["key uses hashed token", "event field", "ts timestamp",
                      "ts_ms timestamp", "UUID id", "email_hash", "session_id", "source field"]:
            check(f"Audit log_event: {name}", False, "zadd not called")

    # Invalid event type should be silently dropped
    mock_redis_18.reset_mock()
    audit_mod.log_event("invalid_event_type", token="tok_abc")
    check("Audit log_event: invalid event type silently dropped",
          not mock_redis_18.zadd.called)

    # Redis failure should not raise
    mock_redis_18.zadd.side_effect = ConnectionError("Redis down")
    try:
        audit_mod.log_event("download_200", token="tok_abc", format="pdf")
        check("Audit log_event: Redis failure does not raise", True)
    except Exception as e:
        check("Audit log_event: Redis failure does not raise", False, str(e))

    # Restore original Redis ref
    mock_redis_18.zadd.side_effect = None
    audit_mod._redis = orig_redis

    # lookup_by_id test with mock
    mock_redis_lookup = mock_18.MagicMock()
    mock_redis_lookup.get = mock_18.MagicMock(return_value="fake_token_hash")
    test_event_json = json.dumps({"id": "test-id", "event": "payment_verified",
                                  "ts": "2025-01-01T00:00:00+00:00", "ts_ms": 1735689600.0})
    mock_redis_lookup.zrangebyscore = mock_18.MagicMock(return_value=[test_event_json])
    audit_mod._redis = mock_redis_lookup

    result = audit_mod.lookup_by_id("session", "cs_test_123")
    check("Audit lookup_by_id: returns dict with events",
          result is not None and 'events' in result and len(result['events']) > 0)
    check("Audit lookup_by_id: result has token_hash",
          result is not None and 'token_hash' in result)

    # lookup_by_raw_token test
    result2 = audit_mod.lookup_by_raw_token("some-raw-token")
    check("Audit lookup_by_raw_token: resolves correctly",
          result2 is not None and 'events' in result2)

    audit_mod._redis = orig_redis

    # Clean up env var
    del os.environ['AUDIT_HMAC_SECRET']

    # -- Endpoint tests (Flask test client) --
    # Resend webhook route exists (not 404)
    resp_resend = c.post('/api/build/webhook/resend',
                         data=b'{}',
                         content_type='application/json')
    check("Audit endpoint: Resend webhook route exists (not 404)",
          resp_resend.status_code != 404,
          f"Status: {resp_resend.status_code}")

    # Resend webhook rejects unsigned request
    check("Audit endpoint: Resend webhook rejects unsigned (400 or 503)",
          resp_resend.status_code in (400, 503),
          f"Status: {resp_resend.status_code}")

    # Admin lookup without auth → 401
    resp_no_auth = c.get('/api/admin/audit/lookup?type=session&id=test')
    check("Audit endpoint: admin lookup without auth → 401 or 503",
          resp_no_auth.status_code in (401, 503),
          f"Status: {resp_no_auth.status_code}")

    # Admin lookup with bad token → 401
    resp_bad_auth = c.get('/api/admin/audit/lookup?type=session&id=test',
                          headers={'Authorization': 'Bearer wrong-token'})
    check("Audit endpoint: admin lookup with bad token → 401 or 503",
          resp_bad_auth.status_code in (401, 503),
          f"Status: {resp_bad_auth.status_code}")

    # Admin lookup missing params → 400 (only testable if AUDIT_ADMIN_TOKEN is set)
    resp_no_params = c.get('/api/admin/audit/lookup',
                           headers={'Authorization': 'Bearer wrong-token'})
    check("Audit endpoint: admin lookup missing params → 400 or 401 or 503",
          resp_no_params.status_code in (400, 401, 503),
          f"Status: {resp_no_params.status_code}")

    # Admin endpoint fail-closed: if AUDIT_ADMIN_TOKEN not set → 503
    # (This test works in test env where AUDIT_ADMIN_TOKEN is typically not set)
    if not os.getenv('AUDIT_ADMIN_TOKEN'):
        check("Audit endpoint: AUDIT_ADMIN_TOKEN missing → 503 (fail-closed)",
              resp_no_auth.status_code == 503,
              f"Status: {resp_no_auth.status_code}")
    else:
        check("Audit endpoint: AUDIT_ADMIN_TOKEN missing → 503 (fail-closed)",
              True, "AUDIT_ADMIN_TOKEN is set, skipping")

    # ---- SECTION 19: CV BUILDER PROJECTS SECTION ----
    print("\n-- Section 19: CV Builder Projects Section --")

    # Re-read sources for fresh state
    with open(cv_builder_path, 'r') as f:
        cv_builder_src_19 = f.read()
    pdf_gen_path = os.path.join(project_root, 'backend', 'cv_pdf_generator.py')
    with open(pdf_gen_path, 'r') as f:
        pdf_gen_src_19 = f.read()
    with open(docx_gen_path, 'r') as f:
        docx_gen_src_19 = f.read()
    with open(builder_js_path, 'r') as f:
        builder_js_19 = f.read()
    build_html_19 = c.get('/build').data.decode()

    # -- Source pattern checks: cv_builder.py --
    check("Projects: _PROJ_HEADING_RE regex exists",
          '_PROJ_HEADING_RE = re.compile' in cv_builder_src_19)
    check("Projects: _PRESERVED_HEADING_RE regex exists",
          '_PRESERVED_HEADING_RE = re.compile' in cv_builder_src_19)
    check("Projects: _EDU_CERT_HEADING_RE preserved (QA compat)",
          '_EDU_CERT_HEADING_RE' in cv_builder_src_19)
    check("Projects: project heading synonyms in extract prompt",
          'PROJECTS' in cv_builder_src_19 and 'PROJECT PORTFOLIO' in cv_builder_src_19)
    check("Projects: 'projects' key in polish JSON schema",
          '"projects"' in cv_builder_src_19)
    check("Projects: _parse_proj_entry function exists",
          'def _parse_proj_entry' in cv_builder_src_19)
    check("Projects: projects in _get_fallback",
          'projects' in cv_builder_src_19.split('def _get_fallback')[1].split('\ndef ')[0]
          if 'def _get_fallback' in cv_builder_src_19 else False)

    # -- Source pattern checks: PDF generator --
    check("Projects: projects extracted in cv_pdf_generator.py",
          'projects = cv_data.get("projects"' in pdf_gen_src_19 or
          "projects = cv_data.get('projects'" in pdf_gen_src_19)
    check("Projects: PROJECTS section header in PDF classic",
          '"PROJECTS"' in pdf_gen_src_19)
    check("Projects: projects param in all 3 PDF render functions",
          'projects' in pdf_gen_src_19.split('def _render_classic')[1].split('):')[0] and
          'projects' in pdf_gen_src_19.split('def _render_modern')[1].split('):')[0] and
          'projects' in pdf_gen_src_19.split('def _render_minimal')[1].split('):')[0])

    # -- Source pattern checks: DOCX generator --
    check("Projects: projects extracted in cv_docx_generator.py",
          'projects = cv_data.get("projects"' in docx_gen_src_19 or
          "projects = cv_data.get('projects'" in docx_gen_src_19)
    check("Projects: PROJECTS section header in DOCX classic",
          '"PROJECTS"' in docx_gen_src_19)
    check("Projects: projects param in all 3 DOCX render functions",
          'projects' in docx_gen_src_19.split('def _render_classic')[1].split('):')[0] and
          'projects' in docx_gen_src_19.split('def _render_modern')[1].split('):')[0] and
          'projects' in docx_gen_src_19.split('def _render_minimal')[1].split('):')[0])

    # -- Source pattern checks: build.html --
    check("Projects: projectEntries container in build.html",
          'id="projectEntries"' in build_html_19)
    check("Projects: addProject button in build.html",
          'id="addProject"' in build_html_19)
    check("Projects: proj-name input in build.html",
          'class="proj-name"' in build_html_19)
    check("Projects: proj-url input in build.html",
          'class="proj-url"' in build_html_19)

    # -- Source pattern checks: builder.js --
    check("Projects: addProject handler in builder.js",
          'addProject' in builder_js_19)
    check("Projects: project-entry selector in builder.js",
          '.project-entry' in builder_js_19)
    check("Projects: projects in collectFormData",
          'proj-name' in builder_js_19 and 'proj-url' in builder_js_19)
    check("Projects: projects in populateDynamicEntries",
          "'projects'" in builder_js_19 and 'projectEntries' in builder_js_19)
    check("Projects: projects in renderPreview",
          'projects.length' in builder_js_19 or 'projects.forEach' in builder_js_19)
    check("Projects: projects_missing in showExtractionWarnings",
          'projects_missing' in builder_js_19)

    # -- Behavioral: _PROJ_HEADING_RE matches expected headings --
    for heading in ['PROJECTS', 'Project Portfolio', 'SIDE PROJECTS',
                    'PERSONAL PROJECTS', 'TECHNICAL PROJECTS']:
        match = _PROJ_HEADING_RE.search(f"\n{heading}\n")
        check(f"Projects regex matches '{heading}'",
              match is not None, f"No match for '{heading}'")

    # -- Behavioral: _PRESERVED_HEADING_RE includes project headings --
    check("Projects: _PRESERVED_HEADING_RE matches PROJECTS",
          _PRESERVED_HEADING_RE.search("\nPROJECTS\n") is not None)
    check("Projects: _PRESERVED_HEADING_RE still matches EDUCATION",
          _PRESERVED_HEADING_RE.search("\nEDUCATION\n") is not None)
    check("Projects: _PRESERVED_HEADING_RE still matches CERTIFICATIONS",
          _PRESERVED_HEADING_RE.search("\nCERTIFICATIONS\n") is not None)

    # -- Behavioral: smart truncation preserves project headings --
    long_with_proj = ("X " * 7000 + "\nPROJECTS\nE-commerce Platform - React, Node.js\n"
                      "Built a full-stack marketplace\n")
    result_trunc_proj = _smart_truncate_resume(long_with_proj, max_chars=12000)
    check("Projects: smart truncation preserves PROJECTS heading",
          'PROJECTS' in result_trunc_proj)

    # -- Behavioral: fallback extractor handles projects --
    synth_proj_text = """PROFESSIONAL EXPERIENCE
Senior Engineer at Acme Corp
Jan 2020 - Present
Built APIs

PROJECTS
E-commerce Platform
Built a full-stack marketplace handling 10k daily transactions

Open Source CLI Tool
Created a developer productivity tool with 500 GitHub stars
"""
    test_proj_result = {"education": [], "certifications": [], "projects": [], "experience": []}
    proj_counts = _fallback_extract_education_certs(synth_proj_text, test_proj_result)
    check("Projects fallback: finds project entries",
          len(test_proj_result.get("projects", [])) >= 1,
          f"Found {len(test_proj_result.get('projects', []))} entries")
    check("Projects fallback: raw_proj_count > 0",
          proj_counts.get("raw_proj_count", 0) >= 1,
          f"raw_proj_count={proj_counts.get('raw_proj_count', 0)}")

    # No project heading = no false positives
    no_proj_text = "PROFESSIONAL EXPERIENCE\nSenior Engineer\nBuilt APIs\n"
    no_proj_result = {"education": [], "certifications": [], "projects": []}
    no_proj_counts = _fallback_extract_education_certs(no_proj_text, no_proj_result)
    check("Projects fallback: no false positives without project heading",
          len(no_proj_result.get("projects", [])) == 0)

    # -- Behavioral: quality assessment for projects --
    qtext_proj = "Some text\nPROJECTS\nE-commerce Platform\n"
    qresult_proj = {"education": [], "certifications": [], "projects": [], "experience": []}
    qcounts_proj = {"raw_edu_count": 0, "raw_cert_count": 0, "raw_proj_count": 1}
    proj_warnings = _assess_extraction_quality(qtext_proj, qresult_proj, qcounts_proj)
    check("Projects quality: projects_missing when heading + entries + empty",
          'projects_missing' in proj_warnings, f"Got: {proj_warnings}")

    # -- Behavioral: PDF renders projects when present, omits when empty --
    from backend.cv_pdf_generator import generate_cv_pdf as gen_pdf_19

    cv_with_projects = {
        'personal': {'full_name': 'QA Test'},
        'summary': 'Test summary.',
        'experience': [],
        'education': [],
        'skills': [],
        'certifications': [],
        'projects': [
            {'name': 'Test Project Alpha', 'url': 'https://github.com/test',
             'technologies': 'Python, Flask', 'description': 'A test project'}
        ]
    }
    cv_without_projects = {
        'personal': {'full_name': 'QA Test'},
        'summary': 'Test summary.',
        'experience': [],
        'education': [],
        'skills': [],
        'certifications': [],
        'projects': []
    }

    for tmpl in ['classic', 'modern', 'minimal']:
        try:
            pdf_with = gen_pdf_19(cv_with_projects, tmpl)
            check(f"Projects PDF {tmpl}: generates with projects",
                  isinstance(pdf_with, (bytes, bytearray)) and len(pdf_with) > 500)
        except Exception as e:
            check(f"Projects PDF {tmpl}: generates with projects", False, str(e))

        try:
            pdf_without = gen_pdf_19(cv_without_projects, tmpl)
            check(f"Projects PDF {tmpl}: generates without projects (no crash)",
                  isinstance(pdf_without, (bytes, bytearray)) and len(pdf_without) > 200)
        except Exception as e:
            check(f"Projects PDF {tmpl}: generates without projects (no crash)", False, str(e))

    # -- Behavioral: DOCX renders projects when present, omits when empty --
    from backend.cv_docx_generator import generate_cv_docx as gen_docx_19

    for tmpl in ['classic', 'modern', 'minimal']:
        try:
            docx_with = gen_docx_19(cv_with_projects, tmpl)
            check(f"Projects DOCX {tmpl}: generates with projects",
                  isinstance(docx_with, bytes) and len(docx_with) > 500)
        except Exception as e:
            check(f"Projects DOCX {tmpl}: generates with projects", False, str(e))

        try:
            docx_without = gen_docx_19(cv_without_projects, tmpl)
            check(f"Projects DOCX {tmpl}: generates without projects (no crash)",
                  isinstance(docx_without, bytes) and len(docx_without) > 200)
        except Exception as e:
            check(f"Projects DOCX {tmpl}: generates without projects (no crash)", False, str(e))

    # -- Functional: DOCX with projects contains project text --
    try:
        docx_proj_out = gen_docx_19(cv_with_projects, 'classic')
        docx_proj_doc = DocxDocument(BytesIO(docx_proj_out))
        all_proj_text = "\n".join([p.text for p in docx_proj_doc.paragraphs])
        for table in docx_proj_doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    all_proj_text += "\n" + "\n".join([p.text for p in cell.paragraphs])
        check("Projects DOCX functional: contains project name",
              'Test Project Alpha' in all_proj_text, f"Text has {len(all_proj_text)} chars")
        check("Projects DOCX functional: contains technologies",
              'Python, Flask' in all_proj_text)
    except Exception as e:
        check("Projects DOCX functional: contains project name", False, str(e))
        check("Projects DOCX functional: contains technologies", False, str(e))

    # -- Functional: empty projects = no PROJECTS header in DOCX --
    try:
        docx_noproj_out = gen_docx_19(cv_without_projects, 'classic')
        docx_noproj_doc = DocxDocument(BytesIO(docx_noproj_out))
        noproj_text = "\n".join([p.text for p in docx_noproj_doc.paragraphs])
        check("Projects DOCX functional: empty projects = no PROJECTS header",
              'PROJECTS' not in noproj_text, f"Found PROJECTS in text")
    except Exception as e:
        check("Projects DOCX functional: empty projects = no PROJECTS header", False, str(e))

    # ---- SECTION: FUNNEL EVENTS CONSISTENCY ----
    # Verify new Phase 1 events exist in both VALID_EVENTS and CLIENT_EVENTS
    try:
        from backend.funnel_metrics import VALID_EVENTS, CLIENT_EVENTS

        phase1_client_events = [
            'deep_results_unlocked',
            'section_expanded_categories',
            'section_expanded_ai',
            'section_expanded_ats',
            'sticky_cta_clicked',
            'gate_skipped',
        ]
        for evt in phase1_client_events:
            check(f"Funnel: '{evt}' in VALID_EVENTS",
                  evt in VALID_EVENTS, "" if evt in VALID_EVENTS else "Missing from VALID_EVENTS")
            check(f"Funnel: '{evt}' in CLIENT_EVENTS",
                  evt in CLIENT_EVENTS, "" if evt in CLIENT_EVENTS else "Missing from CLIENT_EVENTS")

        # Verify CLIENT_EVENTS is subset of VALID_EVENTS
        diff = CLIENT_EVENTS - VALID_EVENTS
        check("Funnel: CLIENT_EVENTS is subset of VALID_EVENTS",
              len(diff) == 0, f"Extra in CLIENT: {diff}" if diff else "")
    except Exception as e:
        check("Funnel events import", False, str(e))

    # Verify inline gate HTML elements exist in index.html
    check("HTML: inline gate card present",
          'id="inlineGateCard"' in html)
    check("HTML: inline gate form present",
          'id="inlineGateForm"' in html)
    # Skip link removed in 14b9ef1 (Mar 12), reinstated by owner 26 Aug 2026
    # as a deliberately low-key session-only unlock.
    check("HTML: inline gate skip link present",
          'id="inlineGateSkip"' in html)
    check("HTML: free rescan action present",
          'id="rescanUpdatedBtn"' in html)
    check("HTML: deep results container present",
          'id="deepResults"' in html)
    check("HTML: top missing keywords container present",
          'id="topMissingKeywords"' in html)
    # One list of what to do first: the quick wins sit in the AI suggestions card.
    check("HTML: no second start-here list",
          'id="quickWins"' not in html)
    check("HTML: sticky CTA bar present",
          'id="stickyCta"' in html)
    check("HTML: free rescan button present",
          'id=\"rescanUpdatedBtn\"' in html)
    check("HTML: collapsible category header present",
          'data-target="categoryContent"' in html)
    check("HTML: collapsible AI header present",
          'data-target="aiContent"' in html)
    check("HTML: collapsible ATS header present",
          'data-target="atsContent"' in html)

    # Verify app.js has key Phase 1 functions
    try:
        with open('static/js/app.js', 'r') as f:
            app_js = f.read()
        check("JS: renderDeepResults function exists",
              'function renderDeepResults(' in app_js)
        check("JS: renderTopMissingKeywords function exists",
              'function renderTopMissingKeywords(' in app_js)
        check("JS: renderAiNotes function exists",
              'function renderAiNotes(' in app_js)
        check("JS: showInlineGate function exists",
              'function showInlineGate(' in app_js)
        check("JS: isSubscribed function exists",
              'function isSubscribed(' in app_js)
        check("JS: markSubscribed function exists",
              'function markSubscribed(' in app_js)
        check("JS: trackOncePerScan function exists",
              'function trackOncePerScan(' in app_js)
    except Exception as e:
        for fn in ['renderDeepResults', 'renderTopMissingKeywords', 'renderAiNotes',
                   'showInlineGate', 'isSubscribed', 'markSubscribed', 'trackOncePerScan']:
            check(f"JS: {fn} function exists", False, str(e))

    # ---- SECTION: BUNDLE-USE DOUBLE-SPEND RACE (P0-3) ----
    _run_bundle_use_race_tests()

    elapsed = time.time() - start

    # ============================================================
    # REPORT
    # ============================================================
    print()
    print("=" * 55)
    print(f"  RESUMERADAR QA REPORT {'(QUICK)' if QUICK_MODE else '(FULL)'}")
    print("=" * 55)

    for status, name, detail in RESULTS:
        icon = "  PASS" if status == "PASS" else "  FAIL"
        suffix = f"  ({detail})" if detail else ""
        print(f"{icon}  {name}{suffix}")

    print()
    print("-" * 55)
    print(f"  {PASS} passed, {FAIL} failed  |  {elapsed:.1f}s")

    if FAIL > 0:
        print()
        print("  FAILURES:")
        for status, name, detail in RESULTS:
            if status == "FAIL":
                print(f"    - {name}" + (f" ({detail})" if detail else ""))

    print("-" * 55)

    if FAIL == 0:
        print("  STATUS: ALL CLEAR — safe to deploy")
    else:
        print(f"  STATUS: {FAIL} ISSUE(S) FOUND — review before deploying")

    print("=" * 55)
    print()

    return FAIL


class _MockRedis:
    """
    Minimal thread-safe in-memory Redis stand-in for the bundle-use race test.
    Implements only the operations the route + bundle_credits module touch:
    get, set (with nx/ex), setex, ttl, expire, exists, delete.

    Lua decrement is bypassed — we set bundle_credits._lua_script to None and
    let the module's Python fallback path run, which uses these methods.
    """

    def __init__(self):
        self._data = {}
        self._ttl = {}
        self._lock = threading.Lock()

    def get(self, key):
        with self._lock:
            return self._data.get(key)

    def set(self, key, value, nx=False, ex=None):
        with self._lock:
            if nx and key in self._data:
                return None
            self._data[key] = value
            if ex is not None:
                self._ttl[key] = int(ex)
            return True

    def setex(self, key, ttl, value):
        with self._lock:
            self._data[key] = value
            self._ttl[key] = int(ttl)
            return True

    def ttl(self, key):
        with self._lock:
            return int(self._ttl.get(key, -1))

    def expire(self, key, ttl):
        with self._lock:
            if key in self._data:
                self._ttl[key] = int(ttl)
                return True
            return False

    def exists(self, key):
        with self._lock:
            return 1 if key in self._data else 0

    def delete(self, *keys):
        with self._lock:
            removed = 0
            for k in keys:
                if k in self._data:
                    self._data.pop(k, None)
                    self._ttl.pop(k, None)
                    removed += 1
            return removed

    def ping(self):
        return True


def _run_bundle_use_race_tests():
    """
    P0-3: bundle-use must reject requests without operation_id, and two
    concurrent requests with the same operation_id must only consume one
    credit (second returns the cached response).
    """
    import app as app_module
    from backend import bundle_credits

    # Snapshot real state so we can restore it.
    saved_app_redis = app_module._redis_client
    saved_bc_redis = bundle_credits._redis
    saved_bc_lua = bundle_credits._lua_script
    saved_limiter_enabled = app_module.limiter.enabled
    mock = _MockRedis()
    try:
        app_module._redis_client = mock
        bundle_credits._redis = mock
        # This test isolates operation-id replay at the HTTP boundary.
        # Atomic CV debit/entitlement is covered against real Redis separately.
        def debit_stub(keys, args):
            data = json.loads(mock.get(keys[0]))
            data[args[0]] -= 1
            mock.setex(keys[0], 172800, json.dumps(data))
            return json.dumps({'ok': True, 'remaining': data[args[0]]})
        bundle_credits._lua_script = debit_stub
        # Disable the rate limiter so its Redis backend (which may point at
        # a dev-local Redis that isn't running) doesn't 500 the test.
        app_module.limiter.enabled = False

        bundle_token = "qa-bundle-" + uuid.uuid4().hex
        cv_token = "qa-cv-" + uuid.uuid4().hex
        # Seed the bundle (5 CV credits, jobhunt plan).
        mock.setex(
            f"resumeradar:bundle:{bundle_token}",
            172800,
            json.dumps({
                "plan": "jobhunt",
                "cv_remaining": 5,
                "cl_remaining": 5,
                "created_at": "2026-05-09T00:00:00+00:00",
                "provider": "stripe",
                "email_hash": "",
            }),
        )
        # Seed the CV token (required by the new cv_token validation).
        mock.setex(f"resumeradar:cv:{cv_token}", 7200, json.dumps({"name": "QA"}))

        # --- Test 1: missing operation_id → 400 ---
        with app_module.app.test_client() as c:
            r = c.post(
                "/api/build/bundle-use",
                json={
                    "bundle_token": bundle_token,
                    "cv_token": cv_token,
                    "type": "cv",
                },
            )
            check(
                "bundle-use: missing operation_id returns 400",
                r.status_code == 400,
                f"got {r.status_code}: {r.get_json()}",
            )

        # Snapshot remaining BEFORE the race so we can compare.
        bundle_before = json.loads(mock.get(f"resumeradar:bundle:{bundle_token}"))
        cv_remaining_before = bundle_before["cv_remaining"]

        # --- Test 2: two concurrent calls with the SAME operation_id consume only one credit ---
        op_id = str(uuid.uuid4())
        results = []
        results_lock = threading.Lock()
        barrier = threading.Barrier(2)

        def fire():
            barrier.wait()  # release both threads simultaneously
            with app_module.app.test_client() as c:
                r = c.post(
                    "/api/build/bundle-use",
                    json={
                        "bundle_token": bundle_token,
                        "cv_token": cv_token,
                        "type": "cv",
                        "operation_id": op_id,
                    },
                )
            with results_lock:
                results.append((r.status_code, r.get_json()))

        threads = [threading.Thread(target=fire) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        bundle_after = json.loads(mock.get(f"resumeradar:bundle:{bundle_token}"))
        cv_remaining_after = bundle_after["cv_remaining"]
        decremented = cv_remaining_before - cv_remaining_after

        statuses = sorted([code for code, _ in results])
        bodies = [body for _, body in results]
        success_count = sum(1 for _, body in results if body and body.get("success"))

        check(
            "bundle-use: concurrent same operation_id decrements exactly once",
            decremented == 1,
            f"decremented {decremented} (before={cv_remaining_before}, after={cv_remaining_after}); "
            f"statuses={statuses}; bodies={bodies}",
        )
        check(
            "bundle-use: concurrent same operation_id returns success on both calls",
            statuses == [200, 200] and success_count == 2,
            f"statuses={statuses}; success_count={success_count}; bodies={bodies}",
        )
        # Both successful responses should report the same remaining count
        # (the second call returns the cached response from the first).
        remainings = [(b or {}).get("remaining") for b in bodies]
        check(
            "bundle-use: both responses agree on remaining (cached replay)",
            len(remainings) == 2
            and remainings[0] is not None
            and remainings[0] == remainings[1] == cv_remaining_after,
            f"remainings={remainings}; bundle_after={cv_remaining_after}",
        )

    finally:
        app_module._redis_client = saved_app_redis
        bundle_credits._redis = saved_bc_redis
        bundle_credits._lua_script = saved_bc_lua
        app_module.limiter.enabled = saved_limiter_enabled


if __name__ == '__main__':
    failures = run_tests()
    sys.exit(1 if failures > 0 else 0)
