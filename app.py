"""
ATS Job Scanner — Main Application
A tool that helps job seekers optimize their resumes for ATS systems.
Built by Olushola Oladipupo
"""

import io
import os
import time
import posixpath
import json
import uuid
import hmac as hmac_module
import secrets
import threading
import ipaddress
import html as html_module
import re as re_module
from datetime import datetime, timezone, timedelta
from flask import Flask, request, jsonify, render_template, send_from_directory, Response, abort, make_response
from flask_cors import CORS
from flask_limiter import Limiter
from dotenv import load_dotenv
from werkzeug.exceptions import RequestEntityTooLarge
from werkzeug.formparser import FormDataParser
from werkzeug.middleware.proxy_fix import ProxyFix

from backend import log_safe
from backend.resume_parser import parse_resume, too_short_for_a_cv
from backend.upload_reader import read_upload
from backend.fix_ranker import rank_fixes
from backend.transferable_skills import find_bridges
from backend.keyword_engine import extract_keywords_from_text, calculate_match, analyze_ats_formatting, calculate_recruiter_tips_score, analyze_requirements, locate_job_terms, keyword_display_map, explain_match
from backend.ai_analyzer import get_ai_suggestions, generate_cover_letter, enhance_bullet_point, generate_resume_summary, generate_clinic_rewrite, BILLED, FROM_CACHE
from backend.report_generator import generate_pdf_report
from backend.score_format import whole_percent
from backend import report_signing
from backend.cv_builder import polish_cv_sections, extract_and_polish
from backend.role_content import ROLE_CONTENT
from backend.site_copy import STRAPLINE, PRIVACY_LINE
from backend.cv_pdf_generator import generate_cv_pdf
from backend.cv_docx_generator import generate_cv_docx
from backend.stripe_utils import (
    load_stripe,
    create_checkout_session, verify_checkout_payment, verify_webhook_signature,
    create_bundle_checkout_session, verify_bundle_payment,
)
from backend.paystack_utils import (
    create_paystack_transaction,
    verify_paystack_payment,
    verify_paystack_webhook,
    format_naira_price,
    create_paystack_bundle_transaction,
)
from backend import audit_log
from backend import ai_cache
from backend import ai_budget
from backend import ai_metrics
from backend import ai_ratelimit
from backend import bundle_credits
from backend import funnel_metrics
from backend import feedback
from backend import clinic

# Load environment variables (override=True ensures .env values take priority)
load_dotenv(override=True)

class _FormParser(FormDataParser):
    """Holds every kind of form to the same number of fields."""

    def _parse_urlencoded(self, stream, *args):
        body = stream.read()
        if body.count(b'&') >= self.max_form_parts:
            raise RequestEntityTooLarge()
        return super()._parse_urlencoded(io.BytesIO(body), *args)


class _Request(Flask.request_class):
    """Uploads stay in memory on every route, so no CV can be left on disk if
    the process dies. Werkzeug's default spills an upload over 500 KB to a
    temporary file; MAX_CONTENT_LENGTH (5 MB) bounds the memory this uses."""

    form_data_parser_class = _FormParser

    def _get_file_stream(self, total_content_length, content_type, filename=None, content_length=None):
        return io.BytesIO()

    @property
    def max_content_length(self):
        """Only a file upload may use the full 5 MB. Everything else a page
        sends is text: the longest CV and job description we accept come to
        0.3 MB at most."""
        limit = super().max_content_length
        if self.mimetype == 'multipart/form-data':
            return limit
        return min(limit, MAX_TEXT_BODY_LENGTH)


# Initialize Flask app
app = Flask(
    __name__,
    template_folder='templates',
    static_folder='static'
)
app.request_class = _Request
app.secret_key = os.getenv('FLASK_SECRET_KEY', secrets.token_hex(32))

# CORS: lock to known production origins. Webhook routes are POST-from-Stripe/
# Paystack/Resend (validated by signature), so origin doesn't gate them.
_ALLOWED_ORIGINS = [
    "https://resumeradar.sholastechnotes.com",
    "https://resumeradar.io",
    "https://www.resumeradar.io",
]
CORS(
    app,
    resources={r"/api/*": {"origins": _ALLOWED_ORIGINS}},
    supports_credentials=False,
)

# Trust exactly one X-Forwarded-* hop from Render's proxy. ProxyFix strips
# any client-supplied values, so attackers can't spoof X-Forwarded-For to
# bypass per-IP rate limits.
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)


def _log_crash(exc_info):
    """Log an uncaught error without its message, which can quote the request."""
    app.logger.error("Exception on %s [%s]\n%s", log_safe.address(request.path),
                     request.method, log_safe.where(exc_info))


app.log_exception = _log_crash
# werkzeug is Flask's development server; production doesn't run it.
log_safe.set_up_logging(app.name, 'werkzeug')

# Cloudflare's published edge ranges. Only a request whose TCP peer is in one
# of these came through Cloudflare, so only then is CF-Connecting-IP real.
# Source: https://www.cloudflare.com/ips-v4 and https://www.cloudflare.com/ips-v6
# (the same list as GET https://api.cloudflare.com/client/v4/ips), fetched
# 20 Nov 2026. Cloudflare rarely changes these; if it adds a range, visitors
# behind it fall back to being keyed on the edge address until this is updated.
_CLOUDFLARE_NETWORKS = tuple(ipaddress.ip_network(cidr) for cidr in (
    # IPv4
    '173.245.48.0/20', '103.21.244.0/22', '103.22.200.0/22', '103.31.4.0/22',
    '141.101.64.0/18', '108.162.192.0/18', '190.93.240.0/20', '188.114.96.0/20',
    '197.234.240.0/22', '198.41.128.0/17', '162.158.0.0/15', '104.16.0.0/13',
    '104.24.0.0/14', '172.64.0.0/13', '131.0.72.0/22',
    # IPv6
    '2400:cb00::/32', '2606:4700::/32', '2803:f800::/32', '2405:b500::/32',
    '2405:8100::/32', '2a06:98c0::/29', '2c0f:f248::/32',
))


def _is_cloudflare_ip(addr):
    """True if addr is inside one of Cloudflare's published edge ranges."""
    try:
        ip = ipaddress.ip_address((addr or '').strip())
    except ValueError:
        return False
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return any(ip in net for net in _CLOUDFLARE_NETWORKS)


def _client_ip():
    """
    The real client IP, for rate-limit and quota keys.

    request.remote_addr is NOT usable on its own. Production sits behind
    Cloudflare, and the address the app sees is a Cloudflare edge node:
    verified in the Render access logs, where a single client's consecutive
    requests arrived as 172.68.229.194, 172.69.224.38, 172.69.224.39 and
    162.158.216.204 (all inside the ranges above). Keying a limit on that is
    wrong twice over: one user rotates across many edge IPs (so the cap never
    accumulates), while unrelated users share one edge IP (so they share a cap
    and lock each other out).

    Cloudflare sets CF-Connecting-IP to the true client address and overwrites
    any client-supplied value, so it is trustworthy, but only when the request
    actually came from Cloudflare. Anyone reaching the Render origin directly
    could send any CF-Connecting-IP they like and get a fresh quota bucket per
    request. So the header is read only when remote_addr (the peer Render's
    proxy saw, via ProxyFix x_for=1) is a Cloudflare edge address. Otherwise
    remote_addr itself is the key, which is also what local development uses.
    IPv6 addresses are keyed by their /64 (see _visitor_key).
    """
    remote = (request.remote_addr or '').strip()
    if _is_cloudflare_ip(remote):
        forwarded = request.headers.get('CF-Connecting-IP', '')
        if forwarded:
            # Take one address, bounded, and only if it parses. The value
            # becomes part of a Redis key, so an unvalidated header would let
            # a caller mint unlimited quota buckets.
            candidate = forwarded.split(',')[0].strip()[:45]
            try:
                return _visitor_key(ipaddress.ip_address(candidate))
            except ValueError:
                pass
    try:
        return _visitor_key(ipaddress.ip_address(remote))
    except ValueError:
        return remote or 'unknown'


def _visitor_key(ip):
    """
    One key per visitor. IPv4: the address. IPv6: its /64, because an ISP
    hands each customer a whole /64 and they can use any address in it, so
    keying on the full address would give one person billions of buckets.
    """
    if ip.version == 6:
        if ip.ipv4_mapped:
            return str(ip.ipv4_mapped)
        return str(ipaddress.ip_network(f'{ip}/64', strict=False))
    return str(ip)


def _daily_limit_message(tool):
    """The 429 text for a per-visitor daily tool cap, from ai_ratelimit."""
    return f"Daily limit reached ({ai_ratelimit.DAILY_LIMITS[tool]} per day). Try again tomorrow."

_redis_limiter_uri = os.getenv('REDIS_URL', 'memory://')
limiter = Limiter(
    app=app,
    # Key on the real visitor, not the Cloudflare edge. See _client_ip().
    key_func=_client_ip,
    default_limits=["5000 per day", "1500 per hour"],
    storage_uri=_redis_limiter_uri,
    # Redis blip must degrade rate limiting, not 500 every limited route
    swallow_errors=True,
    in_memory_fallback_enabled=True,
    # A Redis that stops answering must not hold requests, or the upload queue.
    storage_options={'socket_timeout': 2.0, 'socket_connect_timeout': 2.0},
)

# Exempt static assets from rate limiting — they'd burn through global limits during spikes
@limiter.request_filter
def _exempt_static():
    return request.path.startswith('/static/')

# File upload configuration
ALLOWED_EXTENSIONS = {'pdf', 'docx'}
MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5MB max file size
MAX_TEXT_BODY_LENGTH = 600_000  # any body that is not a file upload

app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH

# The visitor waits for Beehiiv's answer, so the page can say what really
# happened (#159). Only one per Gunicorn worker waits on Beehiiv at a time, so a
# slow Beehiiv holds one of its 4 to 6 threads, and another for a moment.
_beehiiv_slots = threading.BoundedSemaphore(1)
_BEEHIIV_SLOT_WAIT = 1  # seconds for the place, so people signing up together get in
_BEEHIIV_TIMEOUT = (2, 4)  # seconds to connect, then to answer

# ============================================================
# SCAN COUNTER (Redis-backed, persistent across deploys)
# ============================================================
# Set REDIS_URL in Render env vars (from Upstash free tier).
# Falls back to in-memory counting if Redis is unavailable.
_redis_client = None
# The AI budget keeps this client even when Redis is down at startup.
# redis-py reconnects on the next command, so it counts again once Redis is
# back, and refuses AI calls until then instead of running uncapped.
_ai_redis_client = None
_REDIS_KEY = 'resumeradar:scan_count'

try:
    _redis_url = os.getenv('REDIS_URL')
    if _redis_url:
        import redis
        _redis_client = redis.from_url(
            _redis_url,
            decode_responses=True,
            socket_timeout=2.0,
            socket_connect_timeout=2.0,
            health_check_interval=30,
            retry_on_timeout=False,
        )
        _ai_redis_client = _redis_client
        _redis_client.ping()  # Verify connection
        # Seed the counter if it doesn't exist yet
        if _redis_client.get(_REDIS_KEY) is None:
            _redis_client.set(_REDIS_KEY, int(os.getenv('SCAN_COUNT_BASE', '150')))
        print("📊 Scan counter: Redis connected (persistent)")
    else:
        print("📊 Scan counter: in-memory fallback (no REDIS_URL)")
except Exception as e:
    print(f"📊 Scan counter: in-memory fallback (Redis error: {e})")
    _redis_client = None

# Initialize audit log module with Redis client
audit_log.init(_redis_client)

# Initialize AI cost economics modules (2E)
ai_cache.init(_redis_client)
ai_budget.init(_ai_redis_client)
ai_metrics.init(_redis_client)
ai_ratelimit.init(_redis_client)
clinic.init(_redis_client)
bundle_credits.init(_redis_client)
funnel_metrics.init(_redis_client)
feedback.init(_redis_client)

# In-memory fallback
_fallback_count = int(os.getenv('SCAN_COUNT_BASE', '150'))
_counter_lock = threading.Lock()


def _read_scan_count():
    """Read the current scan count."""
    if _redis_client:
        try:
            return int(_redis_client.get(_REDIS_KEY) or 0)
        except Exception:
            return _fallback_count
    return _fallback_count


def _increment_scan_count():
    """Increment and return the new scan count, plus track hourly velocity."""
    global _fallback_count
    if _redis_client:
        try:
            count = _redis_client.incr(_REDIS_KEY)
            # Track hourly scan velocity for social proof
            hour_key = f'resumeradar:scans_hour:{datetime.now(timezone.utc).strftime("%Y%m%d%H")}'
            _redis_client.incr(hour_key)
            _redis_client.expire(hour_key, 7200)  # expire after 2 hours
            return count
        except Exception:
            pass
    # Fallback: in-memory
    with _counter_lock:
        _fallback_count += 1
        return _fallback_count


def _read_scan_velocity():
    """Read the number of scans in the current hour."""
    if _redis_client:
        try:
            hour_key = f'resumeradar:scans_hour:{datetime.now(timezone.utc).strftime("%Y%m%d%H")}'
            return int(_redis_client.get(hour_key) or 0)
        except Exception:
            return 0
    return 0


# Public base URL for payment callbacks — env var preferred over request.host_url
# which can be unreliable behind proxies/CDNs
_public_base_url = os.getenv('PUBLIC_BASE_URL', '').rstrip('/')


def _get_base_url():
    """
    Return trusted base URL for payment callbacks.

    PUBLIC_BASE_URL is required in production: request.host_url derives from
    the client-controlled Host header, which must never shape payment
    callback URLs. The fallback exists for local development only.
    """
    if _public_base_url:
        return _public_base_url
    if os.getenv('RENDER'):
        # Misconfigured production — refuse to build a callback URL from a
        # spoofable Host header. Callers' try/except turns this into a 500.
        raise RuntimeError("PUBLIC_BASE_URL not configured")
    print("WARNING: PUBLIC_BASE_URL not set — using request.host_url (dev only)")
    return request.host_url.rstrip('/')


# Input size ceilings for /api/scan, the cover letter and the clinic. The keyword engine's cost grows with
# text length (measured ~18s of CPU per MB), and the 5MB body cap alone let
# one request hold a worker for ~90s. Real CVs and job adverts are a small
# fraction of these limits: a long six-page CV is about 25,000 characters.
MAX_JOB_DESCRIPTION_CHARS = 20_000
MAX_RESUME_CHARS = 50_000
JOB_DESCRIPTION_TOO_LONG_MESSAGE = f"The job description is too long. Please paste just the job advert (up to {MAX_JOB_DESCRIPTION_CHARS:,} characters)."
RESUME_TEXT_TOO_LONG_MESSAGE = f"Your CV text is too long. Please paste just your CV (up to {MAX_RESUME_CHARS:,} characters)."
WRONG_FILE_TYPE_MESSAGE = "That file isn't a PDF or DOCX. Please choose one of those or paste your CV text."
FILE_TOO_SHORT_MESSAGE = "We found almost no text in that file, so we can't score it. Please paste your CV text instead."
FILE_TOO_LARGE_MESSAGE = "Your CV is too large. Please choose a file under 5MB or paste your CV text."
TOO_MUCH_TEXT_MESSAGE = (f"That is too much text. Please paste just your CV (up to {MAX_RESUME_CHARS:,} characters) "
                         f"and the job advert (up to {MAX_JOB_DESCRIPTION_CHARS:,} characters).")


def _too_long(text, limit):
    """Is text over a limit we quote to visitors? Browsers send each line break
    in a form as two characters (\\r\\n), and nobody counts it as two."""
    return len(text) - text.count('\r\n') > limit


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


# Everyone's uploads share one queue, so a visitor may only use so much of its
# processor time in 5 minutes. The first part of every file is free. That covers
# an ordinary CV, so people who share an address don't use up each other's.
# Counted in the rate limiter's own storage. If that is down nobody is paused.
READING_SECONDS_ALLOWED = 6
READING_WINDOW_SECONDS = 300
FREE_SECONDS_PER_FILE = 0.3


def _count_reading_time(visitor, seconds, give_back=False):
    """Count a file's processor time against its sender, or take that back."""
    used = round((seconds - FREE_SECONDS_PER_FILE) * 1000)
    if used > 0 and limiter.enabled:
        try:
            limiter.storage.incr(f'reading-time:{visitor}', READING_WINDOW_SECONDS,
                                 amount=-used if give_back else used)
        except Exception as e:
            print(f"Reading time not counted: {log_safe.describe(e)}")


def _parse_upload(resume_file, visitor, **options):
    """Read an uploaded CV that allowed_file() has accepted. Every upload route
    uses this, so each file is read under upload_reader's memory and time limits.
    The file is only ever in memory, and is dropped as soon as it is read, not
    when the request ends."""
    file_type = resume_file.filename.rsplit('.', 1)[1].lower()

    def paused():
        try:
            return limiter.enabled and limiter.storage.get(f'reading-time:{visitor}') >= READING_SECONDS_ALLOWED * 1000
        except Exception:
            return False

    try:
        result = read_upload(resume_file.stream.getvalue(), file_type, paused=paused, **options)
        _count_reading_time(visitor, result.get('seconds', 0))
        # The same minimum as pasted text: a CV made of pictures would score 0%.
        if result.get('text') and too_short_for_a_cv(result['text']):
            result = {**result, 'text': None, 'error': FILE_TOO_SHORT_MESSAGE}
        return result
    finally:
        resume_file.close()


# ============================================================
# ROUTES
# ============================================================

# The paid CV builder is switched off (Nov 2026): ResumeRadar runs as a free
# scanner only. Every builder page, checkout, download and payment webhook
# returns 404 unless CV_BUILDER_ENABLED=true. The code stays so it can be
# restored later (the QA suite turns it on to keep testing it). The Resend
# delivery webhook stays open because scan-report emails use it too. The
# bullet and summary tools were only used by the builder page, so their AI
# routes are off with it.
_BUILDER_ONLY_AI_ROUTES = ('/api/tools/enhance-bullet', '/api/tools/generate-summary')


@app.before_request
def _cv_builder_disabled():
    if os.getenv('CV_BUILDER_ENABLED', 'false').lower() == 'true':
        return None
    path = request.path
    if path == '/api/build/webhook/resend':
        return None
    if (path == '/build' or path.startswith('/build/') or path.startswith('/api/build/')
            or path.rstrip('/') in _BUILDER_ONLY_AI_ROUTES
            or (path.startswith('/static/')
                and posixpath.basename(posixpath.normpath(path)) in ('builder.js', 'builder.css'))):
        abort(404)


@app.before_request
def _refuse_too_large():
    """Refuse an over-limit request before any route runs. Flask only notices
    when a route first reads the body, where the route's own `except Exception`
    can turn the refusal into "Something went wrong"."""
    if (request.content_length or 0) > request.max_content_length:
        abort(413)


@app.context_processor
def _site_copy():
    """Make the shared wording available to every template."""
    return {"strapline": STRAPLINE, "privacy_line": PRIVACY_LINE}


@app.route('/', methods=['GET', 'POST'])
@limiter.exempt
def index():
    """Serve the main application page with dynamic OG image based on score tier.

    A POST only comes from a scan form whose script did not run. Its fields have
    no names, so it carries no text; the page then says why nothing happened.
    """
    score_tier = request.args.get('score_tier', '')
    og_images = {
        'low': 'og-score-low.png',
        'mid': 'og-score-mid.png',
        'high': 'og-score-high.png',
    }
    og_image = og_images.get(score_tier, 'og-image.png')
    return render_template('index.html', og_image=og_image, role=None, role_slug=None,
                           not_sent=request.method == 'POST')


# ── Programmatic SEO: role-specific landing pages ──────────────────
ROLE_PAGES = {
    "software-engineer": {
        "title": "Software Engineer",
        "h1": "Does your software engineering resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Software Engineers. Scan your resume against any software engineering job description and see your keyword match estimate.",
        "keywords": ["Python", "Java", "JavaScript", "TypeScript", "React", "Node.js", "AWS", "Docker", "Kubernetes", "CI/CD", "Git", "SQL", "REST APIs", "Agile", "microservices"],
    },
    "data-analyst": {
        "title": "Data Analyst",
        "h1": "Does your data analyst resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Data Analysts. Upload your resume and a job description to see missing keywords like SQL, Tableau, and Python.",
        "keywords": ["SQL", "Python", "Tableau", "Power BI", "Excel", "data visualization", "ETL", "statistics", "A/B testing", "data modeling", "R", "Looker", "BigQuery", "stakeholder management"],
    },
    "project-manager": {
        "title": "Project Manager",
        "h1": "Does your project manager resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Project Managers. See if your resume has the right keywords for PM roles, such as Agile, Scrum, stakeholder management, and more.",
        "keywords": ["Agile", "Scrum", "PMP", "PRINCE2", "stakeholder management", "Jira", "Confluence", "risk management", "budgeting", "Kanban", "sprint planning", "cross-functional", "roadmap"],
    },
    "product-manager": {
        "title": "Product Manager",
        "h1": "Does your product manager resume show what the job description asks for?",
        "desc": "Free ATS resume scanner for Product Managers. Check your resume for the keywords in a PM job description, such as roadmap, user research, and OKRs.",
        "keywords": ["product strategy", "roadmap", "user research", "A/B testing", "Agile", "Scrum", "Jira", "data-driven", "stakeholder management", "OKRs", "KPIs", "market research", "PRD"],
    },
    "cloud-engineer": {
        "title": "Cloud Engineer",
        "h1": "Does your cloud engineer resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Cloud Engineers. Scan your resume for keywords like AWS, Azure, Terraform, and Kubernetes.",
        "keywords": ["AWS", "Azure", "GCP", "Terraform", "Kubernetes", "Docker", "CI/CD", "CloudFormation", "Linux", "networking", "IAM", "serverless", "Lambda", "EC2", "S3"],
    },
    "devops-engineer": {
        "title": "DevOps Engineer",
        "h1": "Does your DevOps resume show what the job description asks for?",
        "desc": "Free ATS resume checker for DevOps Engineers. See if your resume has the right keywords, such as CI/CD, Kubernetes, Terraform, Docker, and more.",
        "keywords": ["CI/CD", "Docker", "Kubernetes", "Terraform", "Ansible", "Jenkins", "GitHub Actions", "AWS", "Linux", "monitoring", "Prometheus", "Grafana", "infrastructure as code", "Python", "Bash"],
    },
    "data-scientist": {
        "title": "Data Scientist",
        "h1": "Does your data science resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Data Scientists. Upload your resume and see if it includes key terms like machine learning, Python, TensorFlow, and NLP.",
        "keywords": ["Python", "machine learning", "deep learning", "TensorFlow", "PyTorch", "NLP", "SQL", "statistics", "scikit-learn", "data visualization", "A/B testing", "R", "Spark", "pandas"],
    },
    "ux-designer": {
        "title": "UX Designer",
        "h1": "Does your UX design resume show what the job description asks for?",
        "desc": "Free ATS resume checker for UX Designers. See if your resume has the right keywords, such as user research, Figma, wireframing, prototyping, and more.",
        "keywords": ["user research", "Figma", "wireframing", "prototyping", "usability testing", "design thinking", "information architecture", "user flows", "accessibility", "Sketch", "Adobe XD", "responsive design"],
    },
    "cybersecurity-analyst": {
        "title": "Cybersecurity Analyst",
        "h1": "Does your cybersecurity resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Cybersecurity professionals. Scan for keywords like SIEM, penetration testing, incident response, and compliance.",
        "keywords": ["SIEM", "penetration testing", "incident response", "vulnerability assessment", "firewall", "IDS/IPS", "SOC", "compliance", "NIST", "ISO 27001", "risk assessment", "threat intelligence", "encryption"],
    },
    "business-analyst": {
        "title": "Business Analyst",
        "h1": "Does your business analyst resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Business Analysts. See if your resume includes requirements gathering, stakeholder management, SQL, and other key BA terms.",
        "keywords": ["requirements gathering", "stakeholder management", "SQL", "data analysis", "process mapping", "Jira", "Confluence", "user stories", "UAT", "business intelligence", "Power BI", "Agile"],
    },
    "solutions-architect": {
        "title": "Solutions Architect",
        "h1": "Does your solutions architect resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Solutions Architects. Check for keywords like AWS, Azure, microservices, and system design.",
        "keywords": ["AWS", "Azure", "GCP", "microservices", "system design", "cloud architecture", "Terraform", "Kubernetes", "API design", "security", "networking", "high availability", "scalability", "serverless"],
    },
    "frontend-developer": {
        "title": "Frontend Developer",
        "h1": "Does your frontend developer resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Frontend Developers. See if your resume includes React, TypeScript, CSS, and other key frontend keywords.",
        "keywords": ["React", "TypeScript", "JavaScript", "HTML", "CSS", "Next.js", "Vue", "Angular", "Tailwind", "responsive design", "accessibility", "Git", "REST APIs", "testing", "webpack"],
    },
    "backend-developer": {
        "title": "Backend Developer",
        "h1": "Does your backend developer resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Backend Developers. Scan for keywords like Python, Java, Node.js, microservices, and SQL.",
        "keywords": ["Python", "Java", "Node.js", "Go", "SQL", "PostgreSQL", "MongoDB", "REST APIs", "microservices", "Docker", "AWS", "Redis", "message queues", "CI/CD", "testing"],
    },
    "scrum-master": {
        "title": "Scrum Master",
        "h1": "Does your Scrum Master resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Scrum Masters. Check for Agile, sprint planning, retrospectives, and other key Scrum terms.",
        "keywords": ["Scrum", "Agile", "sprint planning", "retrospectives", "Jira", "Confluence", "Kanban", "SAFe", "coaching", "facilitation", "user stories", "velocity", "burndown", "cross-functional teams"],
    },
    "machine-learning-engineer": {
        "title": "Machine Learning Engineer",
        "h1": "Does your ML engineer resume show what the job description asks for?",
        "desc": "Free ATS resume checker for Machine Learning Engineers. Scan for PyTorch, TensorFlow, MLOps, and other ML keywords.",
        "keywords": ["Python", "PyTorch", "TensorFlow", "MLOps", "deep learning", "NLP", "computer vision", "Kubernetes", "Docker", "AWS SageMaker", "model deployment", "feature engineering", "scikit-learn", "LLM"],
    },
}


@app.route('/ats-resume-checker/<role_slug>')
@limiter.exempt
def role_landing(role_slug):
    """Serve role-specific landing page for programmatic SEO."""
    role = ROLE_PAGES.get(role_slug)
    if not role:
        return render_template('404.html'), 404
    score_tier = request.args.get('score_tier', '')
    og_images = {
        'low': 'og-score-low.png',
        'mid': 'og-score-mid.png',
        'high': 'og-score-high.png',
    }
    og_image = og_images.get(score_tier, 'og-image.png')
    content = ROLE_CONTENT.get(role_slug)
    related = []
    if content:
        for rslug in content.get("related", []):
            rrole = ROLE_PAGES.get(rslug)
            if rrole:
                related.append({"slug": rslug, "title": rrole["title"]})
    return render_template('index.html', og_image=og_image, role=role, role_slug=role_slug,
                           role_content=content, related_roles=related)


@app.route('/ats-resume-checker')
@app.route('/ats-resume-checker/')
@limiter.exempt
def role_hub():
    """Hub page for the role-specific checker cluster (internal-link anchor)."""
    roles = [{"slug": slug, "title": r["title"], "desc": r["desc"]} for slug, r in ROLE_PAGES.items()]
    return render_template('role_hub.html', roles=roles)


@app.route('/privacy')
@limiter.exempt
def privacy():
    """Plain-language privacy page. Its claims mirror backend/site_copy.py."""
    return render_template('privacy.html')


@app.route('/share')
@limiter.exempt
def share_page():
    """Ready-made text and a QR code for sharing the free scan with a group."""
    return render_template('share.html')


@app.route('/favicon.ico')
@limiter.exempt
def favicon():
    """Serve favicon from static folder (browsers request this from root)."""
    return send_from_directory(app.static_folder, 'favicon.ico', mimetype='image/vnd.microsoft.icon')


@app.route('/apple-touch-icon.png')
@app.route('/apple-touch-icon-precomposed.png')
@limiter.exempt
def apple_touch_icon():
    """Serve apple-touch-icon (iPhones request this from root)."""
    return send_from_directory(os.path.join(app.static_folder, 'images'), 'apple-touch-icon.png', mimetype='image/png')


@app.route('/robots.txt')
@limiter.exempt
def robots_txt():
    """Serve robots.txt for search engine crawlers."""
    return send_from_directory(app.static_folder, 'robots.txt', mimetype='text/plain')


@app.route('/llms.txt')
@limiter.exempt
def llms_txt():
    """Serve llms.txt for AI crawlers and answer engines."""
    return send_from_directory(app.static_folder, 'llms.txt', mimetype='text/plain')


# Honest lastmod dates — update ONLY when the page's content actually changes.
# (Previously datetime.now() on every request, which teaches Google to
# distrust the field entirely.)
LASTMOD_CORE = '2026-12-28'   # / and /privacy (home page wording)
LASTMOD_ROLES = '2026-12-28'  # role pages + hub (claims with no source removed)


@app.route('/sitemap.xml')
@limiter.exempt
def sitemap_xml():
    """Serve sitemap.xml for search engines and AI crawlers."""
    base = 'https://resumeradar.sholastechnotes.com'
    pages = [
        {'loc': f'{base}/', 'priority': '1.0', 'changefreq': 'weekly', 'lastmod': LASTMOD_CORE},
        {'loc': f'{base}/ats-resume-checker/', 'priority': '0.8', 'changefreq': 'monthly', 'lastmod': LASTMOD_ROLES},
    ]
    pages.append({'loc': f'{base}/privacy', 'priority': '0.3', 'changefreq': 'yearly', 'lastmod': LASTMOD_CORE})
    # Add programmatic SEO role pages
    for slug in ROLE_PAGES:
        pages.append({'loc': f'{base}/ats-resume-checker/{slug}', 'priority': '0.7', 'changefreq': 'monthly', 'lastmod': LASTMOD_ROLES})
    xml_entries = '\n'.join(
        f'  <url>\n'
        f'    <loc>{p["loc"]}</loc>\n'
        f'    <lastmod>{p["lastmod"]}</lastmod>\n'
        f'    <changefreq>{p["changefreq"]}</changefreq>\n'
        f'    <priority>{p["priority"]}</priority>\n'
        f'  </url>'
        for p in pages
    )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        f'{xml_entries}\n'
        '</urlset>'
    )
    return Response(xml, mimetype='application/xml')


@app.route('/api/scan', methods=['POST'])
@limiter.limit("60 per hour")
def scan_resume():
    """
    Main API endpoint: analyze resume against job description.

    Accepts:
        - resume_file: uploaded PDF or DOCX file
        - resume_text: pasted resume text
        - job_description: the job description text (required)

    Returns:
        JSON with match score, missing keywords, suggestions, and ATS tips.
    """
    try:
        # 1. Get the job description
        job_description = request.form.get('job_description', '').strip()
        if not job_description:
            return jsonify({"error": "Please provide a job description."}), 400

        if len(job_description.split()) < 10:
            return jsonify({"error": "The job description seems too short. Please paste the full job description."}), 400

        if _too_long(job_description, MAX_JOB_DESCRIPTION_CHARS):
            return jsonify({"error": JOB_DESCRIPTION_TOO_LONG_MESSAGE}), 400

        # 2. Get the resume (file upload or pasted text)
        resume_text = request.form.get('resume_text', '').strip()
        resume_file = request.files.get('resume_file')

        if not (resume_file and resume_file.filename) and _too_long(resume_text, MAX_RESUME_CHARS):
            return jsonify({"error": RESUME_TEXT_TOO_LONG_MESSAGE}), 400

        # 3. Parse the resume
        if resume_file and resume_file.filename:
            if not allowed_file(resume_file.filename):
                return jsonify({"error": WRONG_FILE_TYPE_MESSAGE, "bad_file": True}), 400
            parse_result = _parse_upload(resume_file, _client_ip())
        elif resume_text:
            parse_result = parse_resume(pasted_text=resume_text)
        else:
            return jsonify({"error": "Please upload your CV or paste your CV text."}), 400

        if parse_result["error"]:
            # bad_file: the page shows it beside the file, as trying again won't help.
            status = parse_result.get("status", 400)
            return jsonify({"error": parse_result["error"], "bad_file": bool(resume_file) and status != 503}), status

        extracted_resume_text = parse_result["text"]

        # A file passes the 5MB and page limits but can still hold far more
        # text than a CV (for example 50 dense pages), so check what came out.
        if _too_long(extracted_resume_text, MAX_RESUME_CHARS):
            return jsonify({"error": f"That file holds more text than a CV usually does (over {MAX_RESUME_CHARS:,} characters). Please upload just your CV.", "bad_file": bool(resume_file)}), 400

        # 4. Extract keywords from both resume and job description
        resume_keywords = extract_keywords_from_text(extracted_resume_text)
        job_keywords = extract_keywords_from_text(job_description, strict=True)

        # 5. Calculate match
        match_results = calculate_match(resume_keywords, job_keywords)
        match_results['priority_recommendations'] = analyze_requirements(extracted_resume_text, job_description, match_results)

        # 6. Analyze ATS formatting
        ats_check = analyze_ats_formatting(extracted_resume_text)

        # 6b. Calculate recruiter tips score
        recruiter_tips = calculate_recruiter_tips_score(extracted_resume_text, job_description)

        # 6c. Ranked fix list and career-changer wording, both rule-based (no AI).
        # Computed per request from this scan only; nothing is stored.
        # Only terms with a source sentence in the job (the same ones the fix
        # list holds), so a "not required" term never gets a bridge.
        bridges = find_bridges(extracted_resume_text, match_results,
                               match_results['priority_recommendations'])
        fix_inputs = (match_results['priority_recommendations'], resume_keywords, job_keywords,
                      match_results, ats_check, recruiter_tips)
        ranked_fixes = rank_fixes(*fix_inputs, bridges=bridges)
        ranked_fixes_career = rank_fixes(*fix_inputs, bridges=bridges, career_change=True)

        # 7. Get AI-powered suggestions
        ai_suggestions = get_ai_suggestions(
            extracted_resume_text,
            job_description,
            match_results,
            visitor=_client_ip(),
        )

        # 8. Increment scan counter + funnel analytics
        # The example report is not someone's CV, so it stays out of the public count.
        if request.form.get('example') != '1':
            _increment_scan_count()
        funnel_metrics.record("scan_completed", request.form.get("journey_id"))

        # 9. Compile final response
        response = {
            "success": True,
            "match_score": match_results["overall_score"],
            "score_status": match_results["score_status"],
            "score_explanation": match_results["score_explanation"],
            "score_version": "4",
            "priority_recommendations": match_results["priority_recommendations"],
            "ranked_fixes": ranked_fixes,
            "ranked_fixes_career": ranked_fixes_career,
            "transferable_skills": bridges,
            "simple_match_ratio": match_results["simple_match_ratio"],
            "total_job_keywords": match_results["total_job_keywords"],
            "total_matched": match_results["total_matched"],
            "total_missing": match_results["total_missing"],
            "category_scores": match_results["category_scores"],
            "matched_keywords": match_results["matched_keywords"],
            "missing_keywords": match_results["missing_keywords"],
            "keyword_display": keyword_display_map(match_results["matched_keywords"], match_results["missing_keywords"]),
            # The visitor's own job text, marked up for the "View in job
            # description" panel. Computed per request; never stored or logged.
            "job_description_view": locate_job_terms(job_description, match_results),
            # Why each term is matched or missing: the job's wording, the CV's
            # wording and how they met ("K8s" for Kubernetes). From the
            # visitor's own text in this request; never stored or logged.
            "match_evidence": explain_match(extracted_resume_text, job_description, match_results),
            "ats_formatting": ats_check,
            "recruiter_tips": recruiter_tips,
            "ai_suggestions": ai_suggestions,
            "resume_word_count": parse_result["word_count"],
            "resume_text": extracted_resume_text,
        }
        # Lets /api/email-report and /api/download-report prove this result
        # came from us. Covers report fields only; stores nothing.
        response[report_signing.SIGNATURE_FIELD] = report_signing.sign(response)
        # What the page sends back for a report. The rest can be far larger.
        response["report_fields"] = [*report_signing.SIGNED_FIELDS, report_signing.SIGNATURE_FIELD]

        return jsonify(response)

    except RequestEntityTooLarge:
        raise  # too_large() says what the limit is
    except Exception as e:
        print(f"Scan error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong during the analysis. Please try again."}), 500


def _ai_tool_response(result, use):
    """Reply for a free AI tool. The visitor's daily go (use, from
    ai_ratelimit.check_and_increment, or None for a bundle credit) is given
    back when nothing was spent on it: Claude failed, the daily budget is
    spent, or the answer came from the 1-hour cache. An answer that was paid
    for but could not be used keeps the go."""
    from_cache = result.pop(FROM_CACHE, False)
    billed = result.pop(BILLED, False)
    if from_cache or ("error" in result and not billed):
        if use is not None:
            ai_ratelimit.release(use)
    if "error" in result:
        status = 503 if result["error"] in ai_budget.REFUSED_MESSAGES else 500
        return jsonify(result), status
    return jsonify(result)


@app.route('/api/generate/cover-letter', methods=['POST'])
@limiter.limit("10 per minute")
def generate_cover_letter_endpoint():
    """
    Generate a tailored cover letter from resume + job description.
    Burst limiter: 10/min (decorator). Daily limit: 5/day per visitor (in-handler).
    Bundle users bypass daily limit but are still subject to burst limiter.
    """
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not all(
                isinstance(data.get(name) or '', str) for name in ('resume_text', 'job_description', 'bundle_token')):
            return jsonify({"error": "We couldn't read that request. Please reload the page and try again."}), 400

        resume_text = (data.get('resume_text') or '').strip()
        job_description = (data.get('job_description') or '').strip()

        if not resume_text or len(resume_text) < 50:
            return jsonify({"error": "Please provide your resume text (at least 50 characters)."}), 400

        if not job_description or len(job_description.split()) < 10:
            return jsonify({"error": "Please provide a full job description."}), 400

        # Same limits as /api/scan. Checked before the bundle credit and the
        # daily allowance, so a refused request uses up neither.
        if _too_long(job_description, MAX_JOB_DESCRIPTION_CHARS):
            return jsonify({"error": JOB_DESCRIPTION_TOO_LONG_MESSAGE}), 400

        if _too_long(resume_text, MAX_RESUME_CHARS):
            return jsonify({"error": RESUME_TEXT_TOO_LONG_MESSAGE}), 400

        # In-handler daily rate limit with bundle override (H6, H7)
        bundle_token = (data.get('bundle_token') or '').strip()
        bundle_bypass = False
        if bundle_token:
            # Check bundle credit — if valid, bypass IP rate limit
            bundle_result = bundle_credits.use_credit(bundle_token, "cover_letter")
            if bundle_result.get("ok"):
                bundle_bypass = True
                # AUDIT: bundle credit used for cover letter
                try:
                    audit_log.log_event(
                        "bundle_credit_used",
                        token=bundle_token,
                        type="cover_letter",
                        remaining=bundle_result.get("remaining"),
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="cover-letter",
                    )
                except Exception:
                    pass
            # If bundle exhausted/expired, fall through to free tier (H6 rule 4)

        use = None
        if not bundle_bypass:
            # Per-visitor daily cap, keyed on the real visitor (_client_ip).
            use = ai_ratelimit.check_and_increment("cover_letter", _client_ip())
            if not use:
                ai_metrics.record_rate_reject(ai_metrics.TOOL_COVER_LETTER)
                return jsonify({"error": _daily_limit_message("cover_letter")}), 429

        return _ai_tool_response(generate_cover_letter(resume_text, job_description), use)

    except Exception as e:
        print(f"Cover letter endpoint error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


@app.route('/api/tools/enhance-bullet', methods=['POST'])
@limiter.limit("10 per minute")
def enhance_bullet_endpoint():
    """
    Enhance a resume bullet point with AI.
    Burst limiter: 10/min (decorator). Daily limit: 10/day per visitor (in-handler).
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        bullet_text = (data.get('bullet_text') or '').strip()
        job_context = (data.get('job_context') or '').strip() or None

        if not bullet_text or len(bullet_text) < 10:
            return jsonify({"error": "Please provide a bullet point (at least 10 characters)."}), 400

        if _too_long(bullet_text, 500):
            return jsonify({"error": "Bullet point is too long (max 500 characters)."}), 400

        # In-handler daily cap, keyed on the real visitor (_client_ip).
        use = ai_ratelimit.check_and_increment("enhance_bullet", _client_ip())
        if not use:
            ai_metrics.record_rate_reject(ai_metrics.TOOL_ENHANCE_BULLET)
            return jsonify({"error": _daily_limit_message("enhance_bullet")}), 429

        return _ai_tool_response(enhance_bullet_point(bullet_text, job_context), use)

    except Exception as e:
        print(f"Bullet enhance endpoint error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


@app.route('/api/tools/generate-summary', methods=['POST'])
@limiter.limit("10 per minute")
def generate_summary_endpoint():
    """
    Generate a professional resume summary.
    Burst limiter: 10/min (decorator). Daily limit: 5/day per visitor (in-handler).
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        resume_text = (data.get('resume_text') or '').strip()
        job_description = (data.get('job_description') or '').strip()

        if not resume_text or len(resume_text) < 50:
            return jsonify({"error": "Please provide resume text (at least 50 characters)."}), 400

        if not job_description or len(job_description.split()) < 10:
            return jsonify({"error": "Please provide a job description."}), 400

        # In-handler daily cap, keyed on the real visitor (_client_ip).
        use = ai_ratelimit.check_and_increment("generate_summary", _client_ip())
        if not use:
            ai_metrics.record_rate_reject(ai_metrics.TOOL_GENERATE_SUMMARY)
            return jsonify({"error": _daily_limit_message("generate_summary")}), 429

        return _ai_tool_response(generate_resume_summary(resume_text, job_description), use)

    except Exception as e:
        print(f"Summary generation endpoint error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


REPORT_EXPIRED_MESSAGE = "This report has expired. Please run the scan again, then download or email it."
EMAIL_UNAVAILABLE_MESSAGE = "Email is unavailable right now. Please try again later, or download your report."
EMAIL_NOT_SENT_MESSAGE = "The email wasn't sent. Please try again in a few minutes, or download your report instead."
EMAIL_NOT_CONFIRMED_MESSAGE = "We couldn't confirm the email was sent. Check your inbox and spam folder before trying again."
_REPORT_SENDS_PER_SCAN = 3
# Confirmation emails: per scan, and per address across all scans in a day,
# so nobody can use the site to fill a stranger's inbox.
_CONFIRM_SENDS_PER_SCAN = 3
_CONFIRM_SENDS_PER_ADDRESS = 5
_CONFIRM_ADDRESS_WINDOW_SECONDS = 24 * 60 * 60
# Links in our emails always point here, never at the request's Host header,
# which a caller can set to anything.
SITE_URL = "https://resumeradar.sholastechnotes.com"


# One plain address only: no lists, display names or spaces, so a single
# confirmation can never cover a second inbox.
_EMAIL_RE = re_module.compile(r"[^@\s,;:<>()\[\]\"\\]+@[^@\s,;:<>()\[\]\"\\]+\.[^@\s,;:<>()\[\]\"\\]+")


def _valid_email(email):
    return len(email) <= 254 and _EMAIL_RE.fullmatch(email) is not None


class _EmailCountersUnavailable(Exception):
    """Redis is missing or failing. Every email path refuses rather than
    sending without its caps."""


class _EmailNotConfirmed(Exception):
    """Resend may have sent the email: it was asked, but its answer was lost
    or was a fault of its own."""


def _email_error(error):
    """What to raise when Resend fails: the error itself if the email surely
    didn't go, otherwise _EmailNotConfirmed."""
    from requests import ConnectionError as NoConnection
    from resend.exceptions import ResendError
    from urllib3.exceptions import ConnectTimeoutError, NewConnectionError
    if isinstance(error, ResendError):
        refused = str(error.code).startswith('4')
    else:
        reason = getattr(error.args[0], 'reason', None) if error.args else None
        refused = isinstance(error, NoConnection) and isinstance(reason, (NewConnectionError, ConnectTimeoutError))
    if refused:
        return error
    print(f"Email not confirmed: {log_safe.describe(error)}")
    return _EmailNotConfirmed()


def _send_email(params):
    """Send through Resend, or raise what _email_error() makes of the failure."""
    import resend
    try:
        reply = resend.Emails.send(params)
    except Exception as e:
        raise _email_error(e) from None
    # The SDK also returns a failed reply here if it isn't in Resend's own format.
    if isinstance(reply, dict) and not reply.get('id'):
        print("Email not confirmed: no id in the reply")
        raise _EmailNotConfirmed()


def _report_sends_key(scan_id):
    return f"resumeradar:report_sends:{scan_id}"


def _confirm_scan_key(scan_id):
    return f"resumeradar:report_confirm_sends:{scan_id}"


def _confirm_address_key(address_id):
    return f"resumeradar:report_confirm_to:{address_id}"


def _confirmed_key(scan_id, address_id):
    return f"resumeradar:report_confirmed:{scan_id}:{address_id}"


def _take_email_slot(key, limit, ttl):
    """Count one email against key. True while within limit. Holds only a
    hash in the key, never the report or the address."""
    if not _redis_client:
        raise _EmailCountersUnavailable()
    try:
        # SET NX EX and INCR run as one MULTI/EXEC, so the key can't expire
        # between them and come back from INCR with no TTL.
        pipe = _redis_client.pipeline(transaction=True)
        pipe.set(key, 0, ex=ttl, nx=True)
        pipe.incr(key)
        sends = pipe.execute()[1]
    except Exception as e:
        print(f"Report send counter unavailable: {type(e).__name__}")
        raise _EmailCountersUnavailable() from None
    return sends <= limit


def _give_back_email_slot(key):
    """Give a slot back when an email surely didn't go, so it doesn't use one up."""
    if not _redis_client:
        return
    try:
        if _redis_client.decr(key) < 0:
            # The key expired in between, and DECR made a new one with no TTL.
            _redis_client.delete(key)
    except Exception as e:
        print(f"Report send counter unavailable: {type(e).__name__}")


def _email_slots_used(key):
    if not _redis_client:
        raise _EmailCountersUnavailable()
    try:
        return int(_redis_client.get(key) or 0)
    except Exception as e:
        print(f"Report send counter unavailable: {type(e).__name__}")
        raise _EmailCountersUnavailable() from None


def _is_confirmed(scan_id, address_id):
    if not _redis_client:
        raise _EmailCountersUnavailable()
    try:
        return bool(_redis_client.exists(_confirmed_key(scan_id, address_id)))
    except Exception as e:
        print(f"Report confirmation store unavailable: {type(e).__name__}")
        raise _EmailCountersUnavailable() from None


def _resend_key():
    key = os.getenv('RESEND_API_KEY')
    if not key or key == 'your-resend-api-key-here':
        return None
    return key


def _send_confirm_email(email, signed_scan, resend_key):
    """First email to a new address: a short note with a confirm link. The
    report itself only goes out once the owner of the address confirms."""
    scan_key = _confirm_scan_key(report_signing.signature_id(signed_scan))
    address_key = _confirm_address_key(report_signing.inbox_id(email))
    try:
        if not _take_email_slot(scan_key, _CONFIRM_SENDS_PER_SCAN, report_signing.MAX_AGE_SECONDS):
            return jsonify({"error": "This report has had several confirmation emails already. Please download it instead."}), 429
        try:
            address_ok = _take_email_slot(address_key, _CONFIRM_SENDS_PER_ADDRESS, _CONFIRM_ADDRESS_WINDOW_SECONDS)
        except _EmailCountersUnavailable:
            _give_back_email_slot(scan_key)
            raise
        if not address_ok:
            _give_back_email_slot(scan_key)
            return jsonify({"error": "This address has had several confirmation emails today. Please download your report instead."}), 429
    except _EmailCountersUnavailable:
        return jsonify({"error": EMAIL_UNAVAILABLE_MESSAGE}), 503

    import resend
    resend.api_key = resend_key

    link = f"{SITE_URL}/confirm-email?t={report_signing.confirm_token(signed_scan, email)}"
    html_body = f"""
        <div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 560px; margin: 0 auto; color: #10161D;">
            <h1 style="font-family: Georgia, serif; font-size: 24px; font-weight: 400; line-height: 1.3; margin: 0 0 16px;">Confirm to receive your ResumeRadar report</h1>
            <p style="font-size: 16px; line-height: 1.5; margin: 0 0 16px;">Someone asked for a ResumeRadar CV report to be sent to this address. If that was you, confirm below and your report will be sent from the ResumeRadar page you have open.</p>
            <p style="margin: 24px 0;"><a href="{link}" style="display: inline-block; background: #0E5C4A; color: #FFFFFF; text-decoration: none; padding: 12px 32px; border-radius: 999px; font-size: 16px; font-weight: 600;">Confirm and get my report</a></p>
            <p style="font-size: 14px; line-height: 1.5; color: #55606B; margin: 0 0 8px;">The link works for one hour. If you didn't ask for this, ignore this email and nothing else will be sent.</p>
            <p style="font-size: 14px; line-height: 1.5; color: #55606B; margin: 24px 0 0;">ResumeRadar, a free CV checker at <a href="{SITE_URL}/" style="color: #0E5C4A;">resumeradar.sholastechnotes.com</a></p>
        </div>
        """
    text_body = (
        "Confirm to receive your ResumeRadar report\n\n"
        "Someone asked for a ResumeRadar CV report to be sent to this address. "
        "If that was you, open this link and press Confirm:\n\n"
        f"{link}\n\n"
        "The link works for one hour. If you didn't ask for this, ignore this email and nothing else will be sent.\n"
    )
    try:
        _send_email({
            "from": "ResumeRadar <reports@sholastechnotes.com>",
            "to": [email],
            "subject": "Confirm to receive your ResumeRadar report",
            "html": html_body,
            "text": text_body,
        })
    except _EmailNotConfirmed:
        raise  # it may have gone, so it counts
    except Exception:
        _give_back_email_slot(scan_key)
        _give_back_email_slot(address_key)
        raise

    return jsonify({
        "status": "confirm_sent",
        "message": f"We've sent a confirmation link to {email}.",
    })


@app.route('/api/download-report', methods=['POST'])
@limiter.limit("20 per hour")
def download_report():
    """
    Generate and return a PDF report from scan data.

    Accepts:
        JSON body with the scan results data.

    Returns:
        PDF file download.
    """
    try:
        scan_data = request.get_json(silent=True)
        if not scan_data:
            return jsonify({"error": "No scan data provided."}), 400

        report_data = report_signing.verify(scan_data)
        if report_data is None:
            return jsonify({"error": REPORT_EXPIRED_MESSAGE}), 403

        pdf_bytes = bytes(generate_pdf_report(report_data))

        return Response(
            pdf_bytes,
            mimetype='application/pdf',
            headers={
                'Content-Disposition': 'attachment; filename=ResumeRadar_Report.pdf',
                'Content-Type': 'application/pdf',
                'Content-Length': str(len(pdf_bytes))
            }
        )

    except Exception as e:
        print(f"PDF generation error: {log_safe.describe(e)}")
        return jsonify({"error": "Failed to generate PDF report."}), 500


@app.route('/api/email-report', methods=['POST'])
@limiter.limit("10 per hour")
def email_report():
    """
    Send the ATS scan report via email using Resend.

    Accepts:
        JSON body with 'email' and 'scan_data'.

    Returns:
        JSON success/error response.
    """
    slot_taken = None  # the count this report is held against, given back if nothing goes
    try:
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({"error": "No data provided."}), 400

        email = str(data.get('email') or '').strip()
        scan_data = data.get('scan_data')

        if not _valid_email(email):
            return jsonify({"error": "Please provide a valid email address."}), 400

        if not scan_data:
            return jsonify({"error": "No scan data provided."}), 400

        # Only email results this server produced and signed, so the endpoint
        # cannot be used to send someone else's text from our domain.
        report_data = report_signing.verify(scan_data)
        if report_data is None:
            return jsonify({"error": REPORT_EXPIRED_MESSAGE}), 403

        # Check for Resend API key before using up one of the scan's sends
        resend_key = _resend_key()
        if not resend_key:
            return jsonify({"error": "Email service is not configured yet. Please download or copy your report instead."}), 503

        scan_id = report_signing.signature_id(scan_data)
        try:
            confirmed = _is_confirmed(scan_id, report_signing.email_id(email))
            if not confirmed:
                return _send_confirm_email(email, scan_data, resend_key)
            slot_taken = _report_sends_key(scan_id)
            if not _take_email_slot(slot_taken, _REPORT_SENDS_PER_SCAN, report_signing.MAX_AGE_SECONDS):
                return jsonify({"error": "This report has already been emailed a few times. Please download it instead."}), 429
        except _EmailCountersUnavailable:
            return jsonify({"error": EMAIL_UNAVAILABLE_MESSAGE}), 503
        scan_data = report_data

        import resend
        resend.api_key = resend_key

        # Generate the PDF attachment
        pdf_bytes = bytes(generate_pdf_report(scan_data))

        # Coerce numerics and escape text — scan_data is client-supplied JSON and is
        # interpolated into HTML sent from our domain (open-relay injection otherwise)
        from html import escape as html_escape

        def _as_int(value):
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        score = whole_percent(scan_data.get('match_score', 0))
        score_label = 'Not scored' if scan_data.get('match_score') is None else f'{score}%'
        total_matched = _as_int(scan_data.get('total_matched', 0))
        total_missing = _as_int(scan_data.get('total_missing', 0))
        total_job_keywords = _as_int(scan_data.get('total_job_keywords', 0))
        ai = scan_data.get('ai_suggestions', {}) or {}
        summary = str(ai.get('summary', 'Your ATS scan report is ready.'))

        # Sanitize summary — strip any JSON/markdown artifacts that may have leaked through
        if summary and ('```' in summary or '"summary"' in summary or summary.strip().startswith('{')):
            for artifact in ['```json', '```', '{', '}', '"summary":', '"summary" :']:
                summary = summary.replace(artifact, '')
            summary = summary.strip().strip('"').strip()
            if not summary:
                summary = 'Your ATS scan report is ready.'
        summary = html_escape(summary)
        partial_note = html_escape(str(ai.get('partial_note') or ''))
        if partial_note:
            partial_note = f'<p style="margin: 0 0 24px; color: #46505A;">{partial_note}</p>'
        # Only claim AI advice when the report really has it: on a no-AI day
        # the PDF holds rule-based text only.
        report_contents = ('keyword breakdowns, AI suggestions, and ATS formatting checks'
                           if ai.get('ai_powered') else 'keyword breakdowns and ATS formatting checks')

        # Build the HTML email body
        # Colours, sizes and spacing follow docs/DESIGN.md. A table, not flexbox:
        # several mail apps ignore flexbox and would stack the three counts.
        score_colour = '#46505A' if scan_data.get('match_score') is None else '#0E5C4A' if score >= 75 else '#B45309' if score >= 50 else '#B91C1C'
        html_body = f"""
        <div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 560px; margin: 0 auto; color: #10161D; font-size: 16px; line-height: 1.5;">
            <div style="padding: 24px 0 16px; border-bottom: 1px solid #DDE2E0;">
                <p style="margin: 0; font-size: 18px; font-weight: 600;">ResumeRadar</p>
                <p style="margin: 0; font-size: 16px; font-family: Georgia, serif; font-style: italic; color: #55606B;">{STRAPLINE}</p>
            </div>

            <h1 style="margin: 24px 0 8px; font-family: Georgia, serif; font-size: 24px; font-weight: 400; line-height: 1.3;">Your job-description match estimate</h1>
            <p style="margin: 0 0 8px; font-family: Georgia, serif; font-size: 52px; line-height: 1.1; color: {score_colour};">{score_label}</p>
            <p style="margin: 0 0 24px;">{summary}</p>
            {partial_note}

            <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin: 0 0 24px; background: #F4F6F5; border-radius: 8px;">
                <tr>
                    <td width="33%" style="padding: 16px;"><span style="font-family: Georgia, serif; font-size: 32px; line-height: 1.1;">{total_matched}</span><br><span style="font-size: 14px; color: #46505A;">Matched</span></td>
                    <td width="33%" style="padding: 16px;"><span style="font-family: Georgia, serif; font-size: 32px; line-height: 1.1;">{total_missing}</span><br><span style="font-size: 14px; color: #46505A;">Missing</span></td>
                    <td width="33%" style="padding: 16px;"><span style="font-family: Georgia, serif; font-size: 32px; line-height: 1.1;">{total_job_keywords}</span><br><span style="font-size: 14px; color: #46505A;">Total</span></td>
                </tr>
            </table>

            <p style="margin: 0 0 24px;">Your full detailed report is attached as a PDF, including {report_contents}.</p>

            <div style="padding: 16px 0 24px; border-top: 1px solid #DDE2E0; font-size: 14px; color: #55606B;">
                <p style="margin: 0 0 8px;">Built by <a href="https://www.linkedin.com/in/olushola-oladipupo/" style="color: #0E5C4A;">Olushola Oladipupo</a></p>
                <p style="margin: 0 0 8px;">Check your own CV free at <a href="https://resumeradar.sholastechnotes.com/?utm_source=report_email&amp;utm_medium=email" style="color: #0E5C4A;">resumeradar.sholastechnotes.com</a></p>
                <p style="margin: 0;">{PRIVACY_LINE}</p>
            </div>
        </div>
        """

        # Send the email with PDF attachment
        import base64
        pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')

        params = {
            "from": "ResumeRadar <reports@sholastechnotes.com>",
            "to": [email],
            "subject": f"Your ResumeRadar Report (match estimate: {score_label})",
            "html": html_body,
            "attachments": [
                {
                    "filename": "ResumeRadar_Report.pdf",
                    "content": pdf_base64,
                }
            ],
        }

        _send_email(params)

        return jsonify({
            "success": True,
            "message": f"Report sent to {email}!"
        })

    except _EmailNotConfirmed:
        # It may have gone, so it counts.
        return jsonify({"error": EMAIL_NOT_CONFIRMED_MESSAGE, "unconfirmed": True}), 500
    except Exception as e:
        # Nothing went, whether building the report or sending it failed.
        if slot_taken:
            _give_back_email_slot(slot_taken)
        print(f"Email sending error: {log_safe.describe(e)}")
        return jsonify({"error": EMAIL_NOT_SENT_MESSAGE}), 500


@app.route('/api/email-report/status', methods=['POST'])
@limiter.limit("600 per hour")
def email_report_status():
    """Has this address confirmed it wants this scan's report? The open page
    asks every few seconds while it waits, then sends the report."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"error": "No data provided."}), 400
    email = str(data.get('email') or '').strip()
    scan_data = data.get('scan_data')
    if not _valid_email(email):
        return jsonify({"error": "Please provide a valid email address."}), 400
    if report_signing.verify(scan_data) is None:
        return jsonify({"error": REPORT_EXPIRED_MESSAGE}), 403
    try:
        scan_id = report_signing.signature_id(scan_data)
        if not _is_confirmed(scan_id, report_signing.email_id(email)):
            return jsonify({"confirmed": False})
        # So a page that lost an answer can tell whether the report itself may have gone.
        return jsonify({"confirmed": True, "report_sent": _email_slots_used(_report_sends_key(scan_id)) > 0})
    except _EmailCountersUnavailable:
        return jsonify({"error": EMAIL_UNAVAILABLE_MESSAGE}), 503


@app.route('/confirm-email', methods=['GET', 'POST'])
@limiter.limit("30 per hour")
def confirm_email():
    """The link in the confirmation email. Opening it only shows a button:
    mail scanners open links on their own, so the confirmation itself needs a
    press (a POST), not just a visit."""
    token = request.form.get('t') if request.method == 'POST' else request.args.get('t')
    confirmed_for = report_signing.verify_confirm_token(token)
    if confirmed_for is None:
        return render_template('confirm_email.html', state='expired'), 410
    # Only a POST confirms. Flask also answers HEAD (and OPTIONS) here, and
    # link checkers send those, so every other method just shows the button.
    if request.method != 'POST':
        return render_template('confirm_email.html', state='ask', token=token)
    scan_id, address_id, scan_expires_at = confirmed_for
    if not _redis_client:
        return render_template('confirm_email.html', state='unavailable', token=token), 503
    try:
        # nx: pressing an old link again must not restart the 24-hour clock.
        # Keep it only as long as the scan's own signature lasts.
        ttl = max(1, scan_expires_at - int(time.time()))
        _redis_client.set(_confirmed_key(scan_id, address_id), 1, ex=ttl, nx=True)
    except Exception as e:
        print(f"Report confirmation store unavailable: {type(e).__name__}")
        return render_template('confirm_email.html', state='unavailable', token=token), 503
    return render_template('confirm_email.html', state='done')


SIGN_UP_FAILED_MESSAGE = "Your sign-up did not go through. Please try again in a few minutes."
SIGN_UP_ERRORS = {
    'refused': ("Your sign-up did not go through. Check your email address and try again.", 400),
    'failed': (SIGN_UP_FAILED_MESSAGE, 503),
    # No clear answer: Beehiiv may or may not have added the address.
    'unsure': ("We could not confirm your sign-up. Please try again in a few minutes.", 503),
}


def _beehiiv_sign_up(email, first_name, utm_source, api_key, pub_id):
    """Ask Beehiiv to add the address and say what it answered.

    'received': Beehiiv took the sign-up. Anything else is a key of
    SIGN_UP_ERRORS. An address already on the list ('active') must get the same
    answer as a new one ('validating' or 'pending'), or anyone could type an
    address and find out whether it is on the list.
    """
    import requests as http_requests
    try:
        resp = http_requests.post(
            f'https://api.beehiiv.com/v2/publications/{pub_id}/subscriptions',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json',
            },
            json={
                'email': email,
                'reactivate_existing': True,
                'send_welcome_email': True,
                'utm_source': utm_source,
                'automation_ids': ['b229d598-5e0b-45fc-a034-7b11a12f9588'],
                'custom_fields': [
                    {'name': 'source_product', 'value': 'resumeradar'},
                    {'name': 'first_name', 'value': first_name},
                ],
            },
            timeout=_BEEHIIV_TIMEOUT,
        )
        if resp.status_code not in (200, 201):
            print(f"Beehiiv API error: status {resp.status_code}")
            if resp.status_code in (400, 422):
                return 'refused'
            return 'failed' if resp.status_code < 500 else 'unsure'
        status = resp.json()['data']['status']
    except Exception as exc:
        print(f"Beehiiv error: {log_safe.describe(exc)}")
        return 'unsure'
    # A status not listed here is never called a success.
    return {
        'active': 'received',
        'validating': 'received',
        'pending': 'received',
        'invalid': 'refused',
        'inactive': 'refused',
    }.get(status, 'unsure')


@app.route('/api/subscribe', methods=['POST'])
@limiter.limit("30 per hour")
def subscribe_newsletter():
    """
    Subscribe a user to the Beehiiv newsletter.

    Accepts:
        JSON body with 'email' and 'first_name'.

    Returns:
        {"success": true} once Beehiiv has taken the sign-up, otherwise
        {"error": ...} with a 4xx or 5xx.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided."}), 400

        email = data.get('email', '').strip()
        first_name = data.get('first_name', '').strip()
        utm_source = data.get('utm_source', 'resumeradar').strip()

        if not email or '@' not in email:
            return jsonify({"error": "Please provide a valid email address."}), 400

        if not first_name:
            return jsonify({"error": "Please provide your first name."}), 400

        beehiiv_key = os.getenv('BEEHIIV_API_KEY')
        pub_id = os.getenv('BEEHIIV_PUBLICATION_ID')

        if not beehiiv_key or not pub_id:
            return jsonify({"error": SIGN_UP_FAILED_MESSAGE}), 503

        if not _beehiiv_slots.acquire(timeout=_BEEHIIV_SLOT_WAIT):
            return jsonify({"error": SIGN_UP_FAILED_MESSAGE}), 503
        try:
            outcome = _beehiiv_sign_up(email, first_name, utm_source, beehiiv_key, pub_id)
        finally:
            _beehiiv_slots.release()

        if outcome in SIGN_UP_ERRORS:
            message, status = SIGN_UP_ERRORS[outcome]
            return jsonify({"error": message}), status

        funnel_metrics.record("subscribe_completed")
        return jsonify({"success": True})

    except Exception as e:
        print(f"Newsletter subscription error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


@app.route('/api/health', methods=['GET'])
@limiter.exempt
def health_check():
    """Health check endpoint.

    "commit" is the git commit Render deployed (RENDER_GIT_COMMIT, set by
    Render itself, empty when run anywhere else). The live smoke check after
    each merge (.github/workflows/live-smoke.yml) waits for it to match the
    merged commit, so it checks the new release, not the old one.
    """
    has_api_key = bool(os.getenv('ANTHROPIC_API_KEY')) and os.getenv('ANTHROPIC_API_KEY') != 'your-anthropic-api-key-here'
    return jsonify({
        "status": "healthy",
        "ai_enabled": has_api_key,
        "commit": os.getenv('RENDER_GIT_COMMIT', ''),
    })


@app.route('/api/scan-count', methods=['GET'])
@limiter.exempt
def get_scan_count():
    """Return the total number of resumes scanned and hourly velocity."""
    count = _read_scan_count()
    velocity = _read_scan_velocity()
    return jsonify({"count": count, "velocity": velocity})


# ============================================================
# CV BUILDER ROUTES
# ============================================================

def _bind_journey(token):
    """Best-effort attribution only; never used to grant access."""
    journey = funnel_metrics.normalize_journey_id(request.headers.get('X-ResumeRadar-Journey'))
    if _redis_client and token and journey:
        try:
            _redis_client.setex(f'resumeradar:token_journey:{token}', 90 * 86400, journey)
        except Exception:
            pass
    return journey


def _token_journey(token):
    if _redis_client and token:
        try:
            value = _redis_client.get(f'resumeradar:token_journey:{token}')
            if isinstance(value, bytes):
                value = value.decode()
            return funnel_metrics.normalize_journey_id(value)
        except Exception:
            pass
    return None


def _parse_tier(value):
    """Validate a requested polish tier. Pro requires its Stripe price to be
    configured server-side — otherwise everything coerces to standard."""
    tier = (value or "standard").strip().lower()
    if tier != "pro" or not os.getenv("STRIPE_PRICE_ID_PRO"):
        return "standard"
    return "pro"


def _read_cv_tier(token):
    """Tier bound to a CV token at generation time ('standard'|'pro').
    The client never chooses the checkout price directly — only this does."""
    if not (_redis_client and token):
        return "standard"
    try:
        raw = _redis_client.get(f"resumeradar:cv_tier:{token}")
        val = raw.decode() if isinstance(raw, bytes) else raw
        return "pro" if val == "pro" else "standard"
    except Exception:
        return "standard"


@app.route('/build')
@limiter.exempt
def build_page():
    """Serve the CV Builder page."""
    # Pass Paystack config to template so JS can check server capability
    paystack_enabled = bool(os.getenv('PAYSTACK_SECRET_KEY'))
    paystack_price = format_naira_price() if paystack_enabled else ''
    return render_template(
        'build.html',
        paystack_enabled=paystack_enabled,
        paystack_price=paystack_price,
        pro_enabled=bool(os.getenv('STRIPE_PRICE_ID_PRO')),
    )


@app.route('/api/build/generate', methods=['POST'])
@limiter.limit("15 per hour")
def build_generate():
    """
    Accept CV form data, polish with AI, store in Redis, return preview + token.

    Accepts:
        JSON body with personal, summary, experience, education, skills,
        certifications, target_job_description.

    Returns:
        JSON with polished CV data and a token for later PDF download.
    """
    try:
        cv_data = request.get_json()
        if not cv_data:
            return jsonify({"error": "No CV data provided."}), 400

        if not cv_data.get("target_job_description", "").strip():
            return jsonify({"error": "Please provide a target job description."}), 400

        personal = cv_data.get("personal", {})
        if not personal.get("full_name", "").strip():
            return jsonify({"error": "Please provide your full name."}), 400

        tier = _parse_tier(cv_data.get("tier"))

        # Daily per-IP cap (AI-01). Generation is free and the AI call below is
        # the expensive one, so the burst limiter alone allowed ~360/day/IP.
        if not ai_ratelimit.check_and_increment("cv_generate", _client_ip()):
            ai_metrics.record_rate_reject(ai_metrics.TOOL_CV_POLISH)
            return jsonify({"error": f"Daily limit reached "
                                     f"({ai_ratelimit.DAILY_LIMITS['cv_generate']} CV generations per day). "
                                     f"Try again tomorrow."}), 429

        # Polish with AI
        polished = polish_cv_sections(cv_data, tier=tier)

        if polished.get("error"):
            status = 503 if polished["error"] in ai_budget.REFUSED_MESSAGES else 500
            return jsonify({"error": polished["error"]}), status

        # Generate a token and store in Redis
        token = uuid.uuid4().hex
        _bind_journey(token)
        cv_redis_key = f"resumeradar:cv:{token}"

        if _redis_client:
            try:
                import json as _json
                _redis_client.setex(cv_redis_key, 7200, _json.dumps(polished))  # 2hr TTL
                if tier == "pro":
                    _redis_client.setex(f"resumeradar:cv_tier:{token}", 259200, "pro")
            except Exception as redis_err:
                print(f"Redis store error: {log_safe.describe(redis_err)}")
                # Fallback: return data to frontend to store in sessionStorage
                return jsonify({
                    "success": True,
                    "token": token,
                    "polished": polished,
                    "storage": "client",
                })
        else:
            # No Redis: return data to frontend
            return jsonify({
                "success": True,
                "token": token,
                "polished": polished,
                "storage": "client",
            })

        return jsonify({
            "success": True,
            "token": token,
            "polished": polished,
            "storage": "server",
        })

    except Exception as e:
        print(f"CV Builder generate error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong generating your CV. Please try again."}), 500


@app.route('/api/build/generate-from-scan', methods=['POST'])
@limiter.limit("15 per hour")
def build_generate_from_scan():
    """
    One-shot scan-to-CV: extract structured data from raw resume text
    and polish for ATS — no form needed.

    Accepts:
        JSON body with resume_text, job_description, and optional scan_keywords

    Returns:
        JSON with polished CV data and a token for payment/download.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided."}), 400

        resume_text = data.get("resume_text", "").strip()
        job_description = data.get("job_description", "").strip()
        scan_keywords = data.get("scan_keywords")

        if not resume_text:
            return jsonify({"error": "Resume text is missing."}), 400
        if not job_description:
            return jsonify({"error": "Job description is missing."}), 400

        tier = _parse_tier((request.get_json(silent=True) or {}).get("tier"))

        # Daily per-IP cap (AI-01) — shared counter with the other generate routes
        if not ai_ratelimit.check_and_increment("cv_generate", _client_ip()):
            ai_metrics.record_rate_reject(ai_metrics.TOOL_CV_POLISH)
            return jsonify({"error": f"Daily limit reached "
                                     f"({ai_ratelimit.DAILY_LIMITS['cv_generate']} CV generations per day). "
                                     f"Try again tomorrow."}), 429

        # One AI call: extract structure + polish for ATS
        polished = extract_and_polish(resume_text, job_description, scan_keywords, tier=tier)

        if polished.get("error"):
            status = 503 if polished["error"] in ai_budget.REFUSED_MESSAGES else 500
            return jsonify({"error": polished["error"]}), status

        # Generate token and store
        token = uuid.uuid4().hex
        _bind_journey(token)
        cv_redis_key = f"resumeradar:cv:{token}"

        if _redis_client:
            try:
                import json as _json
                _redis_client.setex(cv_redis_key, 7200, _json.dumps(polished))
                if tier == "pro":
                    _redis_client.setex(f"resumeradar:cv_tier:{token}", 259200, "pro")
            except Exception as redis_err:
                print(f"Redis store error: {log_safe.describe(redis_err)}")
                return jsonify({
                    "success": True,
                    "token": token,
                    "polished": polished,
                    "storage": "client",
                })
        else:
            return jsonify({
                "success": True,
                "token": token,
                "polished": polished,
                "storage": "client",
            })

        return jsonify({
            "success": True,
            "token": token,
            "polished": polished,
            "storage": "server",
        })

    except Exception as e:
        print(f"CV Builder scan-generate error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


@app.route('/api/build/generate-from-upload', methods=['POST'])
@limiter.limit("15 per hour")
def build_generate_from_upload():
    """
    Accept a resume file upload + job description, parse the file,
    extract structured data, and polish for ATS.

    Accepts:
        multipart/form-data with resume_file (PDF/DOCX) and job_description (text)

    Returns:
        JSON with polished CV data and a token for payment/download.
    """
    try:
        job_description = request.form.get('job_description', '').strip()
        if not job_description:
            return jsonify({"error": "Please provide a target job description."}), 400

        if len(job_description.split()) < 10:
            return jsonify({"error": "The job description seems too short. Please paste the full job posting."}), 400

        resume_file = request.files.get('resume_file')
        if not resume_file or not resume_file.filename:
            return jsonify({"error": "Please upload a resume file (PDF or DOCX)."}), 400

        if not allowed_file(resume_file.filename):
            return jsonify({"error": WRONG_FILE_TYPE_MESSAGE}), 400

        parse_result = _parse_upload(resume_file, _client_ip())

        if parse_result.get("error"):
            return jsonify({"error": parse_result["error"]}), parse_result.get("status", 400)

        resume_text = parse_result.get("text", "")
        if not resume_text or len(resume_text.strip()) < 50:
            return jsonify({"error": "Could not extract enough text from your resume. Please try a different file or use the manual form."}), 400

        tier = _parse_tier(request.form.get("tier"))

        # Daily per-IP cap (AI-01) — shared counter with the other generate routes
        if not ai_ratelimit.check_and_increment("cv_generate", _client_ip()):
            ai_metrics.record_rate_reject(ai_metrics.TOOL_CV_POLISH)
            return jsonify({"error": f"Daily limit reached "
                                     f"({ai_ratelimit.DAILY_LIMITS['cv_generate']} CV generations per day). "
                                     f"Try again tomorrow."}), 429

        # One AI call: extract structure + polish for ATS (same as scan flow)
        polished = extract_and_polish(resume_text, job_description, tier=tier)

        if polished.get("error"):
            status = 503 if polished["error"] in ai_budget.REFUSED_MESSAGES else 500
            return jsonify({"error": polished["error"]}), status

        # Generate token and store (same pattern as generate-from-scan)
        token = uuid.uuid4().hex
        _bind_journey(token)
        cv_redis_key = f"resumeradar:cv:{token}"

        if _redis_client:
            try:
                _redis_client.setex(cv_redis_key, 7200, json.dumps(polished))
                if tier == "pro":
                    _redis_client.setex(f"resumeradar:cv_tier:{token}", 259200, "pro")
                return jsonify({
                    "success": True,
                    "token": token,
                    "polished": polished,
                    "storage": "server",
                })
            except Exception as redis_err:
                print(f"Redis store error (upload): {log_safe.describe(redis_err)}")

        # Fallback: client-side storage
        return jsonify({
            "success": True,
            "token": token,
            "polished": polished,
            "storage": "client",
        })

    except RequestEntityTooLarge:
        raise  # too_large() says what the limit is
    except Exception as e:
        print(f"CV Builder upload-generate error: {log_safe.describe(e)}")
        return jsonify({"error": "Something went wrong. Please try again."}), 500


def _cv_has_paid_access(token):
    """Check server entitlement and, for bundle purchases, its live owner."""
    if not _redis_client:
        return False
    value = _redis_client.get(f'resumeradar:cv_paid:{token}')
    if isinstance(value, bytes):
        value = value.decode()
    if value and value.startswith('bundle:'):
        return bool(_redis_client.exists('resumeradar:bundle:' + value[7:]))
    return value == '1'


@app.route('/api/build/create-checkout', methods=['POST'])
@limiter.limit("30 per hour")
def build_create_checkout():
    """
    Create a payment session (Stripe or Paystack) for CV download.

    Accepts:
        JSON with token, template, delivery_email, and provider ('stripe'|'paystack').

    Returns:
        JSON with checkout_url to redirect to.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "No data provided."}), 400

        token = data.get("token", "").strip()
        template = data.get("template", "classic").strip()
        provider = data.get("provider", "stripe").strip().lower()
        format_choice = data.get("format", "both").strip().lower()
        if format_choice not in ("pdf", "docx", "both"):
            format_choice = "both"

        if not token:
            return jsonify({"error": "Missing CV token."}), 400

        # Verify the token exists in Redis
        if _redis_client:
            try:
                cv_redis_key = f"resumeradar:cv:{token}"
                if not _redis_client.exists(cv_redis_key):
                    return jsonify({"error": "CV session expired. Please regenerate your CV."}), 400
            except Exception:
                pass  # Proceed anyway if Redis check fails

        # Validate optional delivery email
        delivery_email = data.get("delivery_email", "").strip()
        if delivery_email:
            try:
                from email_validator import validate_email, EmailNotValidError
                valid = validate_email(delivery_email, check_deliverability=False)
                delivery_email = valid.normalized
            except EmailNotValidError:
                return jsonify({"error": "Please enter a valid email address."}), 400
            except ImportError:
                # email-validator not installed — basic sanity check as fallback
                print("WARNING: email-validator not installed. Using basic email check.")
                if "@" not in delivery_email or "." not in delivery_email.split("@")[-1]:
                    return jsonify({"error": "Please enter a valid email address."}), 400

        if _cv_has_paid_access(token):
            return jsonify({"success": True, "already_paid": True})

        base_url = _get_base_url()
        funnel_metrics.record("checkout_started", _token_journey(token) or _bind_journey(token))

        # Tier was bound server-side at generation time — never client-chosen here
        tier = _read_cv_tier(token)
        if tier == "pro" and provider == "paystack":
            return jsonify({"error": "Pro Review is card-only for now — please pay by card."}), 400

        # ---- PAYSTACK PATH (Nigeria — explicit opt-in) ----
        if provider == "paystack" and os.getenv("PAYSTACK_SECRET_KEY"):
            # Paystack requires real email — no placeholder
            if not delivery_email:
                return jsonify({"error": "Email address is required for Naira payments."}), 400

            callback_url = f"{base_url}/build?payment=success&token={token}&provider=paystack"
            result = create_paystack_transaction(token, template, callback_url, delivery_email, format_choice)

            if result.get("error"):
                return jsonify({"error": result["error"]}), 500

            # Store auxiliary data in Redis — 72h TTL matching cv data
            if _redis_client:
                try:
                    _redis_client.setex(f"resumeradar:cv_template:{token}", 259200, template)
                    _redis_client.setex(f"resumeradar:cv_format:{token}", 259200, format_choice)
                    # PRIV-01: the raw delivery_email was also stored here for
                    # 72h. Nothing ever read it — the address is carried on the
                    # payment metadata instead — so it was plaintext PII at
                    # rest for no reason. Removed.
                except Exception:
                    pass

            return jsonify({
                "success": True,
                "checkout_url": result["authorization_url"],
                "reference": result["reference"],
                "provider": "paystack",
            })

        # ---- STRIPE PATH (default — existing flow) ----
        # Generate one-time cancel nonce for Nigeria free-download flow
        cancel_nonce = secrets.token_urlsafe(16)

        success_url = f"{base_url}/build?payment=success&token={token}&session_id={{CHECKOUT_SESSION_ID}}"
        cancel_url = f"{base_url}/build?payment=cancelled&cancel_nonce={cancel_nonce}"

        result = create_checkout_session(token, template, success_url, cancel_url, delivery_email, format_choice, tier=tier)

        if result.get("error"):
            return jsonify({"error": result["error"]}), 500

        # Store nonce → (token, session_id) AFTER session creation
        if _redis_client:
            try:
                nonce_key = f"resumeradar:cancel_nonce:{cancel_nonce}"
                nonce_data = json.dumps({"token": token, "session_id": result["session_id"]})
                _redis_client.setex(nonce_key, 7200, nonce_data)  # 2h TTL
            except Exception:
                pass

        return jsonify({
            "success": True,
            "checkout_url": result["checkout_url"],
            "session_id": result["session_id"],
            "provider": "stripe",
        })

    except Exception as e:
        print(f"CV Builder checkout error: {str(e)}")
        return jsonify({"error": "Could not create payment session."}), 500


# ============================================================
# BUNDLE ENDPOINTS (Phase 2)
# ============================================================

@app.route('/api/build/create-bundle-checkout', methods=['POST'])
@limiter.limit("10 per hour")
def create_bundle_checkout():
    """
    Create a payment session for a bundle purchase (Stripe-first, Paystack flagged).

    Body: { plan, email, provider ("stripe"|"paystack"), idempotency_key }
    Bundle token generated server-side, stored in metadata, NOT returned to client.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        plan = (data.get('plan') or '').strip().lower()
        email = (data.get('email') or '').strip()
        provider = (data.get('provider') or 'stripe').strip().lower()
        idempotency_key = (data.get('idempotency_key') or '').strip()

        # Validate plan
        if plan not in bundle_credits.PLANS:
            return jsonify({"error": "Invalid bundle plan."}), 400

        # Validate email (required for bundles)
        if not email or '@' not in email:
            return jsonify({"error": "Email is required for bundle purchases."}), 400

        # Cap body size
        if len(email) > 320:
            return jsonify({"error": "Invalid email."}), 400

        # Validate idempotency_key as UUIDv4 if provided
        if idempotency_key and not bundle_credits.is_valid_uuid4(idempotency_key):
            return jsonify({"error": "Invalid idempotency key format."}), 400

        # Idempotency check (H3)
        if idempotency_key and _redis_client:
            fingerprint = bundle_credits.compute_fingerprint(
                "create-bundle-checkout",
                plan=plan,
                email=email,
                provider=provider,
            )
            idem_key = f"resumeradar:bundle_checkout:{idempotency_key}"
            existing_raw = _redis_client.get(idem_key)
            if existing_raw:
                try:
                    stored = json.loads(existing_raw)
                    if stored.get("fingerprint") == fingerprint:
                        # Return stored response (safe retry)
                        resp = jsonify(stored.get("response", {}))
                        resp.headers['Cache-Control'] = 'no-store'
                        return resp
                    else:
                        # Same key, different fingerprint (H3 → 409)
                        return jsonify({"error": "Idempotency key reused with different request."}), 409
                except (json.JSONDecodeError, TypeError):
                    pass

        funnel_metrics.record("bundle_checkout_started", request.headers.get("X-ResumeRadar-Journey"))

        # Generate bundle token server-side
        bundle_token = secrets.token_urlsafe(32)
        _bind_journey(bundle_token)
        base_url = _get_base_url()
        success_url = f"{base_url}/build?bundle_payment=success&session_id={{CHECKOUT_SESSION_ID}}"
        cancel_url = f"{base_url}/build?payment=cancelled"

        if provider == "paystack":
            # Paystack bundle path (H4: behind feature flag)
            callback_url = f"{base_url}/build?bundle_payment=success&provider=paystack"
            result = create_paystack_bundle_transaction(plan, bundle_token, callback_url, email)
            if result.get("error"):
                return jsonify({"error": result["error"]}), 500
            response_data = {
                "success": True,
                "checkout_url": result["authorization_url"],
                "reference": result.get("reference", ""),
                "provider": "paystack",
            }
        else:
            # Stripe (default)
            result = create_bundle_checkout_session(plan, bundle_token, email, success_url, cancel_url)
            if result.get("error"):
                return jsonify({"error": result["error"]}), 500
            response_data = {
                "success": True,
                "checkout_url": result["checkout_url"],
                "session_id": result["session_id"],
                "provider": "stripe",
            }

        # Store idempotency response (H3)
        if idempotency_key and _redis_client:
            try:
                idem_data = json.dumps({
                    "fingerprint": fingerprint,
                    "response": response_data,
                    "ts": datetime.now(timezone.utc).isoformat(),
                })
                _redis_client.setex(idem_key, 3600, idem_data)
            except Exception:
                pass

        resp = jsonify(response_data)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    except Exception as e:
        print(f"Bundle checkout error: {str(e)}")
        return jsonify({"error": "Could not create payment session."}), 500


@app.route('/api/build/bundle-activate-from-payment', methods=['POST'])
@limiter.limit("30 per hour")
def bundle_activate_from_payment():
    """
    Post-payment browser auto-activation. Verifies payment via provider API,
    looks up bundle_token from session metadata, creates bundle in Redis,
    returns bundle data to client for localStorage storage.

    Idempotent within 24hr window (safe for flaky redirects/retries).

    Body: { session_id } (Stripe) or { reference } (Paystack)
    Returns: { bundle_token, plan, cv_remaining, cl_remaining, expires_in_hours }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        session_id = (data.get('session_id') or '').strip()
        reference = (data.get('reference') or '').strip()

        if not session_id and not reference:
            return jsonify({"error": "Missing session_id or reference."}), 400

        # Determine activation key for idempotency
        activation_key_suffix = session_id or reference
        activation_key = f"resumeradar:bundle_activated:{activation_key_suffix}"

        # Check for existing activation (idempotent 24hr window)
        if _redis_client:
            existing_raw = _redis_client.get(activation_key)
            if existing_raw:
                try:
                    stored = json.loads(existing_raw)
                    resp = jsonify(stored)
                    resp.headers['Cache-Control'] = 'no-store'
                    return resp
                except (json.JSONDecodeError, TypeError):
                    pass

        if session_id:
            # Stripe verification
            verify_result = verify_bundle_payment(session_id)
            if not verify_result.get("verified"):
                reason = verify_result.get("reason", "Verification failed.")
                return jsonify({"error": reason}), 400

            bundle_token = verify_result["bundle_token"]
            plan = verify_result["plan"]
            email = verify_result.get("delivery_email", "")
        elif reference:
            # Paystack: not supported in this endpoint yet (flagged)
            return jsonify({"error": "Paystack activation not yet supported."}), 400
        else:
            return jsonify({"error": "Missing payment reference."}), 400

        if not bundle_token or not plan:
            return jsonify({"error": "Invalid payment metadata."}), 400

        # Create bundle in Redis
        bundle_result = bundle_credits.create_bundle(plan, "stripe" if session_id else "paystack", email, bundle_token)
        if bundle_result.get("error"):
            return jsonify({"error": bundle_result["error"]}), 500

        # AUDIT: bundle created
        try:
            audit_log.log_event(
                "bundle_created",
                token=bundle_token,
                email=email,
                plan=plan,
                provider="stripe" if session_id else "paystack",
                bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                source="activate-from-payment",
            )
        except Exception:
            pass

        response_data = {
            "bundle_token": bundle_result["bundle_token"],
            "plan": bundle_result["plan"],
            "cv_remaining": bundle_result["cv_remaining"],
            "cl_remaining": bundle_result["cl_remaining"],
            "expires_in_hours": bundle_result["expires_in_hours"],
        }

        # Store activation for idempotency (24hr window)
        if _redis_client:
            try:
                _redis_client.setex(activation_key, 86400, json.dumps(response_data))
            except Exception:
                pass

        resp = jsonify(response_data)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    except Exception as e:
        print(f"Bundle activate error: {str(e)}")
        return jsonify({"error": "Something went wrong."}), 500


@app.route('/api/build/bundle-use', methods=['POST'])
@limiter.limit("30 per hour")
def bundle_use():
    """
    Consume a bundle credit atomically. Sets cv_paid flag on success.

    Body: { bundle_token, cv_token, type ("cv"|"cover_letter"), operation_id }
    operation_id is client-generated UUID for idempotency (H3).
    Bundle token in body, NOT URL path (avoids log/referrer leakage).

    Returns: { success, remaining } or { error } with appropriate status.
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        bundle_token = (data.get('bundle_token') or '').strip()
        cv_token = (data.get('cv_token') or '').strip()
        credit_type = (data.get('type') or '').strip()
        operation_id = (data.get('operation_id') or '').strip()

        # Validate required fields
        if not bundle_token:
            return jsonify({"error": "Missing bundle token."}), 400
        if credit_type not in ("cv", "cover_letter"):
            return jsonify({"error": "Invalid credit type."}), 400
        if credit_type == "cv" and not cv_token:
            return jsonify({"error": "Missing CV token."}), 400

        # Bundle credits cover Standard Polish only (E4 decision, 27 Aug 2026)
        if credit_type == "cv" and _read_cv_tier(cv_token) == "pro":
            return jsonify({"error": "Bundle credits cover Standard Polish. Pro Review is a separate card purchase."}), 400

        # operation_id is REQUIRED to prevent double-spend race (P0-3).
        # Two concurrent requests without an idempotency key both pass the
        # decrement check and both stamp cv_paid — billing for two credits
        # but delivering one CV.
        if not operation_id:
            return jsonify({"error": "Missing operation ID."}), 400
        if not bundle_credits.is_valid_uuid4(operation_id):
            return jsonify({"error": "Invalid operation ID format."}), 400

        # Idempotency check (H3) — atomic SETNX claim inside.
        fingerprint = bundle_credits.compute_fingerprint(
            "bundle-use",
            bundle_token=bundle_token,
            cv_token=cv_token,
            type=credit_type,
        )
        existing = bundle_credits.check_operation_idempotency(operation_id, fingerprint)
        if existing is not None:
            if existing.get("error") == "conflict":
                return jsonify({"error": "Idempotency key reused with different request."}), 409
            # Return stored response (safe retry / concurrent same-id request)
            resp = jsonify(existing)
            resp.headers['Cache-Control'] = 'no-store'
            return resp

        # Atomic credit consumption
        result = bundle_credits.use_credit(bundle_token, credit_type, cv_token=cv_token)

        if result.get("error"):
            error = result["error"]
            if error == "expired":
                status = 410  # Gone
            elif error == "exhausted":
                status = 402  # Payment Required
            elif error == "invalid_cv_token":
                status = 400
            else:
                status = 500
            # Release the pending claim so a corrected retry can succeed.
            bundle_credits.release_operation_claim(operation_id, fingerprint)
            return jsonify({"error": error}), status

        response_data = {"success": True, "remaining": result.get("remaining"),
                         "already_paid": result.get("already_paid", False)}

        # Store for idempotency (H3) — replaces the pending claim
        bundle_credits.store_operation_result(operation_id, fingerprint, response_data)

        if result.get('already_paid'):
            resp = jsonify(response_data)
            resp.headers['Cache-Control'] = 'no-store'
            return resp

        # AUDIT: bundle credit used
        try:
            audit_log.log_event(
                "bundle_credit_used",
                token=cv_token or bundle_token,
                type=credit_type,
                remaining=result.get("remaining"),
                bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                source="bundle-use",
            )
        except Exception:
            pass

        # Check if bundle is now exhausted (both CV and CL at 0)
        try:
            status_data = bundle_credits.get_status(bundle_token)
            if status_data.get("active"):
                cv_rem = status_data.get("cv_remaining", -1)
                cl_rem = status_data.get("cl_remaining", -1)
                if cv_rem == 0 and cl_rem == 0:
                    audit_log.log_event(
                        "bundle_exhausted",
                        token=bundle_token,
                        plan=status_data.get("plan", ""),
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="bundle-use",
                    )
        except Exception:
            pass

        resp = jsonify(response_data)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    except Exception as e:
        print(f"Bundle use error: {str(e)}")
        return jsonify({"error": "Something went wrong."}), 500


@app.route('/api/build/bundle-status', methods=['POST'])
@limiter.limit("60 per hour")
def bundle_status():
    """
    Check bundle status. Bundle token in body (not URL path).

    Body: { bundle_token }
    Returns: { active, plan, cv_remaining, cl_remaining, expires_in_hours }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        bundle_token = (data.get('bundle_token') or '').strip()
        if not bundle_token:
            return jsonify({"error": "Missing bundle token."}), 400

        status_data = bundle_credits.get_status(bundle_token)

        resp = jsonify(status_data)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    except Exception as e:
        print(f"Bundle status error: {str(e)}")
        return jsonify({"error": "Something went wrong."}), 500


@app.route('/api/build/bundle-exchange', methods=['POST'])
@limiter.limit("30 per hour")
def bundle_exchange():
    """
    Redeem a single-use exchange token for a bundle_token (H8).
    Exchange tokens are created during recovery email flow.

    Body: { exchange_token }
    Returns: { bundle_token, plan, cv_remaining, cl_remaining, expires_in_hours }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        exchange_token = (data.get('exchange_token') or '').strip()
        if not exchange_token:
            return jsonify({"error": "Missing exchange token."}), 400

        # Validate as UUID (exchange tokens are UUIDs)
        if not bundle_credits.is_valid_uuid4(exchange_token):
            return jsonify({"error": "Invalid exchange token format."}), 400

        # Atomic single-use redemption (GETDEL)
        bundle_token = bundle_credits.redeem_exchange_token(exchange_token)
        if not bundle_token:
            return jsonify({"error": "Exchange token expired or already used."}), 410

        # Get bundle status to return full data
        status_data = bundle_credits.get_status(bundle_token)
        if not status_data.get("active"):
            return jsonify({"error": "Bundle expired."}), 410

        response_data = {
            "bundle_token": bundle_token,
            "plan": status_data.get("plan", ""),
            "cv_remaining": status_data.get("cv_remaining", 0),
            "cl_remaining": status_data.get("cl_remaining", 0),
            "expires_in_hours": status_data.get("expires_in_hours", 0),
        }

        resp = jsonify(response_data)
        resp.headers['Cache-Control'] = 'no-store'
        return resp

    except Exception as e:
        print(f"Bundle exchange error: {str(e)}")
        return jsonify({"error": "Something went wrong."}), 500


@app.route('/api/build/bundle-recover', methods=['POST'])
@limiter.limit("5 per hour")
def bundle_recover():
    """
    Recovery path for lost bundle tokens. Non-enumerable by contract (H5).
    Always returns { sent: true } whether email exists or not (no timing oracle).

    Body: { email }
    """
    try:
        data = request.get_json()
        if not data:
            return jsonify({"error": "Invalid request."}), 400

        email = (data.get('email') or '').strip()
        if not email or '@' not in email:
            return jsonify({"error": "Please provide a valid email."}), 400

        # Always return same response shape (non-enumerable)
        # Do the lookup + email send, but response is always { sent: true }
        try:
            bundle_token = bundle_credits.get_bundle_token_by_email(email)
            if bundle_token:
                # Verify the bundle is still active
                status_data = bundle_credits.get_status(bundle_token)
                if status_data.get("active"):
                    _send_bundle_email(email, bundle_token, status_data.get("plan", ""))
        except Exception:
            pass  # Non-enumerable: errors don't change response

        return jsonify({"sent": True})

    except Exception as e:
        print(f"Bundle recover error: {str(e)}")
        return jsonify({"sent": True})  # Always same response


@app.route('/api/build/download/<token>', methods=['GET', 'POST'])
@limiter.limit("30 per hour")
def build_download(token):
    """
    Verify payment, generate CV in chosen format, return download.

    GET (server storage / Redis):
        Query params: session_id, template, format
    POST (client storage fallback):
        JSON body: { session_id, template, cv_data, format }

    Format resolution: request param > payment metadata > "pdf" (backward compatible)
    """
    import zipfile
    import io

    VALID_FORMATS = ("pdf", "docx", "both")

    try:
        # Parse params from GET query string or POST body
        if request.method == 'POST':
            body = request.get_json() or {}
            session_id = body.get("session_id", "").strip()
            template = body.get("template", "classic").strip()
            client_cv_data = body.get("cv_data")
            provider = body.get("provider", "").strip()
            paystack_ref = body.get("reference", "").strip()
            dl_format = body.get("format", "").strip().lower()
        else:
            session_id = request.args.get("session_id", "").strip()
            template = request.args.get("template", "classic").strip()
            client_cv_data = None
            provider = request.args.get("provider", "").strip()
            paystack_ref = request.args.get("reference", "").strip()
            dl_format = request.args.get("format", "").strip().lower()

        # Verify payment based on provider, or check bundle cv_paid flag
        if provider == "paystack" and paystack_ref:
            payment = verify_paystack_payment(paystack_ref, token)
        elif session_id:
            payment = verify_checkout_payment(session_id, token)
        else:
            # No session_id or reference — check cv_paid flag (set by bundle-use)
            bundle_paid = False
            if _redis_client:
                try:
                    bundle_paid = _cv_has_paid_access(token)
                except Exception:
                    pass
            if bundle_paid:
                payment = {"verified": True, "template": template, "delivery_email": "", "format": dl_format}
            else:
                return jsonify({"error": "Payment access missing or expired."}), 400

        if not payment.get("verified"):
            return jsonify({"error": payment.get("reason", "Payment verification failed.")}), 403

        # Use template from payment metadata if available
        template = payment.get("template", template)

        # Format resolution: request param > payment metadata > "pdf"
        if dl_format not in VALID_FORMATS:
            dl_format = payment.get("format", "").strip().lower()
        if dl_format not in VALID_FORMATS:
            dl_format = "pdf"

        # Get CV data. Trust model:
        #   - When Redis is up, the canonical CV is server-side. NEVER honour
        #     client_cv_data — otherwise a paid token holder could swap in
        #     arbitrary CV content and re-render unlimited variants, breaking
        #     the "1 token = 1 CV" contract.
        #   - When Redis is unavailable (storage:client mode), fall back to
        #     client-supplied cv_data — no server copy exists to compare to.
        cv_data = None
        if _redis_client:
            try:
                cv_redis_key = f"resumeradar:cv:{token}"
                stored = _redis_client.get(cv_redis_key)
                if stored:
                    cv_data = json.loads(stored)

                    # The existing expiry bounds access; repeats cost nothing.
            except Exception as redis_err:
                print(f"Redis retrieve error: {log_safe.describe(redis_err)}")
        else:
            # storage:client mode only: server has no Redis, so the client's
            # sessionStorage copy is the only available source.
            if client_cv_data:
                cv_data = client_cv_data

        if not cv_data:
            return jsonify({"error": "CV data not found. It may have expired. Please regenerate."}), 404

        raw_name = cv_data.get("personal", {}).get("full_name", "Resume")
        safe_name = re_module.sub(r'[^\w.-]', '_', raw_name)

        # Check if email delivery was requested (from payment metadata)
        delivery_email = payment.get("delivery_email", "")

        # AUDIT: payment verified via download endpoint
        try:
            audit_log.log_event(
                "payment_verified",
                token=token,
                email=delivery_email if delivery_email else None,
                provider="paystack" if (provider == "paystack" and paystack_ref) else "stripe",
                session_id=session_id if session_id else None,
                reference=paystack_ref if paystack_ref else None,
                format=dl_format,
                source="download_verify",
            )
        except Exception:
            pass

        # Generate files based on format
        if dl_format == "docx":
            docx_bytes = bytes(generate_cv_docx(cv_data, template))
            filename = f"{safe_name}_CV.docx"
            response = Response(
                docx_bytes,
                mimetype='application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                headers={
                    'Content-Disposition': f'attachment; filename={filename}',
                    'Content-Length': str(len(docx_bytes))
                }
            )
        elif dl_format == "both":
            pdf_bytes = bytes(generate_cv_pdf(cv_data, template))
            docx_bytes = bytes(generate_cv_docx(cv_data, template))
            # Create in-memory zip with both files
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
                zf.writestr(f"{safe_name}_CV.pdf", pdf_bytes)
                zf.writestr(f"{safe_name}_CV.docx", docx_bytes)
            zip_bytes = zip_buffer.getvalue()
            filename = f"{safe_name}_CV.zip"
            response = Response(
                zip_bytes,
                mimetype='application/zip',
                headers={
                    'Content-Disposition': f'attachment; filename={filename}',
                    'Content-Length': str(len(zip_bytes))
                }
            )
        else:
            # Default: PDF only
            pdf_bytes = bytes(generate_cv_pdf(cv_data, template))
            filename = f"{safe_name}_CV.pdf"
            response = Response(
                pdf_bytes,
                mimetype='application/pdf',
                headers={
                    'Content-Disposition': f'attachment; filename={filename}',
                    'Content-Type': 'application/pdf',
                    'Content-Length': str(len(pdf_bytes))
                }
            )

        # AUDIT: successful download
        try:
            audit_log.log_event(
                "download_200",
                token=token,
                format=dl_format,
                content_length=response.headers.get('Content-Length', '0'),
                status_code=200,
                filename=filename,
            )
        except Exception:
            pass
        funnel_metrics.record("download_completed", _token_journey(token))

        response.headers['X-Email-Requested'] = 'true' if delivery_email else 'false'
        if _redis_client:
            try:
                ttl = _redis_client.ttl(f'resumeradar:cv:{token}')
                paid_key = f'resumeradar:cv_paid:{token}'
                paid_ttl = _redis_client.ttl(paid_key)
                if paid_ttl >= 0:
                    ttl = min(ttl, paid_ttl)
                owner = _redis_client.get(paid_key)
                if isinstance(owner, bytes):
                    owner = owner.decode()
                if owner and owner.startswith('bundle:'):
                    ttl = min(ttl, _redis_client.ttl('resumeradar:bundle:' + owner[7:]))
                if ttl >= 0:
                    response.headers['X-CV-Access-Seconds'] = str(ttl)
            except Exception:
                pass  # A missing deadline must not block an already verified download.
        return response

    except Exception as e:
        print(f"CV Builder download error: {log_safe.describe(e)}")
        # AUDIT: download error (error class name only — no raw exception text)
        try:
            audit_log.log_event(
                "download_error",
                token=token,
                error=type(e).__name__,
                status_code=500,
            )
        except Exception:
            pass
        return jsonify({"error": "Failed to generate CV."}), 500


# ============================================================
# NIGERIA FREE DOWNLOAD (cancel-redirect flow)
# ============================================================

@app.route('/api/build/free-download-nigeria', methods=['POST'])
@limiter.limit("5 per hour")
def free_download_nigeria():
    """
    Grant free CV download for users who cancelled Stripe checkout.
    3-layer verification: cancel_nonce + nonce binding + Stripe API.
    """
    VALID_TEMPLATES = {"classic", "modern", "minimal"}
    VALID_FORMATS = {"pdf", "docx", "both"}

    try:
        body = request.get_json() or {}
        token = body.get("token", "").strip()
        session_id = body.get("session_id", "").strip()
        cancel_nonce = body.get("cancel_nonce", "").strip()
        template = body.get("template", "classic").strip()
        fmt = body.get("format", "both").strip().lower()

        # Input validation
        if not token or not session_id or not cancel_nonce:
            return jsonify({"error": "Missing required fields."}), 400

        # Server-side geo check — the client-side timezone gate is trivially
        # bypassed (endpoint name ships in public JS). Cloudflare sets
        # CF-IPCountry when IP Geolocation is enabled; when the header is
        # absent we allow (no worse than before) but log so it's visible.
        cf_country = request.headers.get('CF-IPCountry', '').upper()
        if cf_country and cf_country != 'NG':
            return jsonify({"error": "This offer is only available in Nigeria."}), 403
        if not cf_country:
            print("free-download-nigeria: CF-IPCountry absent — geo not enforced (enable IP Geolocation in Cloudflare)")

        # Free download covers the Standard tier only — a cancelled £5 Pro
        # checkout must not hand out the Opus-polished CV for free.
        if _read_cv_tier(token) == "pro":
            return jsonify({"error": "The free download covers Standard Polish only."}), 403
        if template not in VALID_TEMPLATES:
            template = "classic"
        if fmt not in VALID_FORMATS:
            fmt = "both"

        if not _redis_client:
            return jsonify({"error": "Service unavailable."}), 503

        # Layer 1: Read nonce (non-destructive — preserves retry on transient Stripe failure)
        nonce_key = f"resumeradar:cancel_nonce:{cancel_nonce}"
        nonce_raw = _redis_client.get(nonce_key)
        if not nonce_raw:
            return jsonify({"error": "Invalid or expired cancel session."}), 400

        try:
            nonce_data = json.loads(nonce_raw)
        except (json.JSONDecodeError, TypeError):
            return jsonify({"error": "Invalid cancel session."}), 400

        if nonce_data.get("token") != token or nonce_data.get("session_id") != session_id:
            return jsonify({"error": "Session mismatch."}), 400

        # Check CV exists
        cv_key = f"resumeradar:cv:{token}"
        if not _redis_client.exists(cv_key):
            return jsonify({"error": "CV not found or expired."}), 404

        # Check not already granted (idempotent) — consume nonce via CAS even on early return
        paid_key = f"resumeradar:cv_paid:{token}"
        if _redis_client.get(paid_key):
            cas_result = _redis_client.eval(
                "if redis.call('GET',KEYS[1])==ARGV[1] then redis.call('DEL',KEYS[1]) return 1 end return 0",
                1, nonce_key, nonce_raw
            )
            if not cas_result:
                return jsonify({"error": "Cancel session already used."}), 400
            return jsonify({"already_granted": True}), 200

        # Layer 3: Verify Stripe session — unpaid + token matches metadata
        # Done BEFORE consuming nonce so transient Stripe failures allow retry
        try:
            session = load_stripe().checkout.Session.retrieve(session_id)
        except Exception:
            return jsonify({"error": "Could not verify checkout session."}), 400

        if session.payment_status == "paid":
            return jsonify({"error": "Session already paid. Use normal download."}), 400

        if session.metadata.get("cv_token") != token:
            return jsonify({"error": "Token mismatch."}), 400

        # Consume nonce atomically AFTER all checks pass (Lua CAS — race-safe)
        consumed = _redis_client.eval(
            "if redis.call('GET',KEYS[1])==ARGV[1] then redis.call('DEL',KEYS[1]) return 1 end return 0",
            1, nonce_key, nonce_raw
        )
        if not consumed:
            return jsonify({"error": "Cancel session already used."}), 400

        # All checks passed — grant free access
        _redis_client.setex(paid_key, 86400, "1")       # 24h TTL
        _redis_client.expire(cv_key, 259200)             # Extend CV data to 72h
        _redis_client.setex(f"resumeradar:cv_template:{token}", 259200, template)
        _redis_client.setex(f"resumeradar:cv_format:{token}", 259200, fmt)

        # Audit (best-effort, uses only ALLOWED_KWARGS)
        try:
            audit_log.log_event("free_download_nigeria", token=token, format=fmt, source="cancel_redirect")
        except Exception:
            pass

        funnel_metrics.record("free_download_nigeria")

        return jsonify({"granted": True}), 200

    except Exception as e:
        print(f"Free download Nigeria error: {str(e)}")
        return jsonify({"error": "Could not process request."}), 500


def _send_cv_email(email, token, template, event_id):
    """
    Send CV PDF via email. Uses SETNX on Stripe event.id for strict idempotency.
    Best-effort: if this fails, Stripe retries the webhook and we try again.
    Synchronous: ~3-4s total (SETNX + Redis GET + fpdf2 + Resend API).
    """
    try:
        if not _redis_client:
            print(f"ERROR: CV email skipped — Redis unavailable (event {event_id})")
            return

        # Strict idempotency: SETNX on event.id, 72h TTL matches Stripe retry window
        dedup_key = f"resumeradar:cv_emailed:{event_id}"
        was_set = _redis_client.set(dedup_key, "1", nx=True, ex=259200)
        if not was_set:
            return  # Already sent or being sent by this event

        # Read CV data (TTL extended to 72h by webhook caller)
        cv_data_raw = _redis_client.get(f"resumeradar:cv:{token}")
        if not cv_data_raw:
            print(f"ERROR: CV email skipped — cv data missing/expired for token (event {event_id})")
            _redis_client.delete(dedup_key)  # Release so retry can try again
            return

        cv_data = json.loads(cv_data_raw)
        resend_key = os.getenv('RESEND_API_KEY')
        if not resend_key or resend_key == 'your-resend-api-key-here':
            _redis_client.delete(dedup_key)
            return

        import resend
        import base64
        resend.api_key = resend_key

        pdf_bytes = bytes(generate_cv_pdf(cv_data, template))
        pdf_base64 = base64.b64encode(pdf_bytes).decode('utf-8')

        # Generate DOCX and decide whether to include it (10MB size guard)
        docx_bytes = generate_cv_docx(cv_data, template)
        total_size = len(pdf_bytes) + len(docx_bytes)
        include_docx = total_size <= 10_000_000

        # Sanitize user-derived values
        raw_name = cv_data.get('personal', {}).get('full_name', 'there')
        first_name = html_module.escape(
            raw_name.split()[0] if raw_name and raw_name != 'there' else 'there'
        )
        safe_name = re_module.sub(r'[^\w.-]', '_', raw_name) if raw_name != 'there' else 'ResumeRadar'

        # Build attachments list — always PDF, DOCX if under 10MB combined
        attachments = [{"filename": f"{safe_name}_CV.pdf", "content": pdf_base64}]
        if include_docx:
            docx_base64 = base64.b64encode(docx_bytes).decode('utf-8')
            attachments.append({"filename": f"{safe_name}_CV.docx", "content": docx_base64})

        format_note = "PDF and Word format" if include_docx else "PDF format"
        edit_tip = '<li>Open the Word version to make quick edits</li>' if include_docx else ''

        html_body = f"""<div style="font-family: 'Helvetica Neue', Arial, sans-serif; max-width: 600px; margin: 0 auto; color: #1f2937;">
            <div style="background: linear-gradient(135deg, #1e3a5f 0%, #2563eb 100%); padding: 32px 24px; border-radius: 12px 12px 0 0;">
                <h1 style="color: white; margin: 0; font-size: 24px;">ResumeRadar</h1>
                <p style="color: rgba(255,255,255,0.8); margin: 4px 0 0; font-size: 14px;">Your ATS-optimized CV is ready.</p>
            </div>
            <div style="background: white; padding: 32px 24px; border: 1px solid #e5e7eb; border-top: none;">
                <h2 style="margin: 0 0 12px; font-size: 20px;">Hi {first_name},</h2>
                <p style="font-size: 15px; line-height: 1.6; color: #4b5563;">Your polished CV is attached in {format_note}. It has been tailored for ATS systems.</p>
                <div style="background: #f0fdf4; border: 1px solid #bbf7d0; border-radius: 8px; padding: 16px; margin: 20px 0;">
                    <p style="margin: 0; font-size: 14px; color: #166534; font-weight: 600;">Next steps:</p>
                    <ul style="margin: 8px 0 0; padding-left: 20px; color: #374151; font-size: 14px; line-height: 1.8;">
                        {edit_tip}
                        <li>Submit your CV to the target job posting</li>
                        <li>Scan another resume at resumeradar.sholastechnotes.com</li>
                        <li>Tailor a new CV for each different role</li>
                    </ul>
                </div>
            </div>
            <div style="background: #1f2937; padding: 24px; border-radius: 0 0 12px 12px; text-align: center;">
                <p style="color: #9ca3af; margin: 0; font-size: 11px;">Your resume was processed in real time and is never sold or shared.</p>
            </div>
        </div>"""

        send_result = resend.Emails.send({
            "from": "ResumeRadar <reports@sholastechnotes.com>",
            "to": [email],
            "subject": f"Your ResumeRadar CV is ready, {first_name}",
            "html": html_body,
            "attachments": attachments,
        })

        # AUDIT: email accepted by Resend (capture message ID for webhook correlation)
        resend_message_id = getattr(send_result, 'id', None) or (
            send_result.get('id') if isinstance(send_result, dict) else None)
        try:
            audit_log.log_event(
                "email_accepted",
                token=token,
                email=email,
                resend_message_id=resend_message_id,
            )
        except Exception:
            pass

    except Exception as e:
        print(f"CV email error (best-effort): {log_safe.describe(e)}")
        # AUDIT: email send failure (error class name only)
        try:
            audit_log.log_event(
                "email_send_error",
                token=token,
                email=email,
                error=type(e).__name__,
            )
        except Exception:
            pass
        # Release dedup flag on failure so Stripe retries can succeed
        try:
            if _redis_client:
                _redis_client.delete(f"resumeradar:cv_emailed:{event_id}")
        except Exception:
            pass


def _send_bundle_email(email, bundle_token, plan):
    """
    Send bundle access email with single-use exchange token (H8).
    Exchange token link lets user activate bundle in browser without
    raw bundle_token ever appearing in email URLs.
    Best-effort: failures are logged but don't break the webhook.
    """
    try:
        if not email or not bundle_token:
            return

        resend_key = os.getenv("RESEND_API_KEY")
        if not resend_key:
            return

        # Create single-use exchange token (H8)
        exchange_id = bundle_credits.create_exchange_token(bundle_token)
        if not exchange_id:
            print("Bundle email: failed to create exchange token")
            return

        base_url = _get_base_url()
        activate_link = f"{base_url}/build?activate={exchange_id}"

        plan_names = {
            "jobhunt": "Job Hunt Pack",
            "sprint": "Unlimited Sprint",
        }
        plan_display = plan_names.get(plan, plan.title())

        plan_details = {
            "jobhunt": "5 CV downloads + 5 cover letters (valid for 30 days)",
            "sprint": "Unlimited CV downloads + cover letters (valid for 7 days)",
        }
        details = plan_details.get(plan, "")

        import resend
        resend.api_key = resend_key

        result = resend.Emails.send({
            "from": "ResumeRadar <noreply@resumeradar.sholastechnotes.com>",
            "to": [email],
            "subject": f"Your ResumeRadar {plan_display} is ready!",
            "html": f"""
            <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px;">
                <h2 style="color: #1a1a2e;">Your {plan_display} is Active!</h2>
                <p>Thank you for your purchase. Your bundle includes:</p>
                <p style="background: #f0f4ff; padding: 12px 16px; border-radius: 8px; font-weight: 500;">{details}</p>
                <p>Click the button below to activate your bundle:</p>
                <p style="text-align: center; margin: 24px 0;">
                    <a href="{activate_link}" style="display: inline-block; background: #4361ee; color: white; padding: 12px 32px; border-radius: 8px; text-decoration: none; font-weight: 600;">Activate Bundle</a>
                </p>
                <p style="color: #666; font-size: 14px;">This activation link expires in 15 minutes. If it expires, use the "Lost your bundle?" recovery form on the builder page with this email address.</p>
                <p style="color: #666; font-size: 14px;">Your new bundle is now active. If you had a previous bundle, it remains valid but recovery emails will link to your latest purchase.</p>
                <hr style="border: none; border-top: 1px solid #eee; margin: 24px 0;">
                <p style="color: #999; font-size: 12px;">ResumeRadar — Privacy-first resume optimization</p>
            </div>
            """,
        })

        # AUDIT: email accepted
        try:
            audit_log.log_event(
                "email_accepted",
                token=bundle_token,
                email=email,
                resend_message_id=str(result.get("id", "")) if isinstance(result, dict) else "",
                source="bundle-email",
            )
        except Exception:
            pass

    except Exception as e:
        print(f"Bundle email error: {type(e).__name__}: {str(e)}")
        try:
            audit_log.log_event(
                "email_send_error",
                token=bundle_token,
                email=email,
                error=type(e).__name__,
                source="bundle-email",
            )
        except Exception:
            pass


@app.route('/api/build/webhook', methods=['POST'])
@limiter.exempt
def build_webhook():
    """
    Stripe webhook handler. Handles both single CV payments and bundle payments.
    Order: (1) verify signature → (2) dedup on event.id (H3) → (3) side effects.
    """
    try:
        payload = request.get_data()
        sig_header = request.headers.get('Stripe-Signature', '')

        # (1) Verify signature FIRST — never dedup before sig check
        event = verify_webhook_signature(payload, sig_header)
        if not event:
            return jsonify({"error": "Invalid signature."}), 400

        if event['type'] == 'checkout.session.completed':
            event_id = event['id']
            session = event['data']['object']
            metadata = session.get('metadata', {})
            dedup_key = None

            # (2) Dedup on event.id (H3) — after signature verification
            if event_id and _redis_client:
                dedup_key = f"resumeradar:stripe_processed:{event_id}"
                was_set = _redis_client.set(dedup_key, "1", nx=True, ex=259200)  # 72h
                if not was_set:
                    return jsonify({"received": True}), 200  # Already processed

            product_type = metadata.get('product_type', '')
            payment_intent = session.get('payment_intent', '') or ''

            if product_type == 'bundle':
                # (3) Bundle payment side effects
                bundle_token = metadata.get('bundle_token', '')
                plan = metadata.get('plan', '')
                delivery_email = metadata.get('delivery_email', '')

                if bundle_token and plan:
                    if not _redis_client:
                        # Customer paid but bundle can't be created — fail loudly
                        # so Stripe retries (same pattern as the single-CV path).
                        print(f"ERROR: Redis unavailable — bundle not created for session {session.get('id', '')}")
                        return jsonify({"error": "Payment recorded but activation failed; retry."}), 500
                    try:
                        # Create bundle in Redis (H9: email_hash, not plaintext).
                        # already_existed=True means the activate-from-payment
                        # path won the race — that's success (and that path
                        # never sends the access email, so we still do below).
                        bundle_result = bundle_credits.create_bundle(plan, "stripe", delivery_email, bundle_token)

                        if bundle_result.get("error"):
                            print(f"Webhook bundle creation failed: {bundle_result['error']}")
                            # Release dedup and 500 so Stripe's retry can succeed
                            if dedup_key:
                                try:
                                    _redis_client.delete(dedup_key)
                                except Exception:
                                    pass
                            return jsonify({"error": "Payment recorded but activation failed; retry."}), 500
                    except Exception as e:
                        print(f"Webhook bundle error: {e}")
                        if dedup_key:
                            try:
                                _redis_client.delete(dedup_key)
                            except Exception:
                                pass
                        return jsonify({"error": "Payment recorded but activation failed; retry."}), 500

                    # Map payment_intent → bundle token so charge.refunded /
                    # charge.dispute.created can revoke the entitlement.
                    if payment_intent:
                        try:
                            _redis_client.set(
                                f"resumeradar:pi_token:{payment_intent}",
                                f"bundle:{bundle_token}",
                                ex=10_368_000,  # 120d — matches audit retention / dispute window
                            )
                        except Exception:
                            pass

                # AUDIT: bundle payment verified
                try:
                    audit_log.log_event(
                        "payment_verified",
                        token=bundle_token,
                        email=delivery_email,
                        provider="stripe",
                        plan=plan,
                        session_id=session.get('id', ''),
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                except Exception:
                    pass
                funnel_metrics.record("purchase_completed", _token_journey(bundle_token))

                # AUDIT: bundle created
                try:
                    audit_log.log_event(
                        "bundle_created",
                        token=bundle_token,
                        email=delivery_email,
                        plan=plan,
                        provider="stripe",
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                except Exception:
                    pass

                # Send bundle access email with exchange token (H8)
                if delivery_email and bundle_token:
                    _send_bundle_email(delivery_email, bundle_token, plan)

            else:
                # (3) Single CV payment side effects (existing flow)
                cv_token = metadata.get('cv_token', '')
                template = metadata.get('template', 'classic')
                delivery_email = metadata.get('delivery_email', '')

                if cv_token:
                    stamp_error = None
                    if _redis_client:
                        try:
                            paid_key = f"resumeradar:cv_paid:{cv_token}"
                            _redis_client.setex(paid_key, 259200, "1")
                            _redis_client.expire(f"resumeradar:cv:{cv_token}", 259200)
                            # Map payment_intent → cv token so charge.refunded /
                            # charge.dispute.created can revoke the entitlement.
                            if payment_intent:
                                _redis_client.set(
                                    f"resumeradar:pi_token:{payment_intent}",
                                    f"cv:{cv_token}",
                                    ex=10_368_000,  # 120d
                                )
                        except Exception as e:
                            stamp_error = str(e)
                    else:
                        stamp_error = "Redis unavailable"
                    if stamp_error:
                        # Customer paid but can't download — fail loudly and
                        # release the event dedup so Stripe's retry can succeed
                        # (same pattern as the bundle path above).
                        print(f"ERROR: cv_paid stamp failed ({stamp_error}) for session {session.get('id', '')}")
                        if dedup_key and _redis_client:
                            try:
                                _redis_client.delete(dedup_key)
                            except Exception:
                                pass
                        return jsonify({"error": "Payment recorded but activation failed; retry."}), 500

                # AUDIT: payment confirmed
                try:
                    audit_log.log_event(
                        "payment_verified",
                        token=cv_token,
                        email=delivery_email,
                        provider="stripe",
                        session_id=session.get('id', ''),
                        payment_intent_id=session.get('payment_intent', ''),
                        source="webhook",
                    )
                except Exception:
                    pass
                funnel_metrics.record("purchase_completed", _token_journey(cv_token))

                # Send email if requested
                if delivery_email and cv_token:
                    _send_cv_email(delivery_email, cv_token, template, event_id)

        elif event['type'] in ('charge.refunded', 'charge.dispute.created'):
            # Refund / chargeback → revoke the entitlement the payment bought.
            # data.object is a Charge for charge.refunded, a Dispute for
            # charge.dispute.created; both carry payment_intent.
            obj = event['data']['object']
            is_dispute = event['type'] == 'charge.dispute.created'
            payment_intent = obj.get('payment_intent', '') or ''
            charge_id = obj.get('charge', '') if is_dispute else obj.get('id', '')
            dispute_id = obj.get('id', '') if is_dispute else ''

            # Partial refunds keep the entitlement — only a fully-refunded
            # charge revokes. Disputes always revoke.
            if not is_dispute and not obj.get('refunded', False):
                return jsonify({"received": True}), 200

            if not _redis_client:
                # Can't revoke without Redis — 500 so Stripe retries later.
                print(f"ERROR: Redis unavailable — cannot process {event['type']} for pi {payment_intent}")
                return jsonify({"error": "Revocation failed; retry."}), 500

            # Resolve which entitlement this payment bought: pi_token map first,
            # then charge metadata (populated via payment_intent_data at
            # checkout — disputes carry no charge metadata without an API call).
            entry = None
            if payment_intent:
                try:
                    entry = _redis_client.get(f"resumeradar:pi_token:{payment_intent}")
                except Exception:
                    entry = None
            if not entry:
                md = obj.get('metadata', {}) or {}
                if md.get('bundle_token'):
                    entry = f"bundle:{md['bundle_token']}"
                elif md.get('cv_token'):
                    entry = f"cv:{md['cv_token']}"

            audit_event = "payment_disputed" if is_dispute else "payment_refunded"

            if entry and entry.startswith('bundle:'):
                bundle_token = entry[len('bundle:'):]
                revoke_result = bundle_credits.revoke_bundle(bundle_token)
                print(f"Stripe {event['type']}: bundle revoked ({revoke_result}) for pi {payment_intent}")
                try:
                    audit_log.log_event(
                        audit_event,
                        token=bundle_token,
                        provider="stripe",
                        payment_intent_id=payment_intent,
                        charge_id=charge_id,
                        dispute_id=dispute_id,
                        webhook_event=event['type'],
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                    if revoke_result.get("revoked"):
                        audit_log.log_event(
                            "bundle_revoked",
                            token=bundle_token,
                            provider="stripe",
                            payment_intent_id=payment_intent,
                            bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                            source="webhook",
                        )
                except Exception:
                    pass
            elif entry and entry.startswith('cv:'):
                cv_token = entry[len('cv:'):]
                try:
                    _redis_client.delete(f"resumeradar:cv_paid:{cv_token}")
                    _redis_client.delete(f"resumeradar:cv_tier:{cv_token}")
                except Exception as e:
                    print(f"ERROR: entitlement revocation failed ({e}) for pi {payment_intent}")
                    return jsonify({"error": "Revocation failed; retry."}), 500
                print(f"Stripe {event['type']}: cv entitlement revoked for pi {payment_intent}")
                try:
                    audit_log.log_event(
                        audit_event,
                        token=cv_token,
                        provider="stripe",
                        payment_intent_id=payment_intent,
                        charge_id=charge_id,
                        dispute_id=dispute_id,
                        webhook_event=event['type'],
                        source="webhook",
                    )
                    audit_log.log_event(
                        "entitlement_revoked",
                        token=cv_token,
                        provider="stripe",
                        payment_intent_id=payment_intent,
                        source="webhook",
                    )
                except Exception:
                    pass
            else:
                # Payment predates the pi_token map (or metadata missing) —
                # nothing to auto-revoke. Log for manual follow-up.
                print(f"WARNING: {event['type']} unresolvable to a token — pi {payment_intent}, charge {charge_id}")
                try:
                    audit_log.log_event(
                        "revocation_unresolved",
                        token=payment_intent or charge_id,
                        provider="stripe",
                        payment_intent_id=payment_intent,
                        charge_id=charge_id,
                        dispute_id=dispute_id,
                        webhook_event=event['type'],
                        source="webhook",
                    )
                except Exception:
                    pass

        return jsonify({"received": True}), 200

    except Exception as e:
        print(f"Webhook error: {str(e)}")
        return jsonify({"error": "Webhook processing failed."}), 500


@app.route('/api/build/webhook/paystack', methods=['POST'])
@limiter.exempt
def build_webhook_paystack():
    """
    Paystack webhook handler. Handles both single CV payments and bundle payments.
    Order: (1) verify signature → (2) dedup on reference (H3) → (3) side effects.
    Bundle flow gated behind PAYSTACK_BUNDLES_ENABLED (H4).
    """
    try:
        payload = request.get_data()
        signature = request.headers.get('X-Paystack-Signature', '')

        # (1) Verify signature FIRST
        if not verify_paystack_webhook(payload, signature):
            return jsonify({"error": "Invalid signature."}), 400

        event = request.get_json()

        if event.get('event') == 'charge.success':
            data = event.get('data', {})
            reference = data.get('reference', '')
            metadata = data.get('metadata', {})
            product_type = metadata.get('product_type', '')
            delivery_email = metadata.get('delivery_email', '')
            dedup_key = None

            # (2) Dedup on reference — after signature verification
            if reference and _redis_client:
                dedup_key = f"resumeradar:paystack_processed:{reference}"
                was_set = _redis_client.set(dedup_key, "1", nx=True, ex=259200)  # 72h
                if not was_set:
                    return jsonify({"received": True}), 200  # Already processed this reference

            if product_type == 'bundle' and os.getenv("PAYSTACK_BUNDLES_ENABLED", "false").lower() == "true":
                # (3) Bundle payment side effects (H4: behind feature flag)
                bundle_token = metadata.get('bundle_token', '')
                plan = metadata.get('plan', '')

                if bundle_token and plan:
                    if not _redis_client:
                        # Customer paid but bundle can't be created — fail loudly
                        # so Paystack retries (same pattern as the single-CV path).
                        print(f"ERROR: Redis unavailable — Paystack bundle not created for ref {reference}")
                        return jsonify({"error": "Activation failed; retry."}), 500
                    try:
                        # already_existed=True is success (webhook replay or a
                        # racing activation) — proceed normally.
                        bundle_result = bundle_credits.create_bundle(plan, "paystack", delivery_email, bundle_token)
                        if bundle_result.get("error"):
                            print(f"Paystack webhook bundle creation failed: {bundle_result['error']}")
                            if dedup_key:
                                try:
                                    _redis_client.delete(dedup_key)
                                except Exception:
                                    pass
                            return jsonify({"error": "Activation failed; retry."}), 500
                    except Exception as e:
                        print(f"Paystack webhook bundle error: {e}")
                        if dedup_key:
                            try:
                                _redis_client.delete(dedup_key)
                            except Exception:
                                pass
                        return jsonify({"error": "Activation failed; retry."}), 500

                    # Map reference → bundle token so refund.processed /
                    # charge.dispute.create can revoke the entitlement.
                    if reference:
                        try:
                            _redis_client.set(
                                f"resumeradar:paystack_ref_token:{reference}",
                                f"bundle:{bundle_token}",
                                ex=10_368_000,  # 120d — matches audit retention / dispute window
                            )
                        except Exception:
                            pass

                # AUDIT
                try:
                    audit_log.log_event(
                        "payment_verified",
                        token=bundle_token,
                        email=delivery_email,
                        provider="paystack",
                        plan=plan,
                        reference=reference,
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                except Exception:
                    pass
                funnel_metrics.record("purchase_completed", _token_journey(bundle_token))

                try:
                    audit_log.log_event(
                        "bundle_created",
                        token=bundle_token,
                        email=delivery_email,
                        plan=plan,
                        provider="paystack",
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                except Exception:
                    pass

                if delivery_email and bundle_token:
                    _send_bundle_email(delivery_email, bundle_token, plan)
            else:
                # (3) Single CV payment side effects (existing flow)
                cv_token = metadata.get('cv_token', '')
                template = metadata.get('template', 'classic')

                if cv_token and _redis_client:
                    try:
                        paid_key = f"resumeradar:cv_paid:{cv_token}"
                        _redis_client.setex(paid_key, 259200, "1")
                        _redis_client.expire(f"resumeradar:cv:{cv_token}", 259200)
                        _redis_client.setex(f"resumeradar:cv_paystack_ref:{cv_token}", 259200, reference)
                        # Reverse map: reference → cv token so refund.processed /
                        # charge.dispute.create can revoke the entitlement.
                        if reference:
                            _redis_client.set(
                                f"resumeradar:paystack_ref_token:{reference}",
                                f"cv:{cv_token}",
                                ex=10_368_000,  # 120d
                            )
                    except Exception as redis_err:
                        # Customer paid but can't download — fail loudly, release
                        # dedup, and 500 so Paystack retries the webhook.
                        print(f"ERROR: Paystack cv_paid stamp failed ({redis_err}) for ref {reference}")
                        if dedup_key:
                            try:
                                _redis_client.delete(dedup_key)
                            except Exception:
                                pass
                        return jsonify({"error": "Activation failed; retry."}), 500
                elif cv_token:
                    print(f"ERROR: Redis unavailable — Paystack cv_paid not stamped for ref {reference}")
                    return jsonify({"error": "Activation failed; retry."}), 500

                try:
                    audit_log.log_event(
                        "payment_verified",
                        token=cv_token,
                        email=delivery_email,
                        provider="paystack",
                        reference=reference,
                        source="webhook",
                    )
                except Exception:
                    pass
                funnel_metrics.record("purchase_completed", _token_journey(cv_token))

                if delivery_email and cv_token:
                    _send_cv_email(delivery_email, cv_token, template, f"paystack_{reference}")

        elif event.get('event') in ('refund.processed', 'charge.dispute.create'):
            # Refund / chargeback → revoke the entitlement the payment bought.
            data = event.get('data', {})
            is_dispute = event.get('event') == 'charge.dispute.create'
            if is_dispute:
                reference = (data.get('transaction') or {}).get('reference', '')
                dispute_id = str(data.get('id', '') or '')
            else:
                reference = data.get('transaction_reference', '')
                dispute_id = ''

            if not _redis_client:
                # Can't revoke without Redis — 500 so Paystack retries later.
                print(f"ERROR: Redis unavailable — cannot process {event.get('event')} for ref {reference}")
                return jsonify({"error": "Revocation failed; retry."}), 500

            entry = None
            if reference:
                try:
                    entry = _redis_client.get(f"resumeradar:paystack_ref_token:{reference}")
                except Exception:
                    entry = None

            audit_event = "payment_disputed" if is_dispute else "payment_refunded"

            if entry and entry.startswith('bundle:'):
                bundle_token = entry[len('bundle:'):]
                revoke_result = bundle_credits.revoke_bundle(bundle_token)
                print(f"Paystack {event.get('event')}: bundle revoked ({revoke_result}) for ref {reference}")
                try:
                    audit_log.log_event(
                        audit_event,
                        token=bundle_token,
                        provider="paystack",
                        reference=reference,
                        dispute_id=dispute_id,
                        webhook_event=event.get('event'),
                        bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                        source="webhook",
                    )
                    if revoke_result.get("revoked"):
                        audit_log.log_event(
                            "bundle_revoked",
                            token=bundle_token,
                            provider="paystack",
                            reference=reference,
                            bundle_token_hash=bundle_credits.hmac_token(bundle_token),
                            source="webhook",
                        )
                except Exception:
                    pass
            elif entry and entry.startswith('cv:'):
                cv_token = entry[len('cv:'):]
                try:
                    _redis_client.delete(f"resumeradar:cv_paid:{cv_token}")
                    _redis_client.delete(f"resumeradar:cv_tier:{cv_token}")
                except Exception as e:
                    print(f"ERROR: Paystack entitlement revocation failed ({e}) for ref {reference}")
                    return jsonify({"error": "Revocation failed; retry."}), 500
                print(f"Paystack {event.get('event')}: cv entitlement revoked for ref {reference}")
                try:
                    audit_log.log_event(
                        audit_event,
                        token=cv_token,
                        provider="paystack",
                        reference=reference,
                        dispute_id=dispute_id,
                        webhook_event=event.get('event'),
                        source="webhook",
                    )
                    audit_log.log_event(
                        "entitlement_revoked",
                        token=cv_token,
                        provider="paystack",
                        reference=reference,
                        source="webhook",
                    )
                except Exception:
                    pass
            else:
                # Payment predates the ref_token map — nothing to auto-revoke.
                print(f"WARNING: {event.get('event')} unresolvable to a token — ref {reference}")
                try:
                    audit_log.log_event(
                        "revocation_unresolved",
                        token=reference or dispute_id,
                        provider="paystack",
                        reference=reference,
                        dispute_id=dispute_id,
                        webhook_event=event.get('event'),
                        source="webhook",
                    )
                except Exception:
                    pass

        return jsonify({"received": True}), 200

    except Exception as e:
        print(f"Paystack webhook error: {str(e)}")
        return jsonify({"error": "Webhook processing failed."}), 500


@app.route('/api/build/webhook/resend', methods=['POST'])
@limiter.exempt
def build_webhook_resend():
    """
    Resend webhook handler. Records email delivery events in the audit trail.
    Uses Svix signature verification (Resend's webhook infrastructure).
    """
    # Check secret BEFORE importing svix (fail-closed even if svix not installed)
    resend_secret = os.getenv('RESEND_WEBHOOK_SECRET', '')
    if not resend_secret:
        return jsonify({"error": "Webhook not configured."}), 503

    try:
        from svix.webhooks import Webhook, WebhookVerificationError

        # Use raw bytes exactly as received for signature verification
        payload_bytes = request.get_data()
        headers = {
            "svix-id": request.headers.get("svix-id", ""),
            "svix-timestamp": request.headers.get("svix-timestamp", ""),
            "svix-signature": request.headers.get("svix-signature", ""),
        }

        try:
            wh = Webhook(resend_secret)
            event_data = wh.verify(payload_bytes, headers)
        except WebhookVerificationError:
            return jsonify({"error": "Invalid signature."}), 400

        # Map Resend event types to audit event names
        event_map = {
            "email.delivered": "email_delivered",
            "email.bounced": "email_bounced",
            "email.delivery_delayed": "email_delivery_delayed",
            "email.complained": "email_complained",
        }

        resend_event_type = event_data.get("type", "")
        audit_event = event_map.get(resend_event_type)
        if not audit_event:
            # Unhandled event type — acknowledge to stop retries
            return jsonify({"received": True}), 200

        # Extract email_id from payload data for reverse index lookup
        email_data = event_data.get("data", {})
        email_id = email_data.get("email_id", "")

        if not email_id or not _redis_client:
            print(f"Resend webhook: no email_id or Redis unavailable for {resend_event_type}")
            return jsonify({"received": True}), 200

        # Look up token_hash via reverse index
        idx_key = f"resumeradar:audit_idx:resend:{email_id}"
        token_hash = _redis_client.get(idx_key)

        if not token_hash:
            # Index miss — email_id was not tracked (e.g., sent before audit was enabled)
            print(f"Resend webhook: no audit index for email_id={email_id} event={resend_event_type}")
            return jsonify({"received": True}), 200

        # Write event directly to sorted set (we only have token_hash, not raw token)
        now = datetime.now(timezone.utc)
        ts_ms = now.timestamp()
        event_record = {
            "id": str(uuid.uuid4()),
            "event": audit_event,
            "ts": now.isoformat(),
            "ts_ms": ts_ms,
            "resend_message_id": email_id,
        }

        audit_key = f"resumeradar:audit:{token_hash}"
        _redis_client.zadd(audit_key, {json.dumps(event_record, separators=(',', ':')): ts_ms})
        _redis_client.expire(audit_key, 10_368_000)  # 120 days

        return jsonify({"received": True}), 200

    except Exception as e:
        print(f"Resend webhook error: {type(e).__name__}")
        return jsonify({"received": True}), 200  # Always 200 to prevent infinite retries


def _origin_allowed(origin_or_referer):
    """Return True if the supplied Origin/Referer header matches an allowed
    production origin. Permissive: empty/missing returns False (caller logs)."""
    if not origin_or_referer:
        return False
    try:
        from urllib.parse import urlparse
        parsed = urlparse(origin_or_referer)
        if not parsed.scheme or not parsed.netloc:
            return False
        candidate = f"{parsed.scheme}://{parsed.netloc}"
    except Exception:
        return False
    allowed_origins = set(_ALLOWED_ORIGINS)
    if _public_base_url:
        try:
            configured = urlparse(_public_base_url)
            if configured.scheme and configured.netloc:
                allowed_origins.add(f"{configured.scheme}://{configured.netloc}")
        except Exception:
            pass
    return candidate in allowed_origins


# ============================================================
# CLINIC MODE (backend/clinic.py)
# ============================================================
# A private page for a live workshop: opened with an access code, only
# between CLINIC_OPENS and CLINIC_CLOSES, and the normal 404 at any other
# time. Not linked, not in the sitemap or robots.txt, noindex. Keeps less than
# the public site: no AI cache, no email, no history; limits are per device.

CLINIC_NOT_SENT_MESSAGE = ("Part of this page didn't load, so nothing you typed was sent. "
                           "Check that JavaScript is on, then try again.")
CLINIC_REENTER_MESSAGE = ("Please enter the clinic code again. "
                          "If this keeps happening, allow cookies for this site.")
CLINIC_BUSY_MESSAGE = "The clinic is busy. You're in the queue; trying again in a moment."


def _clinic_device():
    return clinic.device_from_token(request.cookies.get(clinic.COOKIE_NAME))


def _clinic_counts_towards_ip_limit(response):
    # A room shares one IP. Signed-out (401), per-device limit (429) and
    # 503 answers (busy, or the budget refused before sending) made no AI
    # call, so they don't use up the room's limit. A paid call that failed
    # answers 500 and counts.
    return response.status_code not in (401, 429, 503)


def _clinic_private(response):
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    response.headers['Cache-Control'] = 'no-store, max-age=0'
    return response


def _clinic_json(payload, status=200):
    return _clinic_private(make_response(jsonify(payload), status))


@app.route('/clinic', methods=['GET', 'POST'])
@limiter.exempt
def clinic_page():
    if not clinic.is_open():
        abort(404)
    page = render_template(
        'clinic.html',
        entered=_clinic_device() is not None,
        roles=clinic.ROLES,
        tips=clinic.tips(),
        daily_scans=clinic.DAILY_LIMITS["scan"],
        daily_rewrites=clinic.DAILY_LIMITS["rewrite"],
        max_jd=MAX_JOB_DESCRIPTION_CHARS,
        max_cv=MAX_RESUME_CHARS,
        # A POST only comes from a form whose script did not run (see index()).
        not_sent=CLINIC_NOT_SENT_MESSAGE if request.method == 'POST' else None,
    )
    return _clinic_private(make_response(page))


@app.route('/api/clinic/enter', methods=['POST'])
# Counts only wrong codes, so a room entering the right code on one Wi-Fi
# address is never blocked.
@limiter.limit("300 per 10 minutes", deduct_when=lambda response: response.status_code == 403)
def clinic_enter():
    if not clinic.is_open():
        abort(404)
    data = request.get_json(silent=True) or {}
    if not clinic.code_matches(data.get('code')):
        return _clinic_json({"error": "That code isn't right. Check the screen and try again."}, 403)
    if _clinic_device():
        # Already signed in for this code: keep the same device and its
        # daily counts rather than starting a fresh one.
        return _clinic_json({"success": True})
    token, expires = clinic.new_device_token()
    if not token:
        abort(404)
    response = _clinic_json({"success": True})
    response.set_cookie(clinic.COOKIE_NAME, token, expires=expires, path='/',
                        secure=not app.debug, httponly=True, samesite='Lax')
    return response


def _clinic_limit_message(kind):
    if kind == "scan":
        return (f"You've used today's {clinic.DAILY_LIMITS['scan']} checks on this device. "
                "Use the prompt below in any free AI chat tool, or come back tomorrow.")
    return (f"You've used today's {clinic.DAILY_LIMITS['rewrite']} Canva-ready versions on this device. "
            "Come back tomorrow, or use the prompt below.")


@app.route('/api/clinic/scan', methods=['POST'])
@limiter.limit("600 per hour", deduct_when=_clinic_counts_towards_ip_limit)
def clinic_scan():
    if not clinic.is_open():
        abort(404)
    device = _clinic_device()
    if not device:
        return _clinic_json({"error": CLINIC_REENTER_MESSAGE, "reenter": True}, 401)
    try:
        job_description = request.form.get('job_description', '').strip()
        if not job_description or len(job_description.split()) < 10:
            return _clinic_json({"error": "Please paste the full job advert."}, 400)
        if _too_long(job_description, MAX_JOB_DESCRIPTION_CHARS):
            return _clinic_json({"error": f"The job advert is too long (up to {MAX_JOB_DESCRIPTION_CHARS:,} characters)."}, 400)
        role = clinic.ROLES.get(request.form.get('role', ''))

        resume_text = request.form.get('resume_text', '').strip()
        resume_file = request.files.get('resume_file')
        if resume_file and resume_file.filename:
            if not allowed_file(resume_file.filename):
                return _clinic_json({"error": WRONG_FILE_TYPE_MESSAGE, "bad_file": True}, 400)
            if clinic.ai_slots_full():   # don't read a file only to turn it away
                return _clinic_json({"error": CLINIC_BUSY_MESSAGE, "busy": True}, 503)
            # A whole room uploads at once, and the page queues by itself, so
            # don't hold the public site's threads while waiting.
            parse_result = _parse_upload(resume_file, clinic.reading_visitor(device), wait=1)
        elif resume_text:
            if _too_long(resume_text, MAX_RESUME_CHARS):
                return _clinic_json({"error": f"Your CV text is too long (up to {MAX_RESUME_CHARS:,} characters)."}, 400)
            parse_result = parse_resume(pasted_text=resume_text)
        else:
            return _clinic_json({"error": "Please paste your CV or choose a file."}, 400)
        if parse_result.get("status") == 503:   # the page waits and tries again by itself
            return _clinic_json({"error": CLINIC_BUSY_MESSAGE, "busy": True}, 503)
        if parse_result["error"]:
            return _clinic_json({"error": parse_result["error"], "bad_file": bool(resume_file)}, parse_result.get("status", 400))
        # Contact details are removed before anything else sees the text, but
        # the formatting check (local, rule-based) reads the original, so it
        # doesn't tell people to add details they had.
        cv_text = parse_result["text"]   # its length is checked first, because the clean-up reads all of it
        if _too_long(cv_text, MAX_RESUME_CHARS) or _too_long(cv_text := clinic.remove_identifiers(cv_text), MAX_RESUME_CHARS):
            return _clinic_json({"error": "That file holds more text than a CV usually does. Please paste just your CV.",
                                 "bad_file": bool(resume_file)}, 400)

        use = clinic.take("scan", device)
        if not use:
            return _clinic_json({"error": _clinic_limit_message("scan"), "limit": True}, 429)

        resume_keywords = extract_keywords_from_text(cv_text)
        job_keywords = extract_keywords_from_text(job_description, strict=True)
        match_results = calculate_match(resume_keywords, job_keywords)
        match_results['priority_recommendations'] = analyze_requirements(cv_text, job_description, match_results)
        ats_check = analyze_ats_formatting(parse_result["text"])
        recruiter_tips = calculate_recruiter_tips_score(cv_text, job_description)
        bridges = find_bridges(cv_text, match_results, match_results['priority_recommendations'])
        ranked_fixes = rank_fixes(match_results['priority_recommendations'], resume_keywords, job_keywords,
                                  match_results, ats_check, recruiter_tips, bridges=bridges)

        with clinic.ai_slot() as slot:
            if not slot.ok:
                clinic.give_back(use)
                # The page sends the same file again, so it only counts once.
                _count_reading_time(clinic.reading_visitor(device), parse_result.get("seconds", 0), give_back=True)
                return _clinic_json({"error": CLINIC_BUSY_MESSAGE, "busy": True}, 503)
            ai = get_ai_suggestions(cv_text, job_description, match_results, clinic=True, role=role)
        if ai.pop("unbilled", False):
            # Only a call that was never sent gives the go back. A paid call
            # that failed keeps it, or failures could be repeated for free.
            clinic.give_back(use)

        # Workshop scans stay out of the public "CVs scanned" count (Shola).
        return _clinic_json({
            "success": True,
            "match_score": match_results["overall_score"],
            "score_status": match_results["score_status"],
            "score_explanation": match_results["score_explanation"],
            "matched_keywords": match_results["matched_keywords"],
            "missing_keywords": match_results["missing_keywords"],
            "keyword_display": keyword_display_map(match_results["matched_keywords"], match_results["missing_keywords"]),
            "ranked_fixes": ranked_fixes[:6],
            "ai_suggestions": {k: ai.get(k) for k in (
                "summary", "strengths", "critical_improvements", "keyword_suggestions",
                "quick_wins", "ai_powered", "api_error", "partial_note")},
            # The CV text with identifiers removed, for the Canva-ready step.
            "resume_text": cv_text,
        })
    except RequestEntityTooLarge:
        raise  # too_large() says what the limit is
    except Exception as e:
        print(f"Clinic scan error: {log_safe.describe(e)}")
        return _clinic_json({"error": "Something went wrong. Please try again."}, 500)


@app.route('/api/clinic/rewrite', methods=['POST'])
@limiter.limit("300 per hour", deduct_when=_clinic_counts_towards_ip_limit)
def clinic_rewrite():
    if not clinic.is_open():
        abort(404)
    device = _clinic_device()
    if not device:
        return _clinic_json({"error": CLINIC_REENTER_MESSAGE, "reenter": True}, 401)
    try:
        data = request.get_json(silent=True) or {}
        resume_text = str(data.get('resume_text') or '').strip()
        if _too_long(resume_text, MAX_RESUME_CHARS):   # before the clean-up, which reads all of it
            return _clinic_json({"error": "Please check your CV first."}, 400)
        resume_text = clinic.remove_identifiers(resume_text)
        job_description = str(data.get('job_description') or '').strip()
        if len(resume_text) < 50 or _too_long(resume_text, MAX_RESUME_CHARS):
            return _clinic_json({"error": "Please check your CV first."}, 400)
        if len(job_description.split()) < 10 or _too_long(job_description, MAX_JOB_DESCRIPTION_CHARS):
            return _clinic_json({"error": "Please paste the full job advert."}, 400)
        role = clinic.ROLES.get(str(data.get('role') or ''))

        use = clinic.take("rewrite", device)
        if not use:
            return _clinic_json({"error": _clinic_limit_message("rewrite"), "limit": True}, 429)
        with clinic.ai_slot() as slot:
            if not slot.ok:
                clinic.give_back(use)
                return _clinic_json({"error": CLINIC_BUSY_MESSAGE, "busy": True}, 503)
            result = generate_clinic_rewrite(resume_text, job_description, role)
        if "error" in result:
            if result.pop("unbilled", False):
                clinic.give_back(use)
                return _clinic_json(result, 503)
            # Paid for but unusable: keep the go and count it per IP too.
            return _clinic_json(result, 500)
        return _clinic_json(result)
    except Exception as e:
        print(f"Clinic rewrite error: {log_safe.describe(e)}")
        return _clinic_json({"error": "Something went wrong. Please try again."}, 500)


@app.route('/api/event', methods=['POST'])
@limiter.limit("60 per hour")
def track_client_event():
    """Accept client-side funnel events. Always returns 204 (silent).

    Gated by Origin/Referer to keep funnel analytics clean against drive-by
    POSTs from outside the app. Mismatches are logged + rejected (no 5xx).
    """
    origin = request.headers.get('Origin', '') or request.headers.get('Referer', '')
    if not _origin_allowed(origin):
        # Reject silently with 204 so we don't reveal the gate or trigger retries.
        # Log for visibility into abuse patterns.
        print(f"[/api/event] origin rejected: {log_safe.address(origin) or '<missing>'}")
        return '', 204
    try:
        data = request.get_json(silent=True) or {}
        event = data.get('event', '')
        if event in funnel_metrics.CLIENT_EVENTS:
            funnel_metrics.record(event, data.get("journey_id"))
    except Exception:
        pass
    return '', 204


@app.route('/api/feedback', methods=['POST'])
@limiter.limit("10 per hour")
def submit_feedback():
    """Store an optional "Was this useful?" comment.

    The Yes/No vote itself is a funnel counter sent through /api/event. This
    route takes only the free-text comment. It stores the cleaned comment, the
    date, the vote and the may-quote tick: no IP, journey ID, scan data or CV
    text (see backend/feedback.py). The comment is never logged.
    """
    origin = request.headers.get('Origin', '') or request.headers.get('Referer', '')
    if not _origin_allowed(origin):
        return jsonify({"error": "Not allowed."}), 403
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or not isinstance(data.get('useful'), bool):
        return jsonify({"error": "Invalid feedback."}), 400
    if not feedback.clean_comment(data.get('comment')):
        return jsonify({"error": "Please write a comment first."}), 400
    if not feedback.save_comment(data['useful'], data.get('comment'), data.get('may_quote') is True):
        return jsonify({"error": "We could not save your comment. Please try again later."}), 503
    funnel_metrics.record("feedback_comment")
    return jsonify({"ok": True}), 200


@app.route('/api/admin/feedback', methods=['GET'])
@limiter.exempt
def admin_feedback():
    """Return stored feedback comments. Bearer token auth (AUDIT_ADMIN_TOKEN).

    Usage: GET /api/admin/feedback?days=30
    """
    admin_token = os.getenv('AUDIT_ADMIN_TOKEN', '')
    if not admin_token:
        return jsonify({"error": "Not configured."}), 503
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer ') or not hmac_module.compare_digest(
            auth_header[7:].encode(), admin_token.encode()):
        return jsonify({"error": "Unauthorized."}), 401
    try:
        days = max(1, min(int(request.args.get('days', '30')), 90))
    except (ValueError, TypeError):
        days = 30
    resp = jsonify({"days": days, "comments": feedback.get_recent(days)})
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/admin/funnel', methods=['GET'])
@limiter.exempt
def admin_funnel():
    """Return funnel analytics. Bearer token auth (AUDIT_ADMIN_TOKEN)."""
    admin_token = os.getenv('AUDIT_ADMIN_TOKEN', '')
    if not admin_token:
        return jsonify({"error": "Not configured."}), 503

    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({"error": "Unauthorized."}), 401
    provided_token = auth_header[7:]
    if not hmac_module.compare_digest(provided_token, admin_token):
        return jsonify({"error": "Unauthorized."}), 401

    journey_param = request.args.get('journey_id')
    if journey_param:
        journey = funnel_metrics.get_journey(journey_param)
        return (jsonify(journey), 200) if journey else (jsonify({"error": "Journey not found."}), 404)

    # Single date or range
    date_param = request.args.get('date', '')
    days_param = request.args.get('days', '7')

    if date_param:
        metrics = funnel_metrics.get_day(date_param)
        return jsonify({"date": date_param, "metrics": metrics}), 200

    try:
        days = max(1, min(int(days_param), 90))
    except (ValueError, TypeError):
        days = 7
    return jsonify(funnel_metrics.get_range(days)), 200


@app.route('/api/admin/ai-metrics', methods=['GET'])
@limiter.exempt
def admin_ai_metrics():
    """
    Per-tool AI counters. Bearer token auth (AUDIT_ADMIN_TOKEN).

    ai_metrics has been recording requests, claude_calls, cache_hits,
    rate_rejects, budget_rejects and errors all along with nothing reading
    them. This exposes them, so rate_rejects on the scan / cover_letter /
    enhance_bullet / generate_summary per-visitor daily caps can be watched.

    Usage:
        GET /api/admin/ai-metrics?days=7
        GET /api/admin/ai-metrics?date=2026-08-28
    """
    admin_token = os.getenv('AUDIT_ADMIN_TOKEN', '')
    if not admin_token:
        return jsonify({"error": "Not configured."}), 503

    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({"error": "Unauthorized."}), 401
    if not hmac_module.compare_digest(auth_header[7:], admin_token):
        return jsonify({"error": "Unauthorized."}), 401

    date_param = request.args.get('date', '')
    if date_param:
        try:
            datetime.strptime(date_param, "%Y-%m-%d")
        except ValueError:
            return jsonify({"error": "date must be YYYY-MM-DD."}), 400
        dates = [date_param]
    else:
        try:
            days = min(max(int(request.args.get('days', '7')), 1), 30)
        except (ValueError, TypeError):
            days = 7
        today = datetime.now(timezone.utc)
        dates = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days)]

    tools = {}
    for tool in ai_metrics.ALL_TOOLS:
        by_date = {}
        totals = {}
        for d in dates:
            day = ai_metrics.get_metrics(tool, d)
            by_date[d] = day
            for field, value in day.items():
                totals[field] = totals.get(field, 0) + (value or 0)
        tools[tool] = {"totals": totals, "by_date": by_date}

    resp = jsonify({"dates": dates, "tools": tools,
                    # Today's spend in each pool (clinic mode has its own).
                    "budget_today": {"public": ai_budget.get_daily_usage(),
                                     "clinic": ai_budget.get_daily_usage(ai_budget.CLINIC)}})
    resp.headers['Cache-Control'] = 'no-store'
    return resp, 200


@app.route('/api/admin/audit/lookup', methods=['GET'])
@limiter.exempt
def admin_audit_lookup():
    """
    Admin endpoint to look up audit trails by provider identifier.
    Requires Bearer token auth. Fail-closed: 503 if AUDIT_ADMIN_TOKEN not configured.

    Usage: GET /api/admin/audit/lookup?type=session&id=cs_live_xxx
    Types: session, paystack_ref, pi, resend, token
    """
    # Fail closed — if admin token not configured, deny all access
    admin_token = os.getenv('AUDIT_ADMIN_TOKEN', '')
    if not admin_token:
        return jsonify({"error": "Audit lookup not configured."}), 503

    # Bearer token auth with timing-safe comparison
    auth_header = request.headers.get('Authorization', '')
    if not auth_header.startswith('Bearer '):
        return jsonify({"error": "Unauthorized."}), 401

    provided_token = auth_header[7:]  # Strip "Bearer "
    if not hmac_module.compare_digest(provided_token, admin_token):
        return jsonify({"error": "Unauthorized."}), 401

    # Parse query parameters
    lookup_type = request.args.get('type', '')
    lookup_id = request.args.get('id', '')

    if not lookup_type or not lookup_id:
        return jsonify({"error": "Missing 'type' and 'id' query parameters."}), 400

    # Route to the appropriate lookup method
    if lookup_type == 'token':
        result = audit_log.lookup_by_raw_token(lookup_id)
    elif lookup_type in ('session', 'paystack_ref', 'pi', 'resend'):
        result = audit_log.lookup_by_id(lookup_type, lookup_id)
    else:
        return jsonify({"error": f"Invalid type '{lookup_type}'. Use: session, paystack_ref, pi, resend, token"}), 400

    if not result:
        return jsonify({"error": "No audit trail found."}), 404

    return jsonify(result), 200


@app.route('/api/build/check-payment/<token>', methods=['GET'])
@limiter.limit("30 per hour")
def build_check_payment(token):
    """
    Check if payment has been confirmed for a CV token (frontend polls this).
    """
    try:
        if _redis_client:
            paid_key = f"resumeradar:cv_paid:{token}"
            is_paid = _redis_client.get(paid_key)
            return jsonify({"paid": bool(is_paid)})
        return jsonify({"paid": False})
    except Exception:
        return jsonify({"paid": False})


# ============================================================
# SECURITY HEADERS
# ============================================================

@app.after_request
def add_security_headers(response):
    """Add security headers to every response."""
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'SAMEORIGIN'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    # Report-Only first: surfaces violations in the browser console without
    # breaking anything. Flip to enforcing Content-Security-Policy once a
    # week of real traffic shows no unexpected violations.
    response.headers['Content-Security-Policy-Report-Only'] = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src https://fonts.gstatic.com; "
        "img-src 'self' data:; "
        "connect-src 'self'; "
        "frame-ancestors 'self'"
    )
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=()'
    # Cache static assets for 1 hour (not longer — filenames aren't fingerprinted)
    if request.path.startswith('/static/'):
        response.headers['Cache-Control'] = 'public, max-age=3600, stale-while-revalidate=600'
    # Prevent browser caching of CV builder API responses (PII protection)
    elif request.path.startswith('/api/build/'):
        response.headers['Cache-Control'] = 'no-store, no-cache, must-revalidate, max-age=0'
        response.headers['Pragma'] = 'no-cache'
    # Only add HSTS in production
    if not app.debug:
        response.headers['Strict-Transport-Security'] = 'max-age=31536000; includeSubDomains'
    # Block search engine indexing on staging
    if os.environ.get('STAGING') == 'true':
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    return response


# ============================================================
# ERROR HANDLERS
# ============================================================

@app.errorhandler(429)
def ratelimit_handler(e):
    return jsonify({"error": "Too many requests. Please wait a few minutes and try again."}), 429


@app.errorhandler(413)
def too_large(e):
    # Only a multipart form can hold a file. Werkzeug also answers 413 for a
    # pasted text field over 500 KB in a form under the 5 MB limit. One of
    # exactly 5 MB is over it: Werkzeug refuses that too.
    within_limit = request.content_length is not None and request.content_length < MAX_CONTENT_LENGTH
    if within_limit or request.mimetype != 'multipart/form-data':
        return jsonify({"error": TOO_MUCH_TEXT_MESSAGE}), 413
    return jsonify({"error": FILE_TOO_LARGE_MESSAGE}), 413


@app.errorhandler(404)
def not_found(e):
    """Serve branded 404 page for browser requests, JSON for API requests."""
    if request.path.startswith('/api/'):
        return jsonify({"error": "Not found."}), 404
    # Old links to the closed CV builder get their own short explanation.
    builder_closed = request.path == '/build' or request.path.startswith('/build/')
    return render_template('404.html', builder_closed=builder_closed), 404


@app.errorhandler(405)
def method_not_allowed(e):
    return jsonify({"error": "Method not allowed."}), 405


@app.errorhandler(500)
def server_error(e):
    return jsonify({"error": "Internal server error. Please try again."}), 500


# ============================================================
# RUN
# ============================================================

# Startup banner — runs under both Gunicorn and python app.py
print(f"\n📡 ResumeRadar starting up...")
print(f"   AI Suggestions: {'✅ Enabled' if os.getenv('ANTHROPIC_API_KEY') else '❌ No API key found'}")
print(f"   Stripe Checkout: {'✅ Enabled' if os.getenv('STRIPE_PRICE_ID') else '❌ Not configured'}")
print(f"   Rate Limiter: {'Redis' if os.getenv('REDIS_URL') else 'In-memory'}")
print(f"   Email Delivery: {'✅ Enabled' if os.getenv('RESEND_API_KEY') else '❌ Not configured'}")
print(f"   Paystack: {'✅ Enabled' if os.getenv('PAYSTACK_SECRET_KEY') else '❌ Not configured'}")
print(f"   Audit Log: {'✅ Enabled' if (os.getenv('AUDIT_HMAC_SECRET') and _redis_client) else '❌ Disabled (needs AUDIT_HMAC_SECRET + Redis)'}")
print(f"   Funnel Analytics: {'✅ Enabled' if _redis_client else '❌ Disabled (needs Redis)'}")
print(f"   Public Base URL: {'✅ Set' if _public_base_url else '❌ NOT SET'}")
if not _public_base_url and os.getenv('RENDER'):
    # Payment callbacks refuse to fall back to the client-controlled Host
    # header, so checkout will 500 until this is configured.
    print("   🚨 CRITICAL: PUBLIC_BASE_URL missing in production — "
          "payment checkout will fail until it is set in the Render dashboard.")

if __name__ == '__main__':
    port = int(os.getenv('PORT', 5001))
    debug = os.getenv('FLASK_ENV', 'development') == 'development'
    print(f"   Debug mode: {'On' if debug else 'Off'}")
    print(f"   URL: http://localhost:{port}\n")
    app.run(host='0.0.0.0', port=port, debug=debug)
