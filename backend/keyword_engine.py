"""
Keyword Extraction & Matching Engine
The deterministic, rule-based part of our hybrid analysis.
Extracts keywords from job descriptions and matches them against resumes.
"""

import functools
import re

# ============================================================
# KEYWORD CATEGORIES
# These help us classify what type of keyword is missing,
# so we can give more specific advice.
# ============================================================

TECHNICAL_SKILLS = {
    # Cloud & Infrastructure
    "aws", "azure", "gcp", "cloud computing",
    "ec2", "s3", "lambda", "rds", "vpc", "iam", "cloudformation", "cloudwatch",
    "terraform", "pulumi", "ansible", "puppet", "chef", "infrastructure as code", # Containers & Orchestration
    "docker", "kubernetes", "containers", "ecs", "eks", "fargate",
    "openshift", "helm", "container orchestration",
    # CI/CD & DevOps
    "ci/cd", "jenkins", "github actions", "gitlab ci", "circleci",
    "devops", "devsecops", "continuous integration", "continuous delivery",
    "continuous deployment", "argocd", "spinnaker",
    # Programming Languages
    "python", "javascript", "typescript", "java", "c#", "c++", "go", "rust", "ruby", "php", "swift", "kotlin", "scala", "r", "matlab",
    "bash", "shell scripting", "powershell",
    # Web & Frontend
    "react", "angular", "vue", "next.js", "node.js", "express", "html", "css",
    "tailwind", "bootstrap", "sass", "webpack", "vite",
    # Backend & APIs
    "rest", "graphql", "apis", "microservices",
    "serverless", "flask", "django", "spring boot", "fastapi",
    # Data & Databases
    "sql", "nosql", "postgresql", "mysql", "mongodb", "dynamodb", "redis",
    "elasticsearch", "cassandra", "oracle", "database", "data modeling",
    "etl", "data pipeline", "data warehouse", "redshift", "bigquery",
    "snowflake", "spark", "tableau", "kafka", "airflow",
    # AI & ML
    "machine learning", "deep learning", "ai", "nlp", "computer vision", "tensorflow",
    "pytorch", "scikit-learn", "llm", "generative ai",
    # Security
    "security", "cybersecurity", "encryption", "oauth", "sso", "identity",
    "access management", "zero trust", "penetration testing", "siem",
    "compliance", "gdpr", "hipaa", "soc 2",
    # Monitoring & Observability
    "monitoring", "observability", "logging", "prometheus", "grafana",
    "datadog", "splunk", "new relic", "elk stack", "cloudtrail",
    # Networking
    "networking", "dns", "tcp/ip", "http", "https", "load balancing",
    "cdn", "cloudfront", "route 53", "vpn", "firewall",
    # Version Control
    "git", "github", "gitlab", "bitbucket", "version control",
    # Operating Systems
    "linux", "windows server", "unix", "macos",
    # Methodologies
    "agile", "scrum", "kanban", "waterfall", "sdlc", "lean",
    "sprint", "jira", "confluence",
    # Testing
    "testing", "unit testing", "integration testing", "test automation",
    "selenium", "cypress", "jest", "pytest", "qa", "quality assurance",
}

SOFT_SKILLS = {
    "communication", "leadership", "teamwork", "collaboration", "problem solving",
    "critical thinking", "analytical", "attention to detail",
    "time management", "project management", "stakeholder management",
    "mentoring", "coaching", "presentation", "public speaking",
    "negotiation", "conflict resolution", "decision making", "adaptability", "flexibility", "creativity", "innovation",
    "strategic thinking", "strategic planning", "customer facing",
    "cross-functional", "self-motivated", "self-starter",
    "results-driven", "fast-paced", "multitasking", "prioritization", "organizational",
    "interpersonal", "written communication", "verbal communication",
    "emotional intelligence", "relationship building",
}

CERTIFICATIONS = {
    # AWS
    "aws certified", "solutions architect", "cloud practitioner",
    "developer associate", "sysops administrator", "devops engineer",
    "data analytics", "database specialty", "security specialty",
    "machine learning specialty", "advanced networking",
    # Azure
    "azure certified", "az-900", "az-104", "az-305", "az-400",
    "azure fundamentals", "azure administrator", "azure solutions architect",
    # GCP
    "google cloud certified", "professional cloud architect",
    "associate cloud engineer", "professional data engineer",
    # Other
    "pmp", "prince2", "itil", "comptia", "cissp", "cism", "cisa",
    "ccna", "ccnp", "certified kubernetes", "cka", "ckad",
    "csm", "safe", "togaf",
}

EDUCATION_KEYWORDS = {
    "bachelor", "master", "mba", "phd", "doctorate", "degree",
    "computer science", "information technology", "engineering",
    "mathematics", "statistics", "data science", "business administration",
    "bsc", "msc", "b.s.", "m.s.", "b.a.", "m.a.",
}

# Fields of study. These only name a qualification when a degree word sits
# next to them ("BSc in Engineering"). On their own they are usually job
# titles, team names or skills: "Engineering Manager", "our data science
# team", "strong statistics".
EDUCATION_FIELDS = {
    "computer science", "information technology", "engineering",
    "mathematics", "statistics", "data science", "business administration",
}

_FIELD_NAMES = "|".join(re.escape(field) for field in sorted(EDUCATION_FIELDS))
# BA, BS, MA and MS are degrees only before "in", "degree", "hons", "or" or a
# subject ("BS Computer Science"), so "Boston, MA" and "50 ms" are not.
# "or" counts only when another degree name follows ("BA or BSc", "MA or MS in"),
# not in "Boston, MA or remote" or "the BA or PM".
_SHORT_DEGREE_CONTEXT = (r"(?=[ \t]+(?:in|degree|hons)\b|[ \t]*\(hons\)|,?[ \t]+(?:" + _FIELD_NAMES + r")\b|"
                         r"[ \t]+or[ \t]+(?:[bm]\.?(?:sc|eng|tech|[as])\.?|ph\.?d|mba|bachelor|master)\b)")
# Degree names that are not keywords of their own count as their level, so a
# BEng meets "bachelor's degree" and an MS meets "master's".
_BACHELOR_DEGREE = re.compile(
    r"\bbachelor(?=['’]?s\b|\b)|(?<!\w)(?:b\.?eng|b\.?tech|b\.?com|ll\.?b)\b|\bb[as]" + _SHORT_DEGREE_CONTEXT,
    re.IGNORECASE)
# "master" is the degree only as "master's", "masters", "master of <subject>",
# "master in" or "master degree", never in "Scrum Master(s)", "master data"
# or "mastering".
_MASTER_DEGREE = re.compile(
    r"(?<!scrum\s)\bmaster(?:['’]?s\b|\s+in\b|\s+degree\b|\s+of\s+(?:science|arts|engineering|"
    r"business|philosophy|research|laws|public|education|fine|computer|data|information)\b)|"
    r"(?<!\w)(?:m\.?eng|m\.?tech)\b|(?<!\d)(?<!\d\s)\bm[as]" + _SHORT_DEGREE_CONTEXT,
    re.IGNORECASE)
# "degree" is not "a high degree of autonomy" or "360-degree feedback".
_DEGREE_WORD = re.compile(r"(?<![\w-])degrees?\b(?!\s+of\b)", re.IGNORECASE)
_DOCTORATE = re.compile(r"\bdoctora(?:te|l)s?\b", re.IGNORECASE)

# Words that show a sentence is about a qualification.
_DEGREE_CUE = re.compile(
    r"\b(?:mba|ph\.?d|[bm]sc|hnd|hnc|(?:under|post)?graduates?|"
    r"diplomas?|university|college|studied|major(?:ing)?\s+in|qualified\s+in)\b|"
    r"\b[bm]\.(?:s|a|sc|eng|tech)\.",
    re.IGNORECASE)
# "Computer Science, Engineering or a related field" is one requirement: the
# fields are joined only by commas, "or", "and/or" or "/", with an "or" or
# "/" somewhere in the list, or the list ends with "or a related field".
_FIELD_JOIN = re.compile(r"\s*(?:,\s*)?(?:(?:and\s*/\s*)?or\s+(?:(?:an?|any)\s+)?(?:other\s+)?"
                         r"(?:(?:related|similar|equivalent|relevant)\s+)?|/\s*)?", re.IGNORECASE)
_RELATED_FIELD = re.compile(r"\s*(?:,\s*)?or\s+(?:an?\s+|any\s+)?(?:other\s+)?(?:related|similar|equivalent|relevant)\b",
                            re.IGNORECASE)
# On a CV the subject often sits a line or two from the degree or heading.
_CV_EDUCATION_CUE = re.compile(r"\b(?:education|academic|school|institute|university|college)\b", re.IGNORECASE)
_CV_EDUCATION_LINES = 3
# Under an education heading, "MS Machine Learning" or "BA, History" is a
# degree in any subject, not only the fields listed above.
# "MS Office" and the like are software, not degrees.
_NOT_A_SUBJECT = (r"(?!(?:office|excel|word|outlook|powerpoint|teams|project|access|sql|azure|dynamics|"
                  r"visio|sharepoint|exchange|windows|365)\b)")
_CV_SHORT_DEGREE = {
    "bachelor": re.compile(r"^[ \t]*b[as],?[ \t]+" + _NOT_A_SUBJECT + r"[a-z]", re.IGNORECASE | re.MULTILINE),
    "master": re.compile(r"^[ \t]*m[as],?[ \t]+" + _NOT_A_SUBJECT + r"[a-z]", re.IGNORECASE | re.MULTILINE),
}
# Levels offered as a choice: "MS or PhD", "Bachelor's or Master's", "BS/MS".
EDUCATION_LEVELS = {"bachelor", "master", "phd", "doctorate", "mba", "bsc", "msc", "b.s.", "m.s.", "b.a.", "m.a."}
_LEVEL_JOIN = re.compile(r"(?:['’]?s)?\s*(?:,\s*)?(?:or\s+|/\s*)?", re.IGNORECASE)

# Sentence units for job descriptions. Abbreviations such as "B.S." and "e.g."
# do not end a sentence, so "B.S. in Computer Science" stays together.
_JD_SENTENCE_SPLIT = re.compile(
    r'(?<=[.!?])(?<!\.[A-Za-z]\.)(?<!\.[A-Za-z]{2}\.)(?<!\.[A-Za-z]{3}\.)(?<!\.[A-Za-z]{4}\.)\s+|[;\n]+')
# How each recognised term is written when shown to a person. Matching stays
# lower-case; this only changes display ("cdn" -> "CDN"). Terms not listed
# are ordinary words and are shown as they are.
KEYWORD_DISPLAY = {
    "aws": "AWS", "azure": "Azure", "gcp": "GCP", "ec2": "EC2", "s3": "S3",
    "lambda": "Lambda", "rds": "RDS", "vpc": "VPC", "iam": "IAM",
    "cloudformation": "CloudFormation", "cloudwatch": "CloudWatch",
    "terraform": "Terraform", "pulumi": "Pulumi", "ansible": "Ansible",
    "puppet": "Puppet", "chef": "Chef",
    "docker": "Docker", "kubernetes": "Kubernetes", "ecs": "ECS",
    "eks": "EKS", "fargate": "Fargate", "openshift": "OpenShift", "helm": "Helm",
    "ci/cd": "CI/CD", "jenkins": "Jenkins",
    "github actions": "GitHub Actions", "gitlab ci": "GitLab CI",
    "circleci": "CircleCI", "devops": "DevOps", "devsecops": "DevSecOps",
    "argocd": "Argo CD", "spinnaker": "Spinnaker",
    "python": "Python", "javascript": "JavaScript", "typescript": "TypeScript",
    "java": "Java", "c#": "C#", "c++": "C++", "go": "Go",
    "rust": "Rust", "ruby": "Ruby", "php": "PHP", "swift": "Swift",
    "kotlin": "Kotlin", "scala": "Scala", "r": "R", "matlab": "MATLAB",
    "bash": "Bash", "powershell": "PowerShell",
    "react": "React",
    "angular": "Angular", "vue": "Vue",
    "next.js": "Next.js", "node.js": "Node.js", "express": "Express", "html": "HTML", "css": "CSS",
    "tailwind": "Tailwind", "bootstrap": "Bootstrap", "sass": "Sass",
    "webpack": "Webpack", "vite": "Vite",
    "rest": "REST", "graphql": "GraphQL",
    "apis": "APIs", "flask": "Flask", "django": "Django",
    "spring boot": "Spring Boot", "fastapi": "FastAPI",
    "sql": "SQL", "nosql": "NoSQL", "postgresql": "PostgreSQL", "mysql": "MySQL",
    "mongodb": "MongoDB", "dynamodb": "DynamoDB", "redis": "Redis",
    "elasticsearch": "Elasticsearch", "cassandra": "Cassandra", "oracle": "Oracle",
    "etl": "ETL", "redshift": "Redshift", "bigquery": "BigQuery",
    "snowflake": "Snowflake", "spark": "Spark",
    "tableau": "Tableau", "kafka": "Kafka", "airflow": "Airflow",
    "ai": "AI", "nlp": "NLP", "tensorflow": "TensorFlow",
    "pytorch": "PyTorch", "llm": "LLM", "generative ai": "generative AI",
    "oauth": "OAuth", "sso": "SSO", "siem": "SIEM", "gdpr": "GDPR",
    "hipaa": "HIPAA", "soc 2": "SOC 2",
    "prometheus": "Prometheus", "grafana": "Grafana", "datadog": "Datadog",
    "splunk": "Splunk", "new relic": "New Relic", "elk stack": "ELK Stack",
    "cloudtrail": "CloudTrail",
    "dns": "DNS", "tcp/ip": "TCP/IP", "http": "HTTP", "https": "HTTPS",
    "cdn": "CDN", "cloudfront": "CloudFront", "route 53": "Route 53", "vpn": "VPN",
    "git": "Git", "github": "GitHub", "gitlab": "GitLab", "bitbucket": "Bitbucket",
    "linux": "Linux", "windows server": "Windows Server", "unix": "Unix",
    "macos": "macOS",
    "agile": "Agile", "scrum": "Scrum", "kanban": "Kanban", "sdlc": "SDLC",
    "jira": "Jira", "confluence": "Confluence",
    "selenium": "Selenium", "cypress": "Cypress", "jest": "Jest", "qa": "QA",
    # Certifications
    "aws certified": "AWS Certified", "solutions architect": "Solutions Architect",
    "cloud practitioner": "Cloud Practitioner",
    "developer associate": "Developer Associate",
    "sysops administrator": "SysOps Administrator",
    "devops engineer": "DevOps Engineer", "azure certified": "Azure Certified",
    "az-900": "AZ-900", "az-104": "AZ-104", "az-305": "AZ-305", "az-400": "AZ-400",
    "azure fundamentals": "Azure Fundamentals",
    "azure administrator": "Azure Administrator",
    "azure solutions architect": "Azure Solutions Architect",
    "google cloud certified": "Google Cloud Certified",
    "professional cloud architect": "Professional Cloud Architect",
    "associate cloud engineer": "Associate Cloud Engineer",
    "professional data engineer": "Professional Data Engineer",
    "pmp": "PMP", "prince2": "PRINCE2", "itil": "ITIL", "comptia": "CompTIA",
    "cissp": "CISSP", "cism": "CISM", "cisa": "CISA", "ccna": "CCNA",
    "ccnp": "CCNP", "certified kubernetes": "Certified Kubernetes", "cka": "CKA",
    "ckad": "CKAD", "csm": "CSM", "safe": "SAFe",
    "togaf": "TOGAF",
    # Education
    "mba": "MBA", "phd": "PhD", "bsc": "BSc", "msc": "MSc", "b.s.": "B.S.",
    "m.s.": "M.S.", "b.a.": "B.A.", "m.a.": "M.A.",
}


def display_keyword(keyword):
    """Return a recognised term the way people write it (CDN, CloudFront)."""
    return KEYWORD_DISPLAY.get(keyword, keyword)


def keyword_display_map(*keyword_groups):
    """Display names for the terms in the given {category: [terms]} dicts.

    Only terms whose display form differs are included, so the map stays small.
    """
    terms = {term for group in keyword_groups for words in group.values() for term in words}
    return {term: KEYWORD_DISPLAY[term] for term in sorted(terms) if term in KEYWORD_DISPLAY}


# Education terms that are equivalent for matching purposes.
# If a JD says "bachelor" and a resume says "bsc", that's a match.
EDUCATION_EQUIVALENCES = [
    {"bachelor", "bsc", "b.s.", "b.a.", "ba", "bs", "beng", "btech", "bcom", "llb", "degree"},
    {"master", "msc", "m.s.", "m.a.", "ma", "ms", "meng", "mtech", "degree"},
    {"phd", "doctorate", "ph.d.", "degree"},
    {"mba", "degree"},
]

# Skills, tools and registrations from common non-technical jobs (issue #30).
# They score as technical skills or certifications, so a nursing or teaching
# ad is matched on what it really asks for, not only on soft skills. Each is
# a phrase people use for one requirement; single everyday words are left out.
ROLE_SKILLS = {
    # Health and care
    "triage", "wound care", "medication administration", "patient care", "care planning",
    "infection control", "clinical observations", "venepuncture", "cannulation", "catheterisation",
    "safeguarding", "mental capacity act", "dementia care", "personal care", "moving and handling",
    "end of life care", "dispensing", "controlled drugs", "patient records",
    # Education
    "national curriculum", "lesson planning", "behaviour management", "send", "phonics", "eyfs",
    "key stage 1", "key stage 2", "differentiation", "ehcp", "child protection",
    # Retail, hospitality and customer service
    "visual merchandising", "stock control", "cash handling", "kpis", "p&l", "loss prevention",
    "customer service", "complaint handling", "call handling", "food safety", "menu planning",
    "allergen management", "mise en place", "rota planning",
    # Finance, payroll and admin
    "xero", "sage", "quickbooks", "vat returns", "month-end", "reconciliations", "management accounts",
    "budgeting", "forecasting", "variance analysis", "accounts payable", "accounts receivable",
    "purchase ledger", "sales ledger", "payroll", "paye", "hmrc", "auto-enrolment", "ifrs",
    "financial reporting", "excel", "microsoft office", "diary management", "minute taking", "data entry",
    # People and recruitment
    "employee relations", "recruitment", "onboarding", "absence management", "employment law", "hris",
    "candidate sourcing", "business development",
    # Warehouse, logistics, trades and construction
    "forklift", "picking and packing", "goods in", "stock rotation", "manual handling",
    "health and safety", "risk assessment", "supply chain", "freight", "customs", "route planning",
    "wms", "incoterms", "sap", "fault finding", "inspection and testing", "autocad",
    "subcontractor management", "site management", "cdm",
    # Legal and social work
    "conveyancing", "land registry", "sdlt", "legal research", "case management", "care act",
    "children act", "multi-agency working", "care proceedings",
    # Sales, marketing, design and digital
    "b2b", "lead generation", "account management", "cold calling", "crm", "salesforce", "hubspot",
    "seo", "ppc", "google analytics", "google ads", "social media", "content marketing",
    "email marketing", "mailchimp", "copywriting", "canva", "photoshop", "illustrator", "indesign",
    "figma", "adobe creative cloud", "typography", "branding", "shopify", "conversion rate optimisation",
    "event management", "supplier management", "power bi", "data visualisation", "dax",
    "product roadmap", "user research", "a/b testing", "okrs", "user stories", "technical documentation",
    "markdown", "style guide",
    # Named tools and methods that job ads list as their own requirements
    "swiftui", "uikit", "xctest", "xcode", "objective-c", "core data", "jetpack compose",
    ".net", "asp.net", "entity framework", "xunit", "nunit", "junit", "mockito", "maven", "gradle",
    "sql server", "t-sql", "ssis", "ssrs", "pandas", "openapi", "wordpress", "pivot tables",
    "burp suite", "owasp", "nmap", "metasploit", "active directory",
    "information governance", "data quality", "record keeping", "anti-money laundering",
    "performance tuning", "backup and recovery", "high availability", "replication",
    "consumer units", "rewires", "brand guidelines", "print-ready artwork", "motion graphics",
    "assessment for learning", "eal", "batch cooking", "cis", "making tax digital",
    "entra id", "rbac", "log analytics", "kql", "arm templates", "bicep",
    "counterbalance", "reach truck", "handheld scanners", "loading and unloading",
}
TECHNICAL_SKILLS |= ROLE_SKILLS

ROLE_CERTIFICATIONS = {
    "nmc registration", "qts", "dbs check", "cscs", "smsts", "sssts", "acca", "cima", "aat", "cipd",
    "food hygiene certificate", "haccp", "18th edition", "nvq", "cilex", "gphc", "sia licence",
    "first aid", "iosh", "nebosh", "driving licence", "hcpc", "social work england", "part p",
    "oscp", "crest", "psm", "immediate life support", "ecs card",
}
CERTIFICATIONS |= ROLE_CERTIFICATIONS

KEYWORD_DISPLAY.update({
    "send": "SEND", "eyfs": "EYFS", "ehcp": "EHCP", "kpis": "KPIs", "p&l": "P&L", "xero": "Xero",
    "sage": "Sage", "quickbooks": "QuickBooks", "vat returns": "VAT returns", "paye": "PAYE",
    "hmrc": "HMRC", "ifrs": "IFRS", "excel": "Excel", "microsoft office": "Microsoft Office",
    "hris": "HRIS", "wms": "WMS", "sap": "SAP", "autocad": "AutoCAD", "cdm": "CDM",
    "sdlt": "SDLT", "b2b": "B2B", "crm": "CRM", "salesforce": "Salesforce", "hubspot": "HubSpot",
    "seo": "SEO", "ppc": "PPC", "google analytics": "Google Analytics", "google ads": "Google Ads",
    "mailchimp": "Mailchimp", "canva": "Canva", "photoshop": "Photoshop", "illustrator": "Illustrator",
    "indesign": "InDesign", "figma": "Figma", "adobe creative cloud": "Adobe Creative Cloud",
    "shopify": "Shopify", "power bi": "Power BI", "dax": "DAX", "okrs": "OKRs", "a/b testing": "A/B testing",
    "nmc registration": "NMC registration", "qts": "QTS", "dbs check": "DBS check", "cscs": "CSCS",
    "smsts": "SMSTS", "sssts": "SSSTS", "acca": "ACCA", "cima": "CIMA", "aat": "AAT", "cipd": "CIPD",
    "haccp": "HACCP", "nvq": "NVQ", "cilex": "CILEx", "gphc": "GPhC", "sia licence": "SIA licence",
    "iosh": "IOSH", "nebosh": "NEBOSH", "hcpc": "HCPC", "social work england": "Social Work England",
    "part p": "Part P", "key stage 1": "Key Stage 1", "key stage 2": "Key Stage 2",
    "mental capacity act": "Mental Capacity Act", "care act": "Care Act", "children act": "Children Act",
    "land registry": "Land Registry", "18th edition": "18th Edition",
    "swiftui": "SwiftUI", "uikit": "UIKit", "xctest": "XCTest", "xcode": "Xcode", "objective-c": "Objective-C",
    "core data": "Core Data", "eal": "EAL", "cis": "CIS", "making tax digital": "Making Tax Digital",
    "entra id": "Entra ID", "rbac": "RBAC", "log analytics": "Log Analytics", "kql": "KQL", "arm templates": "ARM templates",
    "bicep": "Bicep", "jetpack compose": "Jetpack Compose", ".net": ".NET", "asp.net": "ASP.NET",
    "entity framework": "Entity Framework", "xunit": "xUnit", "nunit": "NUnit", "junit": "JUnit",
    "mockito": "Mockito", "maven": "Maven", "gradle": "Gradle", "sql server": "SQL Server", "t-sql": "T-SQL",
    "ssis": "SSIS", "ssrs": "SSRS", "openapi": "OpenAPI", "wordpress": "WordPress", "burp suite": "Burp Suite",
    "owasp": "OWASP", "nmap": "Nmap", "metasploit": "Metasploit", "active directory": "Active Directory",
    "oscp": "OSCP", "crest": "CREST", "psm": "PSM", "immediate life support": "Immediate Life Support",
    "ecs card": "ECS card",
})

# Other ways people write a recognised term (issue #31). Keys are canonical
# vocabulary terms; values are regexes (case-insensitive, whole words) that
# also count as that term. The CV and the job description go through the same
# table, so "K8s" on a CV meets "Kubernetes" in an ad and the other way round.
TERM_ALIASES = {
    # Technical spellings and abbreviations
    "kubernetes": [r"k8s"],
    "postgresql": [r"postgres", r"psql"],
    "javascript": [r"js", r"ecmascript", r"es6"],
    "typescript": [r"ts"],
    "node.js": [r"node\.?js"],
    "react": [r"react\.?js"],
    "vue": [r"vue\.?js"],
    "next.js": [r"nextjs"],
    "spark": [r"apache spark", r"pyspark"],
    "aws": [r"amazon web services"],
    "gcp": [r"google cloud(?: platform)?(?! certified)"],
    "ci/cd": [r"cicd", r"ci\s*/\s*cd",
              r"continuous integration\s*(?:and|&|/|,)\s*(?:continuous\s+)?(?:delivery|deployment)"],
    "continuous integration": [r"ci\s*/\s*cd", r"cicd"],
    "continuous delivery": [r"ci\s*/\s*cd", r"cicd"],
    "rest": [r"restful"],
    "apis": [r"api"],
    "ai": [r"artificial intelligence"],
    "nlp": [r"natural language processing"],
    "llm": [r"llms", r"large language models?"],
    "infrastructure as code": [r"iac"],
    "soc 2": [r"soc2", r"soc ii"],
    "go": [r"golang"],
    # Non-technical spellings and plain words
    "medication administration": [r"administer(?:ed|ing|s)? (?:\w+ ){0,3}(?:medications?|medicines)",
                                  r"medicines? administration", r"medicat(?:ion|ions) rounds?", r"medicines? rounds?", r"drug rounds?"],
    "care planning": [r"care plans?"],
    "patient records": [r"patient record", r"(?:electronic|health) records? (?:system|of patients)"],
    "clinical observations": [r"news2", r"vital signs", r"(?:patient|clinical) obs"],
    "catheterisation": [r"catheteri[sz]ation", r"catheter care"],
    "moving and handling": [r"manual handling of (?:patients|people|service users)", r"hoist(?:ing)?"],
    "lesson planning": [r"plan(?:ned|ning|s)? (?:\w+ )?lessons", r"lesson plans?"],
    "behaviour management": [r"behaviou?r management", r"manag(?:ed|ing|e) (?:pupils['’]? |classroom )?behaviou?r"],
    "key stage 1": [r"ks1"],
    "key stage 2": [r"ks2"],
    "eyfs": [r"early years foundation stage"],
    "ehcp": [r"education,? health and care plans?"],
    "kpis": [r"kpi", r"key performance indicators?"],
    "p&l": [r"profit and loss", r"p\s*and\s*l"],
    "stock control": [r"stock management", r"inventory (?:control|management)", r"stock takes?", r"stocktak(?:e|es|ing)"],
    "cash handling": [r"handl(?:ed|ing|e) cash", r"cashing up", r"till (?:management|work)"],
    "customer service": [r"customer services", r"customer care", r"serv(?:ed|ing) customers"],
    "complaint handling": [r"handl(?:ed|ing|e) (?:customer )?complaints", r"complaints? handling", r"resolv(?:ed|ing|e) complaints",
                           r"deal(?:t|s|ing)? with (?:\w+ ){0,2}complaints", r"handl(?:ed|ing|es?) (?:\w+ ){0,3}complaints"],
    # A bare "rota" is usually a shift pattern ("Monday to Saturday rota"), not planning one.
    "rota planning": [r"(?:plan|build|built|writ|wrote|draw|drew|manag|ran|run|creat|prepar|organi[sz]|set)\w* "
                      r"(?:\w+ ){0,3}rotas?", r"rotas? (?:planning|management|building)", r"rota planner",
                      r"staff scheduling", r"labour scheduling"],
    "food safety": [r"food hygiene"],
    "allergen management": [r"allergens?"],
    "vat returns": [r"vat"],
    "month-end": [r"month end(?: close)?", r"period end"],
    "reconciliations": [r"reconcil(?:ed|ing|iation|e)", r"bank recs?"],
    "budgeting": [r"manag(?:ed|ing|e) (?:\w+ ){0,2}budgets?", r"budget (?:management|holder|setting)"],
    "accounts payable": [r"purchase ledger", r"\bap\b(?= (?:and|&) ar)"],
    "accounts receivable": [r"sales ledger", r"credit control"],
    "auto-enrolment": [r"auto[- ]enrol(?:ment|led)?", r"pension enrolment"],
    "microsoft office": [r"ms office", r"office 365", r"microsoft 365", r"microsoft (?:word|outlook|excel|powerpoint)",
                         r"word,? (?:and|&) (?:excel|outlook)"],
    "minute taking": [r"tak(?:e|ing|en) minutes", r"took minutes"],
    "diary management": [r"manag(?:ed|ing|e) (?:\w+ )?diar(?:y|ies)", r"calendar management",
                        r"manag(?:ed|ing|e) (?:\w+ ){0,4}calendars?"],
    "recruitment": [r"talent acquisition", r"end[- ]to[- ]end recruiting"],
    "candidate sourcing": [r"sourc(?:ed|ing|e) candidates", r"headhunting"],
    "employee relations": [r"\ber\b(?= case)", r"disciplinar(?:y|ies)(?: and grievances?)?", r"grievances?"],
    "absence management": [r"manag(?:ed|ing|e) absence", r"sickness absence"],
    "forklift": [r"counterbalance", r"reach truck", r"flt"],
    # Which truck an ad asks for matters: a reach truck licence is not a counterbalance one.
    "counterbalance": [r"counter[- ]balance"],
    "reach truck": [r"reach trucks", r"reach[- ]truck"],
    "handheld scanners": [r"hand[- ]?held (?:rf )?scanners?", r"rf (?:scanners?|guns?)", r"scanning guns?"],
    "loading and unloading": [r"(?:un)?load(?:ed|ing|s)? (?:and (?:un)?load(?:ed|ing|s)? )?(?:\w+ ){0,2}(?:hgvs|lorries|trailers|containers|vans)"],
    "picking and packing": [r"pick(?:ing)? (?:and|&) pack(?:ing)?", r"order picking"],
    "manual handling": [r"lifting (?:and|&) carrying"],
    "risk assessment": [r"risk assessments", r"rams"],
    "inspection and testing": [r"testing and inspection", r"inspect(?:ing|ed)? and test(?:ing|ed)?", r"eicrs?",
                               r"periodic inspections?"],
    "subcontractor management": [r"manag(?:ed|ing|e) (?:\w+ )?(?:sub-?contractors|trades)"],
    "cdm": [r"construction \(design and management\)", r"cdm 2015"],
    "sdlt": [r"stamp duty(?: land tax)?"],
    "multi-agency working": [r"multi[- ]agency", r"partner agencies",
                             r"work(?:ed|ing)? (?:closely )?with (?:\w+,? ){0,4}(?:police|health visitors|school nurses|"
                             r"social workers|other agencies)"],
    "case management": [r"caseloads?", r"case files?"],
    "lead generation": [r"generat(?:ed|ing|e) leads", r"prospecting"],
    "account management": [r"manag(?:ed|ing|e) (?:\w+ )?accounts", r"account manager"],
    "crm": [r"customer relationship management"],
    "seo": [r"search engine optimi[sz]ation"],
    "ppc": [r"pay[- ]per[- ]click", r"paid search"],
    "google analytics": [r"ga4", r"universal analytics"],
    "social media": [r"instagram", r"tiktok", r"linkedin (?:ads|campaigns|content)"],
    "adobe creative cloud": [r"adobe creative suite", r"creative cloud", r"adobe cc"],
    "conversion rate optimisation": [r"conversion rate optimi[sz]ation", r"cro"],
    "event management": [r"event planning", r"(?:planned|ran|organi[sz]ed|managed|delivered) (?:\w+ ){0,2}events"],
    "data visualisation": [r"data visuali[sz]ation", r"dashboards?"],
    "product roadmap": [r"roadmaps?"],
    "a/b testing": [r"a/b tests?", r"split testing"],
    "okrs": [r"okr", r"objectives and key results"],
    "technical documentation": [r"(?:api|system|systems|user|software|process|developer|product|code) documentation",
                                r"document(?:ed|ing)? (?:\w+ ){0,2}(?:apis?|systems?|processes|code|software)"],
    "user research": [r"user interviews", r"usability testing"],
    "openapi": [r"swagger"],
    "objective-c": [r"objective c", r"obj-c"],
    ".net": [r"\.net core", r"dotnet"],
    "asp.net": [r"asp\.net core"],
    "entity framework": [r"ef core"],
    "t-sql": [r"tsql", r"transact-sql"],
    "pivot tables": [r"pivot ?tables?", r"pivots"],
    "anti-money laundering": [r"anti money laundering", r"\baml\b"],
    "immediate life support": [r"\bils\b"],
    "consumer units": [r"consumer unit(?: changes| upgrades| replacements)?", r"fuse ?boards?"],
    "rewires": [r"rewir(?:e|ed|ing)"],
    "brand guidelines": [r"brand (?:guidelines|guides?|standards)"],
    "print-ready artwork": [r"print[- ]ready (?:artwork|files|pdfs?)", r"artwork for print"],
    "motion graphics": [r"after effects"],
    "assessment for learning": [r"\bafl\b", r"formative assessment"],
    "batch cooking": [r"batch[- ]cook(?:ed|ing|s)?"],
    "making tax digital": [r"\bmtd\b"],
    "entra id": [r"azure ad", r"azure active directory", r"microsoft entra"],
    "rbac": [r"role[- ]based access control"],
    "arm templates": [r"arm template"],
    "ecs card": [r"(?:jib\s*(?:/\s*)?)?ecs (?:gold |black |white |blue )?card",
                 r"(?:jib\s*(?:/\s*)?)?ecs\s*(?:/|or|and|&)\s*cscs (?:gold |black |white |blue )?card"],
    "psm": [r"professional scrum master"],
    "record keeping": [r"record[- ]keeping", r"(?:kept|keep|keeping|maintain\w*) (?:accurate |clear |up-to-date )?records",
                       r"(?:care|daily|clinical|visit|case|patient|medication) (?:records|notes)"],
    "performance tuning": [r"query (?:tuning|optimi[sz]ation)", r"tun(?:ed|ing|e) (?:\w+ ){0,2}queries"],
    "high availability": [r"\bha\b(?= (?:clusters?|setup|pairs?))"],
    # Registrations and certificates
    "nmc registration": [r"nmc(?: pin| registered| registrant)?", r"registered nurse \(rgn\)", r"rgn"],
    "qts": [r"qualified teacher status"],
    "dbs check": [r"(?:enhanced )?dbs", r"criminal records check"],
    "cscs": [r"cscs card"],
    "food hygiene certificate": [r"food hygiene (?:level [23]|certificate)", r"level [23] food (?:hygiene|safety)"],
    "18th edition": [r"bs ?7671", r"18th edition wiring regulations"],
    "first aid": [r"first aider", r"first aid at work"],
    "sia licence": [r"sia (?:licen[cs]e|badge)"],
    "driving licence": [r"full (?:uk )?(?:driving )?licen[cs]e", r"driving licen[cs]e"],
    "csm": [r"certified scrum ?master", r"scrum master certif\w*"],
    # Soft skills in plain words
    "teamwork": [r"team ?work(?:ing)?", r"team player", r"work(?:ed|ing|s)? (?:closely |well )?(?:with|in|as part of|alongside) (?:a |the |my |our )?(?:\w+ ){0,3}team",
                 r"work(?:ed|ing|s)? (?:closely )?alongside"],
    "problem solving": [r"problem[- ]solv\w*", r"solv(?:ed|ing|e) (?:\w+ ){0,2}problems", r"sort(?:ed|ing) out (?:\w+ ){0,2}problems"],
    "attention to detail": [r"detail[- ]oriented", r"eye for detail", r"careful and accurate", r"meticulous", r"high (?:level|degree) of accuracy"],
    "leadership": [r"led (?:a |the )?(?:\w+ )?team", r"ran (?:a |the )?(?:\w+ ){0,2}team", r"lead(?:ing|s)? (?:a |the )?(?:\w+ )?team", r"team lead(?:er)?",
                   r"manag(?:ed|ing|e) (?:a |the )?team", r"supervis(?:ed|ing|e) (?:a |the )?(?:\w+ )?(?:team|staff)", r"line manag\w+"],
    "stakeholder management": [r"manag(?:ed|ing|e) stakeholders", r"stakeholder (?:engagement|relationships|liaison)"],
    "analytical": [r"analy[sz](?:ed|ing|e|is) (?:\w+ ){0,2}data", r"data analysis"],
    "organizational": [r"organi[sz]ational", r"well[- ]organi[sz]ed", r"organi[sz]ation skills",
                       # "kind, organised and calm", "keep the diary organised"; not "organised the event"
                       r"organi[sz]ed(?=\s*(?:[,.;)]|and\b|$))"],
    "prioritization": [r"prioriti[sz](?:ed|ing|e|ation)", r"balanc(?:ed|ing|e) (?:\w+ ){0,6}(?:deadlines|priorities|workloads?)"],
    "decision making": [r"decision[- ]making"],
    "cross-functional": [r"cross functional", r"multi[- ]disciplinary"],
    "results-driven": [r"results driven"],
    "time management": [r"manag(?:ed|ing|e) (?:my |own |their )?time", r"meet(?:ing)? (?:tight )?deadlines",
                        r"manag(?:ed|ing|e) (?:my|your|their) own (?:day|time|diary)"],
    "customer facing": [r"customer[- ]facing", r"front of house", r"public[- ]facing"],
    "communication": [r"communicat\w*", r"liais(?:e|ed|es|ing) with", r"difficult conversations"],
    "verbal communication": [r"(?:tele)?phone manner",
                             # "in person and by phone", not "Work location: In person"
                             r"(?:face[- ]to[- ]face|in person) (?:and|or) (?:by |over the |on the )?(?:tele)?phone",
                             r"(?:face[- ]to[- ]face|in person),? (?:and|or) in writing",
                             r"(?:by |over the |on the )?(?:tele)?phone (?:and|or) (?:face[- ]to[- ]face|in person)"],
    "written communication": [r"in writing", r"report writing", r"writ(?:e|es|ing|ten)? (?:\w+ ){0,5}reports"],
    "collaboration": [r"work(?:ed|ing|s)? closely with"],
    "networking": [r"network (?:segmentation|engineering|administration|configuration|design)",
                   r"configur(?:e|ed|ing) (?:\w+ ){0,3}(?:switches|routers)"],
    "data entry": [r"\d+ ?wpm", r"typing speed",
                   r"enter(?:ed|ing|s)? (?:\w+ ){0,4}(?:details|data|records|information) (?:onto|into|on)"],
    # NVQs were replaced by QCF and RQF diplomas at the same levels.
    "nvq": [r"(?:qcf|rqf) (?:level|diploma)", r"level [1-4] diploma in (?:(?!(?:from|at|with|via|through|in)\b)[\w&'-]+ ){0,3}(?!(?:from|at|with|via|through|in)\b)[\w&'-]+"],
}
_ALIAS_PATTERNS = {term: re.compile(r"(?<!\w)(?:" + "|".join(aliases) + r")(?!\w)", re.IGNORECASE)
                   for term, aliases in TERM_ALIASES.items()}


# Certifications whose names are also job titles or ordinary phrases
# ("DevOps Engineer", "Solutions Architect"). They count only next to a word
# that shows a qualification is meant (issue #29).
_TITLE_LIKE_CERTS = {
    "solutions architect", "devops engineer", "developer associate", "sysops administrator",
    "data analytics", "database specialty", "security specialty", "machine learning specialty",
    "advanced networking", "azure administrator", "azure solutions architect",
    "professional cloud architect", "associate cloud engineer", "professional data engineer",
}
_CERT_CUE = re.compile(r"\b(?:certif\w*|accredit\w*|credentials?|exams?|qualifications?)\b", re.IGNORECASE)
_CERT_LEVEL_AFTER = re.compile(r"\s*(?:[-–—(,]\s*)?(?:associate|professional|specialty)\b", re.IGNORECASE)
# Words that can sit before "AI" without making it an employer's name.
_AI_QUALIFIERS = {"generative", "gen", "conversational", "responsible", "applied", "agentic", "ethical",
                  "enterprise", "open", "using", "with", "of", "in", "and", "or", "for", "on", "the", "about"}


# Technical keywords that are also common English words.
# When extracting from JDs (strict mode), these need case-sensitive
# or compound-context matching to avoid false positives like
# "scalable" → "scala" or "rest of the team" → "rest".
_AMBIGUOUS_TECH = {
    "spark":    re.compile(r'\bSpark\b|(?i:\bapache spark\b)'),
    "react":    re.compile(r'\bReact(?:\.?js)?\b'),
    "scala":    re.compile(r'\bScala\b'),
    "express":  re.compile(r'\bExpress(?:\.?js)?\b'),
    "rest":     re.compile(r'\bREST(?:ful)?\b|\brest\s*api\b|\brest\s*endpoint'),
    "identity": re.compile(r'\bidentity\s+(?:management|provider|access|federation|platform|governance|service|verification)\b', re.IGNORECASE),
    "go":       re.compile(r'\bGo(?:lang)?\b(?!\s+to\b|\s+ahead\b|\s+through\b|\s+over\b|\s+back\b|\s+on\b|\s+for\b|\s+with\b|\s+beyond\b)|\bgolang\b', re.IGNORECASE),
    "r":        re.compile(r'(?:^|[\s,;(/])\bR\b(?=[\s,;)/]|$)(?!.*&\s*D)'),
    "rust":     re.compile(r'\bRust\b'),
    "ruby":     re.compile(r'\bRuby\b'),
    "swift":    re.compile(r'\bSwift\b'),
    "chef":     re.compile(r'\bChef\b'),
    "puppet":   re.compile(r'\bPuppet\b'),
    "helm":     re.compile(r'\bHelm\b'),
    "flask":    re.compile(r'\bFlask\b'),
    "lean":     re.compile(r'\blean\s+(?:methodology|agile|six|management|startup|approach)\b|\bLean\b', re.IGNORECASE),
    "sprint":   re.compile(r'\bsprint(?:s)?\s+(?:planning|review|retro|goal|backlog|cycle|velocity)\b|\bsprints\b', re.IGNORECASE),
}


def _strip_jd_boilerplate(text):
    """Remove EEO/legal boilerplate sections from job description text."""
    markers = [
        r'equal\s+(?:opportunity|employment)',
        r'we\s+are\s+(?:an?\s+)?(?:equal|committed\s+to\s+(?:diversity|equal))',
        r'(?:does\s+not|will\s+not)\s+discriminate',
        r'affirmative\s+action',
        r'reasonable\s+accommodation',
        r'applicants\s+are\s+considered\s+without\s+regard',
    ]
    for marker in markers:
        match = re.search(marker, text, re.IGNORECASE)
        if match:
            text = text[:match.start()]
            break
    return text


# A job ad that says a skill is not needed ("Jenkins is not required", "No
# Kubernetes experience needed") is not asking for it. The score, the "why"
# evidence, the job view and the advice all read the ad through
# _job_requirement_text, so they agree on what the job asks for. This is a
# word-pattern check, kept narrow on purpose: when the wording is unclear the
# term keeps counting, as it did before.
# Only hedging adverbs: "not only required" stresses the term, it does not waive it.
_NEGATION = (r"(?:\bnot|\bnever|n['’]t)\s+"
             r"(?:(?:necessarily|strictly|absolutely|essentially|currently|always|initially|immediately)\s+)?")
_WAIVED = r"(?:required|necessary|essential|mandatory|needed|requirement)\b(?!\s+to\b)"
# "Jenkins is not required": the term comes before. "required to work
# weekends" is a duty, not a skill, so it does not count.
_NOT_REQUIRED_AFTER = re.compile(_NEGATION + r"(?:be\s+)?(?:an?\s+)?" + _WAIVED, re.IGNORECASE)
# "You don't need Jenkins": the term comes after.
_NOT_NEEDED_BEFORE = re.compile(r"(?:\b(?:do|does|will|would)\s+not|\b(?:don|doesn|won|wouldn)['’]t)\s+need\s+"
                                r"(?:to\s+(?:have|know|hold)\s+)?", re.IGNORECASE)
# "No Jenkins experience required": the term sits in between, in a few words
# that are not a clause of their own ("No day is the same and ..." is not).
# A list of terms ("No Docker or Kubernetes experience required") may cross
# "and" or "or", but then without "is": "no dress code and SQL is needed"
# asks for SQL. Never a comma: "No agencies, Jenkins required" asks for Jenkins.
_NO_WORD = r"(?!(?:and|or|is|are|was|were|the|but|if|less|fewer|more|than|later|sooner|longer)\b)\w[\w+#./'’-]*"
_NO_TERM_REQUIRED = re.compile(
    r"\bno\s+(?:(?:" + _NO_WORD + r"\s+){1,4}?(?:is\s+|are\s+)?"
    r"|(?:" + _NO_WORD + r"(?:\s+(?:and|or)\s+|\s+)){1,8}?)"
    r"(?:required|necessary|needed)\b(?!\s+to\b)", re.IGNORECASE)
_TOKEN = re.compile(r"\w[\w+#./'’-]*|[^\w\s]")
_EDGE_MARKS = set(",;:()[]–—-")
_EDGE_WORDS = {"but", "however", "whereas", "while", "although", "though", "if", "unless", "because",
               "that", "which", "who", "we", "you", "they"}
_OBJECT_STOPS = _EDGE_WORDS | {"and", "or", "to", "for", "as", "in", "on", "at", "since", "when",
                                "just", "only", "instead", "rather"}
_SUBJECT_WORDS = 5
# "Docker (desirable, not essential)" is a softer ask, not a waiver.
_SOFTER_WORD = re.compile(r"(?:prefer\w*|desir\w*|advantag\w*|bonus|nice|optional|useful|helpful|beneficial|"
                          r"welcome\w*|valued)$", re.IGNORECASE)
# "Not required, but would be a bonus" still asks for the term, as a nice-to-have.
_SOFTER_AFTER = re.compile(
    r"\s*(?:,\s*)?(?:but|though|although|however)\s+(?:it\s+|this\s+|that\s+|they\s+)?"
    r"(?:(?:would|will|could|is|are)\s+(?:be\s+)?)?(?:an?\s+|very\s+|highly\s+|really\s+)?"
    r"(?:prefer\w*|desir\w*|advantag\w*|bonus|nice|plus|useful|helpful|beneficial|welcome\w*|valued)\b",
    re.IGNORECASE)


def _subject_start(sentence, end):
    """Where the few words before `end` that a "not required" is about begin.

    None when they call the term a softer ask ("desirable, not essential").
    """
    offset = max(0, end - 200)  # five words fit well inside; keeps long ads linear
    left = sentence[offset:end]
    copula = re.search(r"\b(?:is|are|was|were|be)\s*$", left, re.IGNORECASE)
    plural = bool(copula and copula.group(0).lower().strip() in ("are", "were"))
    tokens = list(_TOKEN.finditer(left[:copula.start()] if copula else left))
    start, words, crossed = offset + (copula.start() if copula else len(left)), 0, False
    for token in reversed(tokens):
        text = token.group(0)
        lowered = text.lower()
        if _SOFTER_WORD.match(text):
            return None
        if text in _EDGE_MARKS:
            if words:
                break
            continue  # "Jenkins (not required)", "Jenkins: not required"
        if lowered in _EDGE_WORDS or words >= _SUBJECT_WORDS:
            break
        if lowered in ("and", "or"):
            if not plural or crossed:
                break
            crossed = True  # "Jenkins and Ansible are not required"
        if text[0].isalnum() or text[0] == "_":
            words += 1
        start = offset + token.start()
    return start


def _object_end(sentence, start):
    """Where the few words after `start` that a "don't need" is about end."""
    end, words = start, 0
    for token in _TOKEN.finditer(sentence, start):
        if token.group(0) in _EDGE_MARKS or token.group(0).lower() in _OBJECT_STOPS or words >= _SUBJECT_WORDS:
            break
        words += 1
        # "you don't need Jenkins." keeps its full stop, so the sentence still ends.
        end = token.end() - len(token.group(0)) + len(token.group(0).rstrip(".!?"))
        if token.group(0)[-1] in ".!?":
            break
    return end


def _not_required_spans(sentence):
    """(start, end) stretches of one sentence that a "not required" is about."""
    spans = []
    for match in _NOT_REQUIRED_AFTER.finditer(sentence):
        if _SOFTER_AFTER.match(sentence, match.end()):
            continue
        if not sentence[:match.start()].strip(" \t-*•") and re.match(r"\s*[:–—-]", sentence[match.end():]):
            spans.append((match.start(), len(sentence)))  # "Not required: Jenkins, Docker"
            continue
        start = _subject_start(sentence, match.start())
        if start is not None:
            spans.append((start, match.end()))
    for match in _NOT_NEEDED_BEFORE.finditer(sentence):
        end = _object_end(sentence, match.end())
        if not _SOFTER_AFTER.match(sentence, end):
            spans.append((match.start(), end))
    for match in _NO_TERM_REQUIRED.finditer(sentence):
        if not _SOFTER_AFTER.match(sentence, match.end()):
            spans.append(match.span())
    return spans


def _sentence_bounds(text):
    """(start, end) of each sentence, split as _JD_SENTENCE_SPLIT splits."""
    bounds, cursor = [], 0
    for separator in _JD_SENTENCE_SPLIT.finditer(text):
        bounds.append((cursor, separator.start()))
        cursor = separator.end()
    bounds.append((cursor, len(text)))
    return bounds


def _job_requirement_text(text):
    """The job ad as the matcher reads it: boilerplate cut, "not required" blanked.

    The few words a "not required", "not necessary" or "don't need" is about
    are replaced with spaces of the same length, so positions still line up
    with the ad for the job view and the advice quotes. Only those words go
    ("Python is essential but Jenkins is not required" keeps Python), and
    "not required, but a bonus" is left alone.
    """
    text = _strip_jd_boilerplate(text)
    blank = [(start + offset, end + offset)
             for offset, stop in _sentence_bounds(text)
             for start, end in _not_required_spans(text[offset:stop])]
    if not blank:
        return text
    chars = list(text)
    for start, end in blank:
        chars[start:end] = " " * (end - start)
    return "".join(chars)


# Job ad sections. A term the ad only names when describing the employer, the
# perks or how to apply ("send your CV to our recruitment team", "progression
# to team leader") is not something the job asks for. A term named only under
# "Desirable" is asked for, but less firmly than an essential one.
_COMPANY_HEADING = re.compile(
    r"about (?:us|the (?:company|business|organisation|organization|trust|practice|employer))|"
    r"who we are|what we (?:can )?offer|what you(?:['’]ll| will) get|what['’]?s in it for you|"
    r"(?:the |our )?benefits|perks|why (?:join|work)\b.*|our (?:offer|story|values|culture|company)|"
    r"how to apply|to apply|the package|(?:salary|pay|rewards?) (?:and|&) benefits|rewards?")
_ABOUT_HEADING = re.compile(r"\s*(?:(?:#+|\*\*|__)\s*)?(?:about\b|who we are)", re.IGNORECASE)
_ABOUT_EMPLOYER = re.compile(r"About [A-Z][\w&'’ -]*")  # "About Halden Logistics"
_DESIRABLE_HEADING = re.compile(
    r"(?:\w+ )?(?:desirable|nice[ -]to[ -]haves?|bonus points?|preferred)(?: \w+){0,2}"
    r"(?:,? but not (?:required|essential|necessary|mandatory))?|"
    r"it would be (?:a )?(?:plus|great|nice|good) (?:if|to have)(?: \w+){0,3}|"
    r"(?:also )?(?:helpful|advantageous|beneficial)(?:,? but not (?:required|essential|necessary|mandatory))?")
_ROLE_HEADING = re.compile(
    r"(?:(?:key|main|your|the|essential|required|minimum|core) )?"
    r"(?:responsibilities|duties|requirements|role|skills|experience|qualifications|criteria)"
    r"(?: (?:and|&) (?:responsibilities|duties|requirements|skills|experience|qualifications|knowledge|attributes))?|"
    r"essential|about (?:you|the role|the job|this role|the team)|"
    r"what you(?:['’]ll| will) (?:do|be doing|bring|need)|who you are|you will|you(?:['’]ll| will) need|"
    r"person specification|the ideal candidate|what we(?:['’]re| are) looking for|what we need(?: from you)?|"
    r"must[ -]haves?|role overview|the job|(?:your|the|candidate) profile")
# Before the first heading, only lines that talk about the employer count as
# company text ("Halden is a leading freight firm"); "We use Python and
# Django" is about the job.
_EMPLOYER_INTRO = re.compile(
    r"\b(?:we are|we['’]re|founded|established in|award[- ]winning|leading|family[- ](?:run|owned)|"
    r"our (?:mission|clients?|customers|company|business|story|values|people)|we have been|"
    r"is (?:a|an|the|one of)\b|are (?:a|an|the|one of)\b|employs?\b|operat(?:e|es|ing) (?:in|across|from)|"
    r"(?:recruitment|staffing) (?:agency|partner)|on behalf of (?:our|a) client)", re.IGNORECASE)
_APPLY_LINE = re.compile(r"\s*(?:to apply|how to apply|apply (?:now|today|online|by|with|through|via)|"
                         r"send (?:your|us your|a) cv)\b", re.IGNORECASE)


def _heading_text(line):
    """A line without its heading marks: "## Skills:" and "**Skills**" are "Skills"."""
    text = re.sub(r"^\s*(?:#+|\*\*|__)\s*", "", line)
    # The lookbehind starts at the first mark only, so a long run of spaces or
    # marks is read once, not once from each character in it.
    return re.sub(r"(?<![\s:*#_])[\s:*#_]+$", "", text).strip()


def _heading_kind(line):
    """"company", "desirable" or "role" for a heading line; None for any other line."""
    text = _heading_text(line)
    if not text or len(text) > 60 or text[0] in "-•*–" or text[-1] in ".!?" or len(text.split()) > 8:
        return None
    lower = text.lower()
    if _DESIRABLE_HEADING.fullmatch(lower):
        return "desirable"
    if _ROLE_HEADING.fullmatch(lower):
        return "role"
    if _COMPANY_HEADING.fullmatch(lower) or _ABOUT_EMPLOYER.fullmatch(text):
        return "company"
    return None


# A heading about the job's tools ("Our tech stack", "**Tools:**") ends an
# "About us" section. Plain short lines (a company name, a perk) do not.
_JOB_TOPIC_HEADING = re.compile(
    r"(?:(?:our|the|your) )?(?:tech(?:nology)?|tools?|stack|platforms?|environment|toolkit)\b(?: \w+){0,3}"
    r"|(?:(?:our|the) )?(?:tech|technology|tools?) (?:stack|we use|you(?:['’]ll| will) use)(?: \w+){0,2}"
    r"|(?:our|the) (?:\w+ )?stack", re.IGNORECASE)


def _looks_like_job_topic_heading(line):
    text = _heading_text(line)
    return bool(text) and len(text.split()) <= 6 and bool(_JOB_TOPIC_HEADING.fullmatch(text))


def _job_section_kinds(text):
    """(start, end, kind) for each part of a job ad that is not a plain requirement.

    kind is "company" (who the employer is, the perks, how to apply) or
    "desirable". The paragraphs between the title and the first heading are
    about the employer when the ad goes on to set out its requirements under
    headings. Plain ads without such headings are left alone.
    """
    lines, position = [], 0
    for line in text.splitlines(keepends=True):
        lines.append((position, position + len(line), line))
        position += len(line)
    kinds = [_heading_kind(line) for _, _, line in lines]
    if "role" not in kinds and "desirable" not in kinds:
        return [(start, end, "company") for (start, end, line), kind in zip(lines, kinds)
                if kind is None and _APPLY_LINE.match(line)]
    sections, current, seen_heading, about_section = [], "company", False, False
    for index, ((start, end, line), kind) in enumerate(zip(lines, kinds)):
        if kind:
            current, seen_heading = kind, True
            about_section = kind == "company" and bool(_ABOUT_HEADING.match(line))
            continue
        if about_section and current == "company" and _looks_like_job_topic_heading(line):
            # "About us" then "Our tech stack": what follows is about the job again.
            current, about_section = "role", False
            continue
        if not seen_heading and (index == 0 or not _EMPLOYER_INTRO.search(line)):
            continue  # the job title, or a line about the job itself
        if _APPLY_LINE.match(line):
            sections.append((start, end, "company"))
        elif current != "role":
            sections.append((start, end, current))
    return sections


def _section_of(span, sections):
    for start, end, kind in sections:
        if start <= span[0] < end:
            return kind
    return "role"


ACTION_VERBS = {
    "led", "managed", "developed", "designed", "implemented", "built",
    "created", "launched", "delivered", "improved", "optimized", "reduced",
    "increased", "automated", "migrated", "deployed", "architected",
    "configured", "established", "spearheaded", "orchestrated", "streamlined",
    "transformed", "mentored", "coordinated", "analyzed", "evaluated",
    "resolved", "maintained", "supported", "collaborated", "contributed",
}


def extract_keywords_from_text(text, *, strict=False):
    """
    Extract all identifiable keywords from a piece of text.
    Returns a dict categorized by type.

    Args:
        strict: When True (use for JD text), applies stricter matching:
                - Strips EEO/legal boilerplate before extraction
                - Leaves out terms the ad says are not required, not
                  necessary or not needed (_job_requirement_text)
                - Disables stem matching for technical skills
                - Uses case-sensitive/context patterns for ambiguous keywords
                - Drops a term that only appears inside a longer one
                  ("testing" in "penetration testing")
                This prevents false positives like "scalable" → "scala" or
                "rest of the team" → "rest".
    """
    return _extract(text, strict=strict)[0]


# Terms that are everyday words in lower case, so they count only as written
# ("SAFe", not "safe"; "SEND", not "send"), on the CV and in the job.
_CASE_SENSITIVE_TERMS = {
    "safe": re.compile(r"\bSAFe\b|(?i:\bscaled agile(?: framework)?\b)"),
    "send": re.compile(r"\bSEND?\b|(?i:\bspecial educational needs\b)"),
    "sage": re.compile(r"\bSage\b"),
    "sap": re.compile(r"\bSAP\b"),
    "core data": re.compile(r"\bCore Data\b"),
    # Go the language, not "go" the verb: "Golang", or "Go" written next to
    # other languages or as a programming skill ("Python, Go", "Go services").
    "go": re.compile(r"(?i:\bgolang\b)|\bGo\b(?=\s*(?:[,/)]|and\b|or\b|developer|engineer|programming|language|"
                     r"code|coding|services|microservices|modules|routines|backend))|(?<=[,/(] )Go\b|(?<=[,/(])Go\b|"
                     r"(?<=and )Go\b|(?<=or )Go\b|(?<=in )Go\b(?=\s*[,.;)\n])"),
    # Chef the configuration tool only next to its peers, not "Chef de Partie".
    "chef": re.compile(r"\bChef\b(?=[^.\n]{0,60}\b(?:Puppet|Ansible|Salt|SaltStack|Terraform|cookbooks?|"
                       r"configuration management)\b)|(?<=Puppet, )Chef\b|(?<=Puppet or )Chef\b|(?<=Puppet and )Chef\b|"
                       r"(?<=Ansible, )Chef\b|(?<=Ansible or )Chef\b|(?<=Ansible and )Chef\b|(?<=Puppet/)Chef\b|"
                       r"(?<=Ansible/)Chef\b|(?i:\bchef infra\b)"),
    "bicep": re.compile(r"\bBicep\b"),
    "cis": re.compile(r"\bCIS\b|(?i:\bconstruction industry scheme\b)"),
    "eal": re.compile(r"\bEAL\b|(?i:\benglish as an additional language\b)"),
    "crest": re.compile(r"\bCREST\b"),
    # ECS is also the electricians' ECS card, not only AWS's container service.
    "ecs": re.compile(r"(?<!JIB )(?<!JIB/)\bECS\b(?!\s+(?i:card|gold|black|scheme)\b)(?!\s*(?:/|or|and|&)\s*(?i:cscs)\b)|(?i:\b(?:amazon|aws) ecs\b|\belastic container service\b)"),
    "excel": re.compile(r"\bExcel\b(?!\s+(?:at|in)\b)|(?i:\b(?:microsoft|ms) excel\b|\bexcel spreadsheets?\b)"),
}
# Aliases that count only as written: "ML", not "500 ml".
_CASED_ALIASES = {"machine learning": re.compile(r"\bML\b")}
# "REST APIs" asks for one thing, not REST and APIs separately.
_COMPOUND_COVERS = {"apis": re.compile(r"(?:\brest(?:ful)?|\bgraphql)\s+apis?\b", re.IGNORECASE)}

_VOCABULARY = (("technical_skills", TECHNICAL_SKILLS), ("soft_skills", SOFT_SKILLS),
               ("certifications", CERTIFICATIONS))


@functools.lru_cache(maxsize=None)
def _list_item_pattern(term):
    """On a CV, "Languages: Go", "Tools: Chef" or "EXCEL, SAGE 50" list the
    term itself: written in title or capital case as a whole list item."""
    forms = "|".join(re.escape(form) for form in {term.title(), term.upper()})
    return re.compile(r"(?:^|(?<=[:,/(|•·;])|(?<=[:,/(|•·;] ))(" + forms + r")(?:\s+\d+)?(?=\s*(?:[,;/)|\n]|$))",
                      re.MULTILINE)


def _term_spans(term, category, lower, original, *, strict):
    """Where `term` appears, as (start, end, how, matched text).

    how is "same words", "word form" or "other wording". Case-sensitive
    patterns read `original`; the rest read `lower`. In the job description
    (strict) both are the same text; on a CV `lower` has denied skills blanked.
    """
    spans = []
    if term in _CASE_SENSITIVE_TERMS:
        spans = [(m.start(), m.end(), "same words", m.group(0)) for m in _CASE_SENSITIVE_TERMS[term].finditer(original)]
        if not strict:
            known = {span[0] for span in spans}
            spans += [(m.start(1), m.end(1), "same words", m.group(1)) for m in _list_item_pattern(term).finditer(original)
                      if m.start(1) not in known]
    elif strict and category == "technical_skills" and term in _AMBIGUOUS_TECH:
        spans = [(m.start(), m.end(), "same words", m.group(0)) for m in _AMBIGUOUS_TECH[term].finditer(original)]
    else:
        for index, pattern in enumerate(_compiled_patterns(term, category != "technical_skills")):
            spans = [(m.start(), m.end(), "same words" if index == 0 else "word form", m.group(0))
                     for m in pattern.finditer(lower)]
            if spans:
                break
    if term in _ALIAS_PATTERNS and term not in _CASE_SENSITIVE_TERMS:
        spans += [(m.start(), m.end(), "other wording", m.group(0)) for m in _ALIAS_PATTERNS[term].finditer(lower)]
    if term in _CASED_ALIASES:
        spans += [(m.start(), m.end(), "other wording", m.group(0)) for m in _CASED_ALIASES[term].finditer(original)]
    if strict and term == "ai":
        spans = [span for span in spans if not _employer_name_ai(original, span[0])]
    if term in _TITLE_LIKE_CERTS:
        spans = [span for span in spans if _has_cert_cue(lower, span)]
    return spans


@functools.lru_cache(maxsize=None)
def _compiled_patterns(term, use_stemming):
    """_keyword_patterns compiled once: the vocabulary is larger than re's own cache."""
    return tuple(re.compile(pattern, re.IGNORECASE) for pattern in _keyword_patterns(term, use_stemming=use_stemming))


def _employer_name_ai(text, start):
    """True for "Halden AI is hiring" or "join Halden AI": a company name, not a skill."""
    before = re.search(r"([A-Za-z]+)\s+$", text[max(0, start - 40):start])
    if not before or not before.group(1)[0].isupper() or before.group(1).lower() in _AI_QUALIFIERS:
        return False
    after = text[start + 2:start + 20]
    lead = text[max(0, start - len(before.group(0)) - 12):start - len(before.group(0))]
    return bool(re.match(r"(?:['’]s\b|,?\s+(?:is|are|was|has|have|builds|helps|we)\b)", after) or
                re.search(r"\b(?:at|join|about|with)\s*$", lead, re.IGNORECASE))


def _has_cert_cue(text, span):
    """A title-like certification is a qualification only with a certification word nearby."""
    line_start = max(text.rfind("\n", 0, span[0]), max(text.rfind(m, 0, span[0]) for m in (". ", "; "))) + 1
    line_end = min([index for index in (text.find("\n", span[1]), text.find(". ", span[1])) if index != -1]
                   or [len(text)])
    return bool(_CERT_CUE.search(text[line_start:line_end]) or _CERT_LEVEL_AFTER.match(text, span[1]))


def _lower_in_step(text):
    """text.lower(), but one character for one: "İ" lower-cases to two
    characters, which would shift every position after it."""
    lower = text.lower()
    if len(lower) != len(text):
        lower = "".join(c.lower() if len(c.lower()) == 1 else c for c in text)
    return lower


def _extract(text, *, strict=False):
    """Keywords found in `text`, plus how and where each was found.

    Returns (found, evidence). found is the dict extract_keywords_from_text
    returns. evidence maps (category, term) to {"how", "text"}: the first
    wording that counted, preferring the term's own words.
    """
    if strict:
        # Headings such as "Helpful but not essential" are read as written.
        as_written = _strip_jd_boilerplate(text)
        text = _job_requirement_text(text)
    original = text  # case kept for case-sensitive terms
    lower = _lower_in_step(text)
    if not strict:
        lower = _positive_evidence(lower)
        if len(original) == len(lower):
            # Blank the same denied stretches in the cased copy, so "no
            # experience with Sage 50" does not count for case-sensitive terms.
            original = "".join(" " if low == " " and not orig.isspace() else orig
                               for orig, low in zip(original, lower))

    found = {
        "technical_skills": set(),
        "soft_skills": set(),
        "certifications": set(),
        "education": set(),
        "action_verbs": set(),
    }
    evidence, all_spans = {}, {}
    for category, vocabulary in _VOCABULARY:
        for term in vocabulary:
            spans = _term_spans(term, category, lower, original, strict=strict)
            if spans:
                found[category].add(term)
                all_spans[(category, term)] = spans
                start, end, how, wording = min(spans, key=lambda span: (span[2] != "same words", span[0]))
                if len(original) == len(lower):
                    wording = original[start:end]  # as the person wrote it
                evidence[(category, term)] = {"how": how, "text": wording.strip()}

    if strict:
        for key in _covered_terms(all_spans, lower):
            found[key[0]].discard(key[1])
            evidence.pop(key, None)
            all_spans.pop(key, None)
        sections = _job_section_kinds(as_written)
        found["desirable"] = set()
        for key, spans in all_spans.items():
            kinds = {_section_of(span, sections) for span in spans}
            if kinds == {"company"}:
                found[key[0]].discard(key[1])
                evidence.pop(key, None)
            elif "role" not in kinds:
                found["desirable"].add(key[1])

    for edu in EDUCATION_KEYWORDS:
        if _education_in_text(edu, lower, strict=strict):
            found["education"].add(edu)
            if strict:
                kinds = {_section_of(span, sections) for span in _job_education_spans(edu, lower)}
                if kinds == {"company"}:
                    found["education"].discard(edu)
                elif kinds and "role" not in kinds:
                    found["desirable"].add(edu)
    if strict:
        found["education_alternatives"] = _field_alternatives(lower)
        found["certification_alternatives"] = _certification_alternatives(
            lower, [(start, end, term) for (category, term), spans in all_spans.items()
                    if category == "certifications" and term in found[category] for start, end, *_ in spans])

    for verb in ACTION_VERBS:
        if _keyword_in_text(verb, lower):
            found["action_verbs"].add(verb)

    return found, evidence


def _covered_terms(all_spans, text):
    """Job terms that only ever appear inside a longer recognised term.

    "testing" inside "penetration testing", "AWS" inside "AWS Certified ...",
    and an alias that reads the same words as a term named outright ("CI/CD"
    is ci/cd, not also continuous integration and continuous delivery).
    """
    flat = [(start, end, how, key) for key, spans in all_spans.items() for start, end, how, _ in spans]
    covered = []
    for key, spans in all_spans.items():
        compound = [m.span() for m in _COMPOUND_COVERS[key[1]].finditer(text)] if key[1] in _COMPOUND_COVERS else []

        def inside(span):
            start, end, how, _ = span
            if any(c_start <= start and end <= c_end for c_start, c_end in compound):
                return True
            return any(other != key and o_start <= start and end <= o_end and
                       ((o_end - o_start) > (end - start) or (how == "other wording" and o_how != "other wording"))
                       for o_start, o_end, o_how, other in flat)
        if all(inside(span) for span in spans):
            covered.append(key)
    return covered


def _keyword_in_text(keyword, text, *, use_stemming=True):
    """Check if a keyword exists in text using word boundary matching.
    Also checks common variations (e.g., collaborate/collaboration/collaborated).

    Args:
        use_stemming: When False, skip stem variation matching.  Disabled for
                      technical skills where stems cause false positives
                      (e.g., "scala" stem "scal" matching "scalable").
    """
    return any(pattern.search(text) for pattern in _compiled_patterns(keyword, use_stemming))


def _keyword_patterns(keyword, *, use_stemming=True):
    """Regex patterns that count as evidence of a keyword, strongest first.

    Shared by matching and by locate_job_terms so the highlighted job text
    can never disagree with the keyword lists.
    """
    # Word boundaries that also work for names such as c++ and node.js
    patterns = [r'(?<!\w)' + re.escape(keyword) + r'(?!\w)']
    if use_stemming:
        # Stem variations for common word forms, e.g. "collaboration"
        # matches "collaborate", "collaborated", "collaborating"
        # Only the last word takes another form, and only when at least four
        # letters of it are left: "first aid" must not become "first a..."
        # and match "first paid role".
        head, _, last = keyword.rpartition(' ')
        stem = last.rstrip('esiond').rstrip('at').rstrip('ing')
        if len(stem) >= 4:
            patterns.append(r'\b' + re.escape((head + ' ' if head else '') + stem) + r'\w*\b')
    return patterns


def _education_in_text(term, text, *, strict=False):
    """Check for an education term without stemming.

    Stemming turned "engineering" into "engineer", so every Engineer job title
    read as an engineering degree. Only the term itself or its plural counts.
    A field of study also needs a degree word nearby: in the same sentence of
    a job description (strict), or within a few lines on a CV.
    """
    pattern = _education_pattern(term)
    if not strict and term in _CV_SHORT_DEGREE and _cv_short_degree(term, text):
        return True
    if term not in EDUCATION_FIELDS:
        return bool(pattern.search(text))
    if strict:
        return bool(_job_education_spans(term, text))
    lines = text.split('\n')
    for index, line in enumerate(lines):
        if pattern.search(line):
            nearby = '\n'.join(lines[max(0, index - _CV_EDUCATION_LINES):index + _CV_EDUCATION_LINES + 1])
            if _has_degree_cue(nearby) or _CV_EDUCATION_CUE.search(nearby):
                return True
    return False


def _cv_short_degree(term, text):
    """A CV line that starts "MS <subject>" or "BA, <subject>" near an education cue."""
    lines = text.split('\n')
    for index, line in enumerate(lines):
        if _CV_SHORT_DEGREE[term].match(line):
            nearby = '\n'.join(lines[max(0, index - _CV_EDUCATION_LINES):index + _CV_EDUCATION_LINES + 1])
            if _CV_EDUCATION_CUE.search(nearby):
                return True
    return False


def _job_education_spans(term, text):
    """Where an education term counts in a job description, as (start, end).

    A field of study counts only in a sentence that also has a degree word.
    Shared by extraction and locate_job_terms, so the job view marks exactly
    the mentions that put the term in the keyword lists.
    """
    pattern = _education_pattern(term)
    if term not in EDUCATION_FIELDS:
        return [match.span() for match in pattern.finditer(text)]
    spans, start = [], 0
    for separator in list(_JD_SENTENCE_SPLIT.finditer(text)) + [None]:
        end = separator.start() if separator else len(text)
        sentence = text[start:end]
        if _has_degree_cue(sentence):
            spans.extend((start + m.start(), start + m.end()) for m in pattern.finditer(sentence))
        if separator:
            start = separator.end()
    return spans


def _field_alternatives(text):
    """Groups of fields, or of degree levels, a job offers as a choice, as frozensets.

    A choice repeated in several sentences ("BS in X or Y ... MS in X or Y")
    and choices that share a term are merged, so each term is in at most one
    group and calculate_match counts each choice once.
    """
    merged = []
    for group in (_alternatives(text, EDUCATION_FIELDS, _FIELD_JOIN) +
                  _alternatives(text, EDUCATION_LEVELS, _LEVEL_JOIN)):
        group = set(group)
        for other in [other for other in merged if other & group]:
            group |= other
            merged.remove(other)
        merged.append(group)
    return [frozenset(group) for group in merged]


def _alternatives(text, terms, join):
    spans = sorted((start, end, term) for term in terms
                   for start, end in _job_education_spans(term, text))
    groups, run, has_or = [], [], False

    def close():
        fields = {field for _, _, field in run}
        if len(fields) > 1 and (has_or or _RELATED_FIELD.match(text, run[-1][1])):
            groups.append(frozenset(fields))

    for span in spans:
        joiner = text[run[-1][1]:span[0]] if run else ''
        if run and span[0] >= run[-1][1] and join.fullmatch(joiner):
            has_or = has_or or bool(re.search(r'\bor\b|/', joiner))
            run.append(span)
            continue
        if run:
            close()
        run, has_or = [span], False
    if run:
        close()
    return groups


# "CIMA, ACCA or ACA", "PSM I or CSM", "IOSH/NEBOSH": one of them is enough.
_CERT_JOIN = re.compile(r"(?:\s*(?:[-–]\s*)?(?:\w{1,3}|associate|professional|practitioner|foundation|administrator))?"
                        r"\s*(?:\)\s*)?(?:,\s*(?:or\s+)?|or\s+|/\s*)", re.IGNORECASE)
# "AWS Certified Solutions Architect", "Certified Kubernetes Administrator (CKA)": one certification.
_CERT_SAME = re.compile(r"\s*(?:[-–]\s*)?(?:(?:administrator|associate|professional|developer)\s*)?(?:\(\s*)?", re.IGNORECASE)
_CERT_OR_AFTER = re.compile(r"(?:\s+\w{1,3})?\s*(?:,\s*)?(?:or|/)\s*\w", re.IGNORECASE)


def _certification_alternatives(text, spans):
    """Groups of certifications a job ad offers as a choice, as frozensets."""
    groups, run = [], []

    def close():
        terms = {term for _, _, joined in run for term in joined.split("\0")}
        joiners = [text[a[1]:b[0]] for a, b in zip(run, run[1:])]
        same = any("\0" in joined for _, _, joined in run)
        if len(terms) > 1 and (same or any(re.search(r"\bor\b|/", j, re.I) for j in joiners) or
                               _CERT_OR_AFTER.match(text, run[-1][1])):
            for other in [g for g in groups if g & terms]:
                terms |= other
                groups.remove(other)
            groups.append(frozenset(terms))

    for span in sorted(spans):
        if run and span[0] >= run[-1][1] and _CERT_SAME.fullmatch(text[run[-1][1]:span[0]]):
            run[-1] = (run[-1][0], max(run[-1][1], span[1]), run[-1][2] + "\0" + span[2])
            continue
        if run and span[0] >= run[-1][1] and _CERT_JOIN.fullmatch(text[run[-1][1]:span[0]]):
            run.append(span)
            continue
        if run:
            close()
        run = [span]
    if run:
        close()
    return groups


def _education_pattern(term):
    special = {"bachelor": _BACHELOR_DEGREE, "master": _MASTER_DEGREE, "degree": _DEGREE_WORD,
               "doctorate": _DOCTORATE}
    if term in special:
        return special[term]
    return re.compile(r'(?<!\w)' + re.escape(term) + r's?(?!\w)', re.IGNORECASE)


def _has_degree_cue(text):
    return any(pattern.search(text) for pattern in
               (_DEGREE_CUE, _BACHELOR_DEGREE, _MASTER_DEGREE, _DEGREE_WORD, _DOCTORATE))


def _expand_education(keywords):
    """Expand education keywords with equivalences.
    E.g., if 'bachelor' is in the set, also add 'bsc', 'b.s.', 'b.a.' so
    that a resume with 'bsc' matches a JD requiring 'bachelor'."""
    expanded = set(keywords)
    for group in EDUCATION_EQUIVALENCES:
        if expanded & group:  # any overlap
            expanded |= group
    return expanded


# How much a term listed only under "Desirable" counts against an essential one.
DESIRABLE_WEIGHT = 0.75
SMALL_CATEGORY_TERMS = 3


def calculate_match(resume_keywords, job_keywords):
    """
    Calculate match percentage between resume and job description keywords.
    Uses a custom heuristic weighted scoring system:
    - Matching core/popular skills counts more than niche ones
    - Having a good spread across categories boosts the score
    - The score is calibrated so a typical good-fit candidate lands 60-80%

    Returns a detailed breakdown of matches and gaps.
    """
    results = {
        "overall_score": 0,
        "category_scores": {},
        "matched_keywords": {},
        "missing_keywords": {},
        "extra_keywords": {},
    }

    total_job_keywords = 0
    total_matched = 0
    desirable = job_keywords.get("desirable", set())
    asked_weight = {}  # how many terms each category asks for, desirable ones counted at their weight

    # Weight categories differently (technical skills matter most for ATS)
    weights = {
        "technical_skills": 0.40,
        "soft_skills": 0.15,
        "certifications": 0.20,
        "education": 0.10,
        "action_verbs": 0.0,
    }

    for category in ["technical_skills", "soft_skills", "certifications", "education", "action_verbs"]:
        job_set = job_keywords.get(category, set())
        resume_set = resume_keywords.get(category, set())

        # Education: expand both sets with equivalences so "bsc" matches "bachelor".
        # Keep originals for display; use expanded sets for scoring.
        if category == "education":
            original_job_edu = set(job_set)
            original_resume_edu = set(resume_set)
            # One field from an "X or Y" list meets the requirement, so the
            # other fields in that list are no longer asked for.
            resume_edu_expanded = _expand_education(original_resume_edu)
            for group in job_keywords.get("education_alternatives", []):
                met = group & resume_edu_expanded
                if met:
                    # One option meets the choice: keep it, preferring what the
                    # CV names itself, and drop the rest so it counts once.
                    keep = min(met & original_resume_edu or met)
                    original_job_edu -= group - {keep}
            job_set = set(original_job_edu)
            job_set = _expand_education(job_set)
            resume_set = _expand_education(resume_set)

        # Action verbs are special: we check if the RESUME uses strong verbs,
        # not whether the JD mentions them (JDs don't use action verbs).
        if category == "action_verbs":
            verb_count = len(resume_set)
            if verb_count >= 8:
                category_score = 100
            elif verb_count >= 5:
                category_score = 80
            elif verb_count >= 3:
                category_score = 60
            elif verb_count >= 1:
                category_score = 40
            else:
                category_score = 10

            results["category_scores"][category] = {
                "score": round(category_score, 1),
                "matched": verb_count,
                "total": max(verb_count, 8),  # Target: at least 8 action verbs
                "weight": weights[category],
            }
            results["matched_keywords"][category] = sorted(resume_set)
            results["missing_keywords"][category] = []
            results["extra_keywords"][category] = []
            continue

        if not job_set:
            results["category_scores"][category] = {
                "score": 100,
                "matched": 0,
                "total": 0,
                "weight": weights[category],
            }
            continue

        # A choice of certifications ("CIMA, ACCA or ACA") or one certification
        # named in several recognised parts ("AWS Certified Solutions Architect")
        # is one requirement. When the CV meets it, the other options are no
        # longer asked for.
        units = []
        if category == "certifications":
            for group in job_keywords.get("certification_alternatives", []):
                met = group & resume_set
                if met:
                    job_set = job_set - (group - met)
                elif len(group & job_set) > 1:
                    units.append(group & job_set)

        matched = job_set & resume_set
        missing = job_set - resume_set
        extra = resume_set - job_set

        # A term the ad lists only as desirable counts for less than an essential one.
        def term_weight(term):
            return DESIRABLE_WEIGHT if term in desirable else 1

        def weight(terms):
            terms = set(terms)
            total = 0
            for unit in units:
                if unit & terms:
                    total += max(term_weight(term) for term in unit & terms)
                    terms -= unit
            return total + sum(term_weight(term) for term in terms)
        raw_ratio = weight(matched) / weight(job_set)
        asked_weight[category] = weight(job_set)

        # Use a curved scoring formula for technical skills
        # This prevents the score from being too punishing when job descriptions
        # list 30+ specific technologies (nobody knows them all)
        if category == "technical_skills" and len(job_set) > 8:
            category_score = min(100, (raw_ratio ** 0.7) * 100)
        else:
            category_score = raw_ratio * 100

        results["category_scores"][category] = {
            "score": round(category_score, 1),
            "matched": len(matched),
            "total": len(job_set),
            "weight": weights[category],
        }

        # For education, display only the original terms and fix score counts
        if category == "education":
            edu_matched_display = sorted(
                original_job_edu - (original_job_edu - _expand_education(original_resume_edu)))
            edu_missing_display = sorted(
                original_job_edu - _expand_education(original_resume_edu))
            results["matched_keywords"][category] = edu_matched_display
            results["missing_keywords"][category] = edu_missing_display
            results["extra_keywords"][category] = sorted(
                original_resume_edu - _expand_education(original_job_edu))
            # Fix score to use original JD term count, not expanded
            # Fields offered as a choice ask for one subject, not each of them.
            orig_total = len(original_job_edu) - sum(
                len(group & original_job_edu) - 1
                for group in job_keywords.get("education_alternatives", [])
                if len(group & original_job_edu) > 1)
            orig_matched = len(edu_matched_display)
            # Missing qualifications the ad only lists as desirable count for less.
            share = (sum(DESIRABLE_WEIGHT if term in desirable else 1 for term in edu_missing_display) /
                     len(edu_missing_display)) if edu_missing_display else 1
            asked = orig_matched + (orig_total - orig_matched) * share
            category_score = (orig_matched / asked * 100) if asked else 100
            asked_weight[category] = asked
            results["category_scores"][category] = {
                "score": round(category_score, 1),
                "matched": orig_matched,
                "total": orig_total,
                "weight": weights[category],
            }
        else:
            results["matched_keywords"][category] = sorted(matched)
            results["missing_keywords"][category] = sorted(missing)
            results["extra_keywords"][category] = sorted(extra)

        total_job_keywords += results["category_scores"][category]["total"]
        total_matched += results["category_scores"][category]["matched"]

    # Calculate weighted overall score
    weighted_score = 0
    total_weight = 0

    for category, data in results["category_scores"].items():
        if data["total"] > 0:
            # A category the ad names only one or two terms in counts for less,
            # so one missing certificate cannot outweigh ten matched skills.
            weight = data["weight"] * min(1, asked_weight.get(category, data["total"]) / SMALL_CATEGORY_TERMS)
            weighted_score += data["score"] * weight
            total_weight += weight

    if total_weight > 0:
        results["overall_score"] = round(weighted_score / total_weight, 1)
    else:
        results["overall_score"] = 0

    # Simple match ratio (unweighted) for reference
    results["simple_match_ratio"] = round(
        (total_matched / total_job_keywords * 100) if total_job_keywords > 0 else 0, 1
    )
    results["total_job_keywords"] = total_job_keywords
    results["total_matched"] = total_matched
    results["total_missing"] = total_job_keywords - total_matched

    substantive_count = sum(len(job_keywords.get(category, ())) for category in
                            ("technical_skills", "soft_skills", "certifications", "education"))
    # Soft skills appear in almost every ad, so on their own they say little
    # about the job (issue #30): an estimate also needs two skills, tools,
    # qualifications or registrations.
    hard_count = sum(len(job_keywords.get(category, ())) for category in
                     ("technical_skills", "certifications", "education"))
    # A choice of certifications ("CIMA, ACCA or ACA") asks for one, so it counts once.
    choice_extra = sum(len(group) - 1 for group in job_keywords.get("certification_alternatives", ()))
    hard_count -= choice_extra
    substantive_count -= choice_extra
    results["score_status"] = "estimated"
    results["score_explanation"] = (
        "A keyword match estimate, not an employer ATS score or hiring prediction. "
        "Action verbs are shown for information and don't count towards it."
    )
    if substantive_count < 3 or hard_count < 2:
        results["overall_score"] = None
        results["score_status"] = "insufficient_evidence"
        results["score_explanation"] = (
            "Too few of this job's skills, tools or qualifications were recognised "
            "to estimate this match reliably."
        )
    return results


_IN_PROGRESS_CUE = re.compile(r"\b(?:in progress|due to (?:finish|complete|end)|expected (?:in )?(?:\w+ )?\d{4}|"
                              r"due (?:in )?(?:\w+ )?\d{4})\b", re.IGNORECASE)


@functools.lru_cache(maxsize=None)
def _whole_word(pattern):
    """`pattern`, matching only where the word ends."""
    return re.compile(r'(?:' + pattern + r')(?!\w)', re.I)


@functools.lru_cache(maxsize=4096)
def _exactly_long(pattern, length):
    """`pattern`, matching only when it takes exactly `length` characters."""
    return re.compile(r'(?:' + pattern + r')(?!\w)(?<=\A[\s\S]{' + str(length) + r'})', re.I)


# How a CV says, after naming a skill, that the person does not have it:
# "Kubernetes – no experience", "Docker (none)", "Testing: limited so far".
# The same words can start a different claim: "Python - no experience with
# COBOL" still shows Python, and "Kubernetes: minimal downtime" and "Project
# management: limited budget" are achievements. What follows a denial is read on
# the same line only, because the next line of a CV is a new item.
_GAP = r"[^\S\n]+"
_KIND = (r"(?:(?:hands[- ]on|commercial|professional|practical|production|direct|formal|prior|previous|real|work|"
         r"working|paid|industry|relevant|real[- ]world|theoretical|basic|general)\s+)")
_HELD = r"(?:experience|expertise|knowledge|proficiency|familiarity|exposure|skills?)"
# A dash that starts a line is a bullet, so what follows it is a new item.
_MARK = r"(?:\s*:\s*|[^\S\n]*[(\[|–—‑−-]+\s*)"
_CLAUSE_END = r"(?=[^\S\n]*(?:\.(?!\s*\d)|[,;)\]|•·\n]|$)|[^\S\n]+[–—-])"
_SO_FAR = (r"(?:" + _CLAUSE_END + r"|(?=[^\S\n]*[(/!])|(?=" + _GAP + r"(?:yet|so\s+far|as\s+yet|to\s+date|"
           r"at\s+(?:present|all|the\s+moment)|currently|for\s+now|held|and|but|however|though|although)\b))")
# "in production systems", "in my last job", "of any kind": how or where, not what.
_WHERE = (r"(?:(?:in|on|at|for|of)" + _GAP + r"(?:(?:my|this|use)\b|(?:(?:an?|the|our|any)" + _GAP + r")?(?:(?:current|last|"
          r"previous|production|live|commercial|professional|real(?:[- ](?:world|life))?|paid|work|business|client|customer)" +
          _GAP + r"){0,2}(?:production|practice|work|industry|roles?|jobs?|positions?|projects?|settings?|environments?|"
          r"contexts?|systems?|clusters?|servers?|estates?|workplace|past|kind|sort|type|use|real[- ](?:world|life))\b" +
          _SO_FAR + r"))")
_TOPIC = r"(?:area|field|tool|platform|software|system|technology|subject|language)s?\b"
_THE_SAME = (r"(?:(?:it|them|those|either|both)\b|(?:this|that|these|any)(?:" + _SO_FAR + r"|" + _GAP +
             r"(?:in|at|on|for|outside|of)\b)|(?:the|this|that|these)" + _GAP + _TOPIC + r")")
_ONLY_STUDY = r"(?:tutorials?|courses?|reading|theory|study|training|university|college|school)\b"
# "no experience with COBOL", "no experience leading teams": about something else.
_OF_SOMETHING_ELSE = (
    r"(?:(?!" + _GAP + _WHERE + r")" + _GAP + r"(?:yet" + _GAP + r")?(?:with|of|using|on|in)" + _GAP + r"(?:using" + _GAP + r")?(?!" + _THE_SAME + r")"
    r"|" + _GAP + r"(?:beyond|outside)" + _GAP + r"(?!(?:of" + _GAP + r")?(?:" + _THE_SAME + r"|" + _ONLY_STUDY + r"))"
    r"|" + _GAP + r"(?:needed|required|necessary|gaps?)\b"
    r"|" + _GAP + r"like" + _GAP + r"(?!" + _THE_SAME + r")"
    r"|" + _GAP + r"(?!(?:using|during)\b)\w+ing" + _GAP + r"(?!(?:(?:with|in|on)" + _GAP + r")?" + _THE_SAME + r"))")
_NOW_QUALIFIED = r"(?:certified|qualified|accredited|registered|licensed|chartered)\b"
# "CCNA – not yet CCNP": the next certificate is missing, not this one.
_NAMED = r"(?:" + "|".join(re.escape(name) for name in sorted(CERTIFICATIONS, key=len, reverse=True)) + r")\b"
# "not used before", "never used in production", but not "never used COBOL" or "not used since 2019",
# and "not used in my current role" says it was used in another.
_NOT_NOW = _GAP + r"in" + _GAP + r"(?:(?:my|the|this)" + _GAP + r")?(?:current|present|last|latest|previous)\b"
_USED = (r"(?:known|used|learn(?:ed|t))(?:" + _SO_FAR + r"|" + _GAP + r"(?:" + _THE_SAME +
         r"|(?:in|at(?!" + _GAP + r"school\b)|on|as|outside|much|directly|personally|(?:professional|commercial)ly|for\s+work)\b|before" + _SO_FAR + r"))")
_NOT_YET = (r"not\s+yet\b(?:" + _GAP + _USED + r"|(?!" + _GAP + r"(?:" + _NOW_QUALIFIED +
            r"|known\b|used\b|learn(?:ed|t)\b|practitioner\b|expert\b|advanced\b|fluent\b|expired\b|an?" + _GAP + r"(?:expert|specialist)\b|\d|" + _NAMED + r"|(?!covered|taught)\w+" + _OF_SOMETHING_ELSE + r"))(?:" + _GAP + r"\w+" + _CLAUSE_END + r")?)")
_NOT_ANY = r"(?:no|zero)\s+" + _KIND + r"{%s}" + _HELD + r"\b(?!" + _OF_SOMETHING_ELSE + r")"
_NONE = (r"(?:none\b(?!" + _GAP + r"(?:of|lost|missed|reported|failed|overspent|overdue|outstanding|late|refused|missing|injured|open|(?:needed|required)(?!" + _GAP + r"so\b))\b)"
         r"|(?:no|nil|never|n/a)" + _CLAUSE_END + r")")
# Keeping these small is an achievement: "Kubernetes: minimal downtime".
_KEPT_LOW = (r"(?:downtime|disruption|budgets?|resources?|funding|supervision|guidance|waste|wastage|errors?|defects?|"
             r"complaints?|staff\w*|notice|sizes?|access|outages?|overspend\w*|loss(?:es)?|rework|latency|defects?|bugs?|issues?|images?|impact|risks?|delays?|costs?|space|turnover)\b")
NOT_HELD = (
    r"(?:(?:" + _GAP + _HELD + r")?(?:"
    r"(?:" + _MARK + r"|\s+)(?:" + _NOT_ANY % "0" + r"|" + _NOT_YET + r"|(?:never|not(?!\s+\w+" + _NOT_NOW + r"))\s+" + _USED + r")"
    r"|(?:" + _MARK + r"|" + _GAP + r")" + _NOT_ANY % "1,3" +
    r"|" + _MARK + r"(?:" + _NONE + r"|working\s+towards(?:" + _SO_FAR + r"|" + _GAP + r"(?:it\b|this\b|learning\b|my\s+first\b|"
    r"(?:(?:the|my|an?)\s+)?(?:exams?|assessments?|proficiency|competen\w+|fluency)\b)))"
    r"|\s*:\s*(?:limited|minimal)\b(?!" + _GAP + r"(?:(?:(?!practi|training|commercial|hands|use)\w+" + _GAP + r")?" + _KEPT_LOW + r"|" + _KIND + r"{0,3}" + _HELD +
    r"\b(?!" + _GAP + r"in\b)" + _OF_SOMETHING_ELSE + r"))))")
# A card or qualification can also be denied by its own name ("CSCS gold card:
# none") or as a qualification ("PRINCE2 – not yet certified"). "AWS – no
# certification" says nothing about AWS as a skill, so these apply to
# qualifications only. Someone "working towards" the next stage holds this one:
# "PRINCE2 Foundation – working towards Practitioner".
_QUALIFICATION = r"(?:cards?|certificat(?:es?|ions?)|qualifications?|licen[cs]es?)"
_NO_QUALIFICATION = (r"no\s+(?:(?:formal|current|valid|such|official|relevant)\s+)?" +
                     _QUALIFICATION + r"\b(?:" + _SO_FAR + r"|" + _GAP + r"(?:in|for)" + _GAP + _THE_SAME + r")")
_NO_STAGE = r"(?:" + _MARK + r"|" + _GAP + r")no\s+(?:foundation|practitioner|professional)\s+" + _QUALIFICATION + r"\b" + _SO_FAR
_WHEN = (r"(?:\d|early|mid|late|spring|summer|autumn|winter|this|next|jan|feb|mar(?:ch)?\b|apr|may\b|june?\b|july?\b|"
         r"aug|sep|oct|nov|dec)")
_WHOLE_GOAL = (r"(?:" + _SO_FAR + r"|" + _GAP + r"(?:it\b|this\b|(?:(?:the|my|its|full|final|an?(?=" + _GAP + r"(?:distinction|merit|first|pass)\b))" + _GAP + r"){0,2}"
               r"(?:exams?|assessments?|certification|qualification|accreditation|membership|completion|finals|final(?=" + _SO_FAR + r")|papers?|"
               r"distinction|(?:merit|first|pass)(?=" + _SO_FAR + r"|" + _GAP + r"(?:class\b|in" + _GAP + _WHEN + r")))\b(?!" + _GAP + r"(?:(?:in|as|of|for)\b|(?:with|by|from)" + _GAP + _NAMED + r")(?!" + _GAP + _WHEN + r"))))")
_FIRST_STAGE = (_GAP + r"(?:(?:the|my|full)" + _GAP + r")?(?:(?:foundation|practitioner|level|chartered)\b"
                r"|(?:\w+" + _GAP + r"){0,2}card\b)")
# "MSc: working towards" anything but a job or another certificate.
_TOWARDS_IT = (
    r"\s*:\s*working\s+towards\b(?!" + _GAP + r"(?:(?:(?:my|the|an?)" + _GAP + r")?" + _NAMED +
    r"|(?:\w+" + _GAP + r"){0,3}(?:career|promotion|role|job|position)\b))")
# "Not yet" and one word denies a qualification ("not yet begun", "not yet issued"), unless the
# word is about using it, working or the next stage. With more words, only what they
# name can deny it: "not yet passed the exam" does, "not yet started my first job" doesn't.
_ABOUT_WORK = (r"(?:use[ds]?|utilised|employed|hired|deployed|worked|practi[sc]ed|needed|required|necessary|relevant|useful|expired|lapsed|"
               r"experienced|promoted|relocated|moved|travelled|settled|decided|upgraded|updated|published|retired|confident|proficient|comfortable|fluent|expert|advanced|senior|chartered|practitioner|"
               r"fellow|gold|blue|black|skilled|\w+ing|\d\w*|" + _NAMED + r")\b")
_ITS_PARTS = (r"(?:exams?|examinations?|tests?|assessments?|papers?|course|cards?|certificates?|certification|qualification|"
              r"licen[cs]e|accreditation|membership|degree|dissertation|thesis|modules?|units?|finals|coursework|final" + _GAP + r"year)\b"
              r"(?!" + _GAP + r"(?:in|for|with|of|as)\b(?!" + _GAP + r"(?:\d|(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*\b)))")
_A_DATE = (r"(?:(?:in|on|until|till|before|for)" + _GAP + r")?(?:(?:early|mid|late|this|next)" + _GAP + r")?(?:\d{1,4}\b|(?:january|february|"
           r"march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec|"
           r"spring|summer|autumn|winter|year|month|week|term)\b)")
# What can follow "not yet passed", "not held" or "not yet issued" when it is the qualification that is missing.
_NOTHING_ELSE = (r"(?:" + _SO_FAR + r"|" + _GAP + r"(?:(?:for|it|this|one|mine|in" + _GAP + r"full)" + _SO_FAR + r"|(?:by|because|due|owing|as" + _GAP + r"a" + _GAP + r"result)\b|" + _A_DATE +
                 r"|(?:(?:for|on|onto|the|my|an?|its|all|any|of|full|final|last|remaining|first|theory|practical|written|citb|two|three|[a-z]?\d+)" + _GAP + r"){0,4}" + _ITS_PARTS + r"))")
_NOT_YET_GOT = (r"not\s+yet(?:(?!" + _GAP + r"held\b)" + _SO_FAR + r"|" + _GAP + r"(?:(?:fully|actually|formally|officially|even|quite|been)" + _GAP + r")?(?:"
                r"(?!" + _ABOUT_WORK + r")\w+" + _NOTHING_ELSE + r"|in" + _GAP + r"(?:hand|place)\b|started" + _GAP +
                r"(?:studying|revising|training|revision)" + _SO_FAR + r"))")
_NOT_A_MEMBER = (r"not\s+yet" + _GAP + r"an?" + _GAP + r"(?:(?:full|registered)" + _GAP + r")?(?:holder|card\s?holder|member)\b")
# "PRINCE2 – no commercial experience" and "CSCS card – not yet used on site" still hold
# them, so only words about getting the qualification count here.
_NOT_THERE = (r"(?:(?:" + _MARK + r"|\s+)(?:" + _NOT_YET_GOT + r"|" + _NOT_A_MEMBER + r")"
              r"|(?<!foundation)(?:" + _MARK + r"|" + _GAP + r")not\s+yet" + _GAP + r"an?" + _GAP + r"(?:qualified|certified)" + _GAP + r"practitioner\b|" + _MARK + _NONE +
              r"|(?:" + _MARK + r"|" + _GAP + r")(?:no|zero)\s+" + _KIND + r"{0,3}(?!experience|skill)" + _HELD + r"\b(?!" + _OF_SOMETHING_ELSE + r")"
              r"|\s*:\s*(?:limited|minimal)(?:" + _SO_FAR + r"|" + _GAP + r"(?!experience)" + _HELD + r"\b(?!" + _OF_SOMETHING_ELSE + r")))")
# "PRINCE2, Kubernetes – none" denies the whole list, so the qualification too.
_ALL_OF_IT = (_MARK + r"(?:" + _NONE + r"|(?:not\s+yet(?:" + _GAP + r"(?:started|held)|(?!" + _GAP + r"held\b))|working\s+towards)" + _SO_FAR + r")")
# Certificates whose names are also everyday skills, so "no experience" does deny them.
_SKILLS_TOO = TECHNICAL_SKILLS | {"advanced networking", "data analytics"}
_NOT_QUALIFIED = (
    r"(?:(?:" + _GAP + r"(?:\w+" + _GAP + r"){0,2}" + _QUALIFICATION +
    r"|" + _GAP + r"(?:foundation|practitioner|associate|professional|v?\d\w*))?(?:" + _NOT_THERE + r"|(?:" + _MARK + r"|" + _GAP + r")(?:"
    + _NO_QUALIFICATION + r"|not\s+(?:(?!chartered)" + _NOW_QUALIFIED + r"|(?:held|obtained|achieved|passed|completed)\b)" + _NOTHING_ELSE + r"))"
    r"|" + _TOWARDS_IT + r"|" + _NO_STAGE + r"|" + _MARK + r"working\s+towards" + _GAP + r"(?:(?:the|my|an?)" + _GAP + r")?(?:first|green|cscs)" + _GAP + r"card\b"
    r"|(?<!card)" + _MARK + r"working\s+towards" + _FIRST_STAGE +
    r"|(?:" + _GAP + r"\w+){0,4}" + _MARK + r"working\s+towards" + _WHOLE_GOAL + r")")
# "BSc Computer Science – no commercial experience" is still a degree, and so is
# "BSc Accounting – not yet qualified", which is about the profession.
_NOT_GRADUATED = (
    r"(?:(?:" + _GAP + r"\w+){0,4}" + _MARK + r"(?:working\s+towards" + _WHOLE_GOAL +
    r"|not\s+(?:started|held|obtained|achieved|passed|completed|finished|awarded|graduated|submitted)\b" + _NOTHING_ELSE +
    r"|no\s+qualification\b" + _SO_FAR + r")"
    # With no mark before it, "a degree but have not yet travelled" is about the person.
    r"|(?:(?:" + _GAP + r"\w+){0,4}" + _MARK + r"|(?:" + _GAP + r"(?!(?:and|but|have|has|who|though|although|so|with|plus|while)\b|" + _NAMED + r")\w+){0,4}" + _GAP + r")"
    r"(?!not\s+yet\s+(?:fully\s+)?" + _NOW_QUALIFIED + r")" + _NOT_YET_GOT +
    r"|" + _MARK + _NONE + r"|" + _TOWARDS_IT + r")")


def _blank_denied_lists(text, words, term, join, suffix):
    """Blank each list of terms that ends in a denial ("Excel, SQL: none").

    `words` are the patterns that make up `term`, in the order they are tried.
    Works from the last term back to the first and remembers where each
    position leads, so nothing is read twice.
    Every reading of a term still counts: "ECS/CSCS gold card: none" is one
    denied card, although "ECS" and "CSCS" are terms too.
    Returns the text, and for each blanked list where it, its denial and its end are.
    """
    joined, denied = re.compile(join, re.I), re.compile(suffix, re.I)
    words = [(word, _whole_word(word)) for word in words]
    ends = {}  # where a denied list can start -> where its denial starts and ends
    leads = {}  # where a term can end -> the same, or None

    def leads_to(end):
        if end not in leads:
            joiner = joined.match(text, end)
            denial = denied.match(text, end)
            leads[end] = (joiner and ends.get(joiner.end())) or (denial and denial.span())
        return leads[end]

    def denial_from(start):
        for word, pattern in words:
            longest = pattern.match(text, start)
            if not longest:
                continue
            if leads_to(longest.end()):
                return leads_to(longest.end())
            # The same words can stop earlier: "inspected and tested" or "inspected".
            # Never after a space or inside a word, so a long gap in "ci   /cd" is
            # skipped, not read again from each space in it.
            for end in range(longest.end() - 1, start, -1):
                if text[end - 1].isspace() or text[end].isalnum() or not leads_to(end):
                    continue
                if _exactly_long(word, end - start).match(text[start:end + 100]):
                    return leads_to(end)
        return None

    for start in reversed([match.start() for match in re.finditer(r'(?=' + term + r')', text, re.I)]):
        end = denial_from(start)
        if end:
            ends[start] = end
    pieces, cursor, spans = [], 0, []
    for start in sorted(ends):
        if start >= cursor:
            denial, end = ends[start]
            pieces += [text[cursor:start], ' ' * (end - start)]
            spans.append((start, denial, end))
            cursor = end
    return ''.join(pieces) + text[cursor:], spans


def _positive_evidence(text):
    """Remove explicit skill denials without discarding unrelated achievements.

    Limit negation to recognized terms and experience verbs. Phrases such as
    'without downtime' and 'never missed a deadline' are positive evidence.
    This is intentionally a lexical check, not a semantic understanding claim.
    """
    vocabulary = TECHNICAL_SKILLS | SOFT_SKILLS | CERTIFICATIONS | EDUCATION_KEYWORDS
    words = [re.escape(word) for word in sorted(vocabulary, key=len, reverse=True)]
    words += [alias for aliases in TERM_ALIASES.values() for alias in aliases]  # "No K8s experience"
    words += [pattern.pattern.lower() for pattern in _CASED_ALIASES.values()]  # "No ML experience"
    term = r'(?<!\w)(?:' + '|'.join(words) + r')(?!\w)'
    # "AZ-104 (Azure Administrator)" names one thing twice, so a bracket also joins terms.
    # Each space can be read one way only.
    join = r'\s*(?:,\s*(?:(?:or|and)\s+)?|(?:and|or)\s+|[/(]\s*)(?!\s)'
    experience = r'(?:experience|expertise|knowledge|proficiency|familiarity|exposure|skills?|certification)'
    # "no hands-on Git experience", "no commercial SwiftUI yet"
    kind = r"(?:(?:hands[- ]on|commercial|professional|practical|production|direct|formal|prior|real)\s+)*"
    article = r"(?:(?:an?|any|the)\s+)?"
    prefix = (r"\b(?:no|without|lack(?:s|ed|ing)?)\s+" + kind + r"(?:" + experience + r"\s+(?:in|with|of|\w+ing)\s+)?"
              r"|\b(?:never|haven['’]t|hasn['’]t|have\s+not|has\s+not|do\s+not|don['’]t|doesn['’]t|did\s+not|"
              r"didn['’]t|not\s+yet|yet\s+to)\s+(?:yet\s+)?(?:used?|worked\s+with|learned|known|know|written|"
              r"write|done|held|hold|had|have|handled|managed|been\s+trained\s+in)\s+" + article +
              r"|\b(?:did|does|do)\s+not\s+(?:include|involve|cover)\s+" + article +
              r"|\bnot\s+(?:yet\s+)?(?:familiar|experienced|proficient|trained|qualified|confident)\s+(?:in|with)\s+"
              r"|\bnot\s+(?:yet\s+)?(?:using|under)\s+"
              # Plans and courses are not experience yet: "keen to grow into X", "Learning: X".
              r"|\b(?:keen|eager|hoping|hope|want(?:ing)?|looking|plan(?:ning)?|beginning|starting)\s+to\s+(?:learn|grow\s+into|"
              r"get\s+into|move\s+into|pick\s+up|gain|develop|study|train\s+in)\s+" + article +
              r"|(?<!machine\s)(?<!deep\s)\b(?:currently\s+)?(?:learning|studying)(?:\s*:)?\s+"
              r"|\b(?:working|work)\s+(?:towards|through)\s+" + article + r"(?:\w+\s+)?"
              r"|\b(?:route|course|programme|training)\s+leading\s+to\s+" + article +
              r"|\bbuild(?:ing)?\s+up\s+(?:my|more|some)\s+"
              # A career change names where the person is heading, not what they have done.
              r"|\b(?:moving|move|transition(?:ing)?|switching|retraining)\s+(?:into|to|as)\s+" + article +
              r"|\b(?:will\s+|plan\s+to\s+)?apply(?:ing)?\s+for\s+(?:(?:my|a|an|the)\s+)?"
              r"|\bwould\s+welcome\s+" + article + r"(?:funded\s+)?"
              r"|\b(?:booked|enrolled|registered)\s+(?:on|onto|for)\s+" + article + r"(?:\w+\s+)?")
    # Blank with spaces of the same length, so positions still line up with the CV.
    blank = lambda match: ' ' * len(match.group(0))
    # A qualification still being studied for is not held yet:
    # "MA Social Work (in progress, due 2025)", "Diploma (due to finish June 2025)".
    # Find the cue, then blank its whole clause by hand: a regex that starts
    # with [^.;\n]* rescans from every position and is quadratic on long lines.
    for cue in reversed(list(_IN_PROGRESS_CUE.finditer(text))):
        start = max(text.rfind(stop, 0, cue.start()) for stop in ".;\n") + 1
        ends = [index for index in (text.find(stop, cue.end()) for stop in ".;\n") if index != -1]
        end = min(ends) if ends else len(text)
        text = text[:start] + " " * (end - start) + text[end:]
    # "2023 – present" is a date range, not presentation skills.
    text = re.sub(r"(?<=\d)\s*(?:[–—-]|to)\s*present\b", blank, text, flags=re.I)
    skills_read, denied = _blank_denied_lists(text, words, term, join, NOT_HELD)
    read = {}
    degrees = EDUCATION_KEYWORDS - TECHNICAL_SKILLS
    # "MSc, PRINCE2: none" is one list, so certificates are read with degrees too.
    for group, suffix in ((CERTIFICATIONS, _NOT_QUALIFIED), (CERTIFICATIONS | degrees, _NOT_GRADUATED)):
        names = [re.escape(word) for word in sorted(group, key=len, reverse=True)]
        names += [alias for word in sorted(group) for alias in TERM_ALIASES.get(word, ())]
        any_name = r'(?<!\w)(?:' + '|'.join(names) + r')(?!\w)'
        read[suffix], _ = _blank_denied_lists(text, names, any_name, join, suffix)
    # A qualification is only denied as one, whatever the CV says about experience,
    # unless the whole list is: "PRINCE2, SQL – none".
    skills_read = list(skills_read)
    whole = re.compile(_ALL_OF_IT, re.I)
    for start, denial, end in denied:
        if whole.match(text, denial):
            continue
        for name in re.finditer(any_name, text[start:end], re.I):
            if name.group(0).lower() not in _SKILLS_TOO:
                skills_read[start + name.start():start + name.end()] = name.group(0)
    # A denied word is held as "\0", which isn't a space, until the lead-ins are read:
    # "Learning SQL – no experience" and "SQL: never used" both stop at their own line.
    text = "".join("\0" if any(char != original for char in chars) else original
                   for original, *chars in zip(text, skills_read, *read.values()))
    # "Learning: SQL – not yet used, Python" is still one list.
    study = r"(?<!machine\s)(?<!deep\s)\b(?:learning|studying)(?:\s*:)?\s+(?!\s)"
    listed = r'(?:' + term + r'|\0+(?:' + _GAP + r'\0+)*\)?)'
    text = re.sub(study + listed + r'(?:' + join + listed + r')*', blank, text, flags=re.I)
    terms = term + r'(?:' + join + term + r')*'
    # "Working towards certification in PRINCE2, Python": only the name straight after it,
    # and a certificate joined to it by "and" ("in PRINCE2 and ITIL").
    certificate = r"(?<!\w)(?:" + "|".join(re.escape(name) for name in sorted(CERTIFICATIONS - _SKILLS_TOO, key=len, reverse=True)) + r")(?!\w)"
    text = re.sub(r"\bworking\s+towards\s+" + article + r"(?:my\s+)?(?:exams?|accreditation|certification|qualification|"
                  r"membership|registration)\s+(?:with|of|in|from)\s+(?!\s)" + term + r"(?:\s+(?:and|or)\s+(?!\s)" + certificate + r")*", blank, text, flags=re.I)
    text = re.sub(r'(?:' + prefix + r')(?!\s)' + terms + r'(?:\s+' + experience + r')?', blank, text, flags=re.I).replace("\0", " ")
    # "I have not yet held a site role or managed trades": everything up to
    # the end of that clause is something the person has not done.
    # "CIPD – not yet chartered, Excel" is one word long, so the list after it stays.
    return re.sub(r"\bnot\s+yet" + _GAP + r"\w+(?=[^\S\n]*[,)])|\b(?:have\s+not|haven['’]t|has\s+not|hasn['’]t|(?:do|does)\s+not\s+yet|(?:don|doesn)['’]t\s+yet|"
                  r"not\s+yet|did\s+not|didn['’]t)\b[^.;\n]*?(?=[.;\n]|,\s*but\b|$)", blank, text, flags=re.I)


# A list introduced as examples ("monitoring tools (A, B, C)", "such as A, B")
# names options, so one of them is enough. A plain "Technologies: A, B, C"
# heading is a full list, not a choice. Used by analyze_requirements.
_EXAMPLE_LIST_LEAD = re.compile(
    r'\b(?:tools?|technologies|frameworks?|platforms?|languages?)\s*\(\s*$'
    r'|\b(?:such as|for example|e\.g\.|like)\s*(?:[(:]\s*)?$', re.I)


# A job heading about the work itself ("Responsibilities", "The role"),
# not about what the candidate needs ("Who you are", "Essential").
_DUTIES_HEADING = re.compile(
    r"(?:(?:key|main|your|the|core) )?(?:responsibilities|duties|role)(?: (?:and|&) (?:responsibilities|duties))?|"
    r"about (?:the role|the job|this role|the team)|what you(?:['’]ll| will) (?:do|be doing)|you will|"
    r"role overview|the job")


def analyze_requirements(resume_text, job_description, match_results):
    """Return source-grounded missing-term advice; priorities are textual cues only.

    The original match arrays stay intact. Explicit comma/or tool alternatives
    are suppressed only when positive resume evidence satisfies that local list.
    """
    resume = extract_keywords_from_text(resume_text)
    # "e.g.", "i.e." and "B.S." do not end a sentence (see _JD_SENTENCE_SPLIT).
    # Terms come from the copy with "not required" blanked; the quote shown
    # with the advice comes from the ad as written (positions line up).
    shown = _strip_jd_boilerplate(job_description)
    reading = _job_requirement_text(job_description)
    evidence = []
    section_priority = "unspecified"
    for start, end in _sentence_bounds(shown):
        sentence = reading[start:end].strip()
        if not sentence:
            continue
        quote = shown[start:end].strip()
        required = bool(re.search(r'\b(?:required|requirements|must|essential|mandatory)\b', sentence, re.I))
        preferred = bool(re.search(r'\b(?:preferred|desirable|bonus|nice[- ]to[- ]have|optional)\b', sentence, re.I))
        priority = "preferred" if preferred else "required" if required else section_priority
        heading = sentence.strip(' :#-*').lower()
        if _heading_kind(quote) == "desirable":
            # The same desirable headings the score reads ("Helpful but not essential").
            section_priority = 'preferred'
        elif re.fullmatch(r'(?:key |minimum |essential |required |preferred )?(?:requirements|qualifications|skills)|nice[- ]to[- ]have|desirable|bonus|optional', heading):
            section_priority = priority if required or preferred else 'required'
        elif heading in ('responsibilities', 'about the role', 'about us', 'benefits', 'what you will do'):
            section_priority = 'unspecified'
        elif _heading_kind(quote) == "role":
            # Any other heading the score reads as the job ends a desirable
            # section: "Essential", "Who you are", "Person specification"
            # set out what the job needs; "The role" sets out the work.
            section_priority = 'unspecified' if _DUTIES_HEADING.fullmatch(heading) else 'required'
        elif _heading_kind(quote) == "company":
            section_priority = 'unspecified'
        terms = extract_keywords_from_text(sentence, strict=True)
        alternatives = set()
        one_of = {}  # term -> the other options in an unmet "A, B or C" list
        # A list such as Jenkins, GitHub Actions or CircleCI is one choice.
        # Limit candidates to contiguous tool names joined only by list syntax.
        positions = []
        for keyword in terms['technical_skills']:
            for start, end, _, _ in _term_spans(keyword, 'technical_skills', _lower_in_step(sentence), sentence, strict=True):
                positions.append((start, end, keyword))
        positions.sort(key=lambda item: (item[0], -item[1]))
        filtered = []
        for pos in positions:
            if not filtered or pos[0] >= filtered[-1][1]:
                filtered.append(pos)
        group = []
        has_or = False
        for pos in filtered + [(len(sentence) + 1, len(sentence) + 1, '')]:
            connector = sentence[group[-1][1]:pos[0]].strip() if group else ''
            connected = bool(pos[2] and group and re.fullmatch(r',?\s*(?:or\s*)?|/', connector, re.I))
            if not connected and group:
                keys = {item[2] for item in group}
                # "tools (A, B, C)" and "such as A, B" also list options, not a full set.
                is_choice = has_or or bool(_EXAMPLE_LIST_LEAD.search(sentence[:group[0][0]]))
                if is_choice and len(keys) > 1:
                    if keys & resume['technical_skills']:
                        alternatives |= keys
                    else:
                        for key in keys:
                            one_of.setdefault(key, set()).update(keys - {key})
                group, has_or = [], False
            if connected and re.search(r'\bor\b|/', connector, re.I):
                has_or = True
            group.append(pos)
        evidence.append((quote, priority, terms, alternatives, one_of))

    recommendations = []
    order = {'required': 0, 'unspecified': 1, 'preferred': 2}
    category_order = {'technical_skills': 0, 'certifications': 1, 'education': 2, 'soft_skills': 3}
    for category, missing in match_results.get('missing_keywords', {}).items():
        if category == 'action_verbs':
            continue
        for keyword in missing:
            sources = [(order[priority], index, sentence, priority, sorted(one_of.get(keyword, ())))
                       for index, (sentence, priority, terms, alternatives, one_of) in enumerate(evidence)
                       if keyword in terms.get(category, set()) and keyword not in alternatives]
            if not sources:
                continue
            _, first_index, sentence, priority, options = min(sources)
            name = display_keyword(keyword)
            option_names = [display_keyword(option) for option in options]
            if category in ('education', 'certifications'):
                suggestion = f'If you hold this qualification, list {name} accurately in your education or certifications section.'
            elif option_names:
                suggestion = (f'The job lists {name} as one option alongside {", ".join(option_names)}. '
                              'If you have used any of them, add a relevant experience bullet describing the project and your contribution. Otherwise, leave it out.')
            else:
                suggestion = f'If you have used {name}, add a relevant experience bullet describing the project and your contribution. Otherwise, leave it out.'
            recommendations.append({
                'keyword': keyword, 'display': name, 'category': category, 'priority': priority,
                'one_of': option_names, 'mentions': len(sources),
                'reason': f'Job description: “{sentence}”',
                'suggestion': suggestion,
                # Sort key: a definite ask beats one option from a list; then terms in the
                # job's first line (usually the title), technical terms, terms the job
                # repeats, and finally the order the job gives them in.
                '_rank': (order[priority], bool(option_names), min(source[1] for source in sources) != 0,
                          category_order.get(category, 4), -len(sources), first_index, keyword),
            })
    recommendations.sort(key=lambda item: item.pop('_rank'))
    return recommendations


_HOW_LABELS = {
    "same words": "same words",
    "word form": "another form of the word",
    "other wording": "other wording",
}


def explain_match(resume_text, job_description, match_results):
    """Why each job term is matched or missing: the "why" behind the score.

    Returns {category: {term: {"status", "job_wording", "cv_wording", "how"}}}.
    job_wording is how the job description puts it; cv_wording and how say
    where the CV meets it ("K8s", other wording). Education terms met through
    an equivalent qualification ("BEng" for "bachelor") have how
    "equivalent qualification". Everything comes from the visitor's own text
    in this request and is never stored or logged.
    """
    _, cv_evidence = _extract(resume_text)
    _, job_evidence = _extract(job_description, strict=True)
    resume_education = _expand_education(extract_keywords_from_text(resume_text)["education"])
    reading = _job_requirement_text(job_description)
    explained = {}
    for status, key in (("matched", "matched_keywords"), ("missing", "missing_keywords")):
        for category, terms in match_results.get(key, {}).items():
            if category == "action_verbs":
                continue
            for term in terms:
                entry = {"status": status, "job_wording": job_evidence.get((category, term), {}).get("text", ""),
                         "cv_wording": "", "how": ""}
                if category == "education":
                    spans = _job_education_spans(term, reading)
                    if spans:
                        entry["job_wording"] = reading[spans[0][0]:spans[0][1]]
                if status == "matched":
                    found = cv_evidence.get((category, term))
                    direct = _education_pattern(term).search(resume_text) if category == "education" else None
                    if found:
                        entry["cv_wording"] = found["text"]
                        entry["how"] = _HOW_LABELS[found["how"]]
                    elif direct:
                        same = direct.group(0).lower().startswith(term[:4])
                        entry["cv_wording"] = direct.group(0)
                        entry["how"] = "same words" if same else "equivalent qualification"
                    elif category == "education" and term in resume_education:
                        entry["how"] = "equivalent qualification"
                explained.setdefault(category, {})[term] = entry
    return explained


def locate_job_terms(job_description, match_results):
    """Split the job description into segments marking each recognised term.

    Returns a list of {"text"} and {"text", "keyword", "category", "status"}
    segments whose text joins back to the job description exactly. A marked
    segment holding a shorter listed term also has "parts": the same text split
    into plain and marked pieces, so the inner term keeps its own status.
    Every listed term gets at least one mark carrying its own status. Status is
    "matched" or "missing", taken from match_results, so this view is the same
    evidence as the keyword lists. Text after the equal-opportunity boilerplate
    marker is returned unmarked because extraction ignores it. Action verbs are
    left out: they are scored from the CV, not the job description.
    """
    status = {}
    for label, key in (("matched", "matched_keywords"), ("missing", "missing_keywords")):
        for category, keywords in match_results.get(key, {}).items():
            if category != "action_verbs":
                for keyword in keywords:
                    status[(category, keyword)] = label

    scanned = _job_requirement_text(job_description)
    spans = []
    for (category, keyword), label in status.items():
        if category == "education":
            spans.extend((start, end, keyword, category, label)
                         for start, end in _job_education_spans(keyword, scanned))
            continue
        # The same matcher as extraction, so a mark is exactly what counted.
        for start, end, _, _ in _term_spans(keyword, category, _lower_in_step(scanned), scanned, strict=True):
            # Some context patterns consume a leading separator, e.g. " R".
            while start < end and scanned[start] in " \t\r\n,;(/":
                start += 1
            if start < end:
                spans.append((start, end, keyword, category, label))

    # Longest term wins where two overlap ("google cloud" over "cloud"). A
    # term inside it ("aws" in "aws certified") gets its own mark within that
    # one, so it keeps its own status.
    spans.sort(key=lambda span: (span[0], span[0] - span[1]))
    marks, cursor = [], 0
    for start, end, keyword, category, label in spans:
        if start >= cursor:
            marks.append({"span": (start, end), "keyword": keyword, "category": category,
                          "status": label, "inner": []})
            cursor = end
            continue
        outer = marks[-1]
        inner = outer["inner"]
        if keyword == outer["keyword"] or any(item["keyword"] == keyword for item in inner):
            continue
        if end <= cursor and (not inner or start >= inner[-1]["span"][1]):
            inner.append({"span": (start, end), "keyword": keyword, "category": category, "status": label})
        elif end > cursor:
            # Overlaps only partly ("cloud computing" after "Google Cloud"):
            # mark the part not already marked, so it keeps its own status.
            rest = cursor
            while rest < end and scanned[rest].isspace():
                rest += 1
            marks.append({"span": (rest, end), "keyword": keyword, "category": category,
                          "status": label, "inner": []})
            cursor = end

    def piece(mark):
        start, end = mark["span"]
        return {"text": job_description[start:end], "keyword": mark["keyword"],
                "category": mark["category"], "status": mark["status"]}

    segments, cursor = [], 0
    for mark in marks:
        start, end = mark["span"]
        if start > cursor:
            segments.append({"text": job_description[cursor:start]})
        segment = piece(mark)
        if mark["inner"]:
            parts, at = [], start
            for item in mark["inner"]:
                if item["span"][0] > at:
                    parts.append({"text": job_description[at:item["span"][0]]})
                parts.append(piece(item))
                at = item["span"][1]
            if at < end:
                parts.append({"text": job_description[at:end]})
            segment["parts"] = parts
        segments.append(segment)
        cursor = end
    if cursor < len(job_description):
        segments.append({"text": job_description[cursor:]})
    return segments


_YEARS = re.compile(r"(?<!\d)(?:19|20)\d\d\s*-\s*(?:19|20)\d\d(?!\d)")


def _has_phone_number(text):
    """A run of at least 8 digits that isn't made of dates ("2019 - 2023")."""
    for run in re.findall(r"\+?[\d\s()-]{10,}", text):
        if not run.startswith("+"):
            run = _YEARS.sub(" ", run)
            numbers = re.findall(r"\d+", run)
            years = [number for number in numbers if re.fullmatch(r"(?:19|20)\d\d", number)]
            if years and all(len(number) <= 2 or number in years for number in numbers):
                continue  # "01-2019", "2019 2020 2021"
        if sum(map(str.isdigit, run)) >= 8:
            return True
    return False


def analyze_ats_formatting(resume_text):
    """
    Check for common ATS formatting issues in the resume.
    Returns issues, tips, contact info, AND a numerical formatting_score (0-100).
    """
    issues = []
    tips = []
    checklist = []  # individual check results for UI detail expansion

    # --- Check 1: Special characters (15 pts) ---
    has_special_chars = bool(re.search(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFFFD]', resume_text))
    if has_special_chars:
        issues.append({
            "type": "warning",
            "message": "Special characters or symbols detected",
            "detail": "Some ATS systems struggle with emojis, icons, or non-standard characters. Consider replacing them with plain text."
        })
    checklist.append({"label": "No special characters", "passed": not has_special_chars, "points": 15 if not has_special_chars else 0})

    # --- Check 2: Section headings (25 pts) ---
    common_sections = ["experience", "education", "skills", "summary", "objective", "projects", "certifications"]
    found_sections = [s for s in common_sections if s in resume_text.lower()]
    required_sections = ["experience", "education", "skills"]
    missing_sections = [s for s in required_sections if s not in resume_text.lower()]

    if missing_sections:
        issues.append({
            "type": "warning",
            "message": f"Missing standard section headers: {', '.join(missing_sections).title()}",
            "detail": "Label each section clearly, with standard headings such as Experience, Education and Skills."
        })

    sections_found_ratio = (len(required_sections) - len(missing_sections)) / len(required_sections)
    section_points = round(sections_found_ratio * 25)
    checklist.append({"label": "Standard section headings", "passed": len(missing_sections) == 0, "points": section_points, "detail": f"{len(required_sections) - len(missing_sections)}/{len(required_sections)} required sections"})

    # --- Check 3: Word count in range (20 pts) ---
    word_count = len(resume_text.split())
    if word_count < 150:
        issues.append({
            "type": "warning",
            "message": "Your CV seems very short",
            "detail": f"Your CV is about {word_count} words. Add detail about what you did in each role and what came of it."
        })
        wc_points = 5
    elif word_count > 1200:
        issues.append({
            "type": "info",
            "message": "Your CV is quite long",
            "detail": f"Your CV is about {word_count} words. Cut details that don't relate to the job you're applying for."
        })
        wc_points = 10
    elif 400 <= word_count <= 800:
        wc_points = 20
    else:
        wc_points = 15
    checklist.append({"label": "Word count", "passed": 400 <= word_count <= 800, "points": wc_points, "detail": f"{word_count} words. This check passes at 400 to 800"})

    # --- Check 4: Contact info (20 pts) ---
    # One character before the "@" is enough: "[\w.-]+@" reads the same word more than once.
    has_email = bool(re.search(r'[\w.-]@[\w.-]+\.\w', resume_text))
    has_phone = _has_phone_number(resume_text)
    has_linkedin = bool(re.search(r'linkedin', resume_text, re.IGNORECASE))

    if not has_email:
        issues.append({
            "type": "critical",
            "message": "No email address detected",
            "detail": "Make sure your email address is clearly visible at the top of your CV."
        })

    if not has_phone:
        tips.append("Consider adding a phone number to your contact information.")

    if not has_linkedin:
        tips.append("Adding your LinkedIn profile URL can strengthen your application.")

    contact_count = sum([has_email, has_phone, has_linkedin])
    contact_points = round((contact_count / 3) * 20)
    contact_parts = [x for x in [("Email" if has_email else ""), ("Phone" if has_phone else ""), ("LinkedIn" if has_linkedin else "")] if x]
    checklist.append({"label": "Contact information", "passed": contact_count == 3, "points": contact_points, "detail": ", ".join(contact_parts) if contact_parts else "None found"})

    # --- Check 5: Action verbs (20 pts) ---
    action_verb_count = sum(1 for verb in ACTION_VERBS if _keyword_in_text(verb, resume_text.lower()))
    if action_verb_count < 3:
        issues.append({
            "type": "warning",
            "message": "Few action verbs detected",
            "detail": "Strong CVs use action verbs (led, built, improved, managed) to describe accomplishments. Consider rewriting bullet points to start with impactful verbs."
        })

    if action_verb_count >= 8:
        verb_points = 20
    elif action_verb_count >= 5:
        verb_points = 15
    elif action_verb_count >= 3:
        verb_points = 10
    else:
        verb_points = 5
    checklist.append({"label": "Action verbs used", "passed": action_verb_count >= 5, "points": verb_points, "detail": f"{action_verb_count} found"})

    # Calculate formatting score (0-100)
    formatting_score = sum(item["points"] for item in checklist)
    formatting_score = max(0, min(100, formatting_score))

    # General tips
    tips.append("Use a clean, single-column layout for best ATS compatibility.")
    tips.append("Avoid headers and footers — some ATS systems can't read them.")
    tips.append("Save as PDF unless the application specifically requests DOCX.")

    return {
        "issues": issues,
        "tips": tips,
        "sections_found": found_sections,
        "word_count": word_count,
        "has_contact_info": {
            "email": has_email,
            "phone": has_phone,
            "linkedin": has_linkedin,
        },
        "formatting_score": formatting_score,
        "checklist": checklist,
    }


def check_bullet_quantification(resume_text):
    """
    Check resume bullets for measurable results (numbers, percentages, metrics).
    Returns flagged bullets and a quantification score.
    """
    lines = resume_text.split('\n')
    flagged = []
    quantified = []

    bullet_pattern = re.compile(r'^\s*[-*\u2022\u25e6\u25aa\u25ba]\s+|^\s*\d+[.)]\s+')
    metric_pattern = re.compile(
        r'\d[\s]*[%$\u00a3\u20ac\u00a5]|'
        r'[$\u00a3\u20ac][\s]*\d|'
        r'\d\s*(?:percent|million|billion|thousand|users|clients|projects|'
        r'team|members|employees|customers|revenue|sales|hours|days|weeks|'
        r'months|years|x\b)',
        re.IGNORECASE
    )

    # In capitals only: "managed" in lower case is the rest of a wrapped line.
    # "Supported living" and "Managed services" start job titles, not achievements.
    verb_pattern = re.compile(r"(?:" + "|".join(sorted(ACTION_VERBS)) + r")\b"
                              r"(?<!supported(?=\s+(?:living|housing|accommodation)\b))"
                              r"(?<!managed(?=\s+services?\b))")
    care_title = re.compile(r"Managed Care [A-Z]|Supported Employment [A-Z]")

    for line in lines:
        stripped = line.strip()
        if not stripped or len(stripped) < 15:
            continue

        is_bullet = bool(bullet_pattern.match(stripped))
        starts_with_verb = (stripped[0].isupper() and bool(verb_pattern.match(stripped.lower()))
                            and not care_title.match(stripped))

        if is_bullet or starts_with_verb:
            has_metric = bool(metric_pattern.search(stripped))
            if has_metric:
                quantified.append(stripped)
            else:
                flagged.append(stripped)

    total_bullets = len(quantified) + len(flagged)
    quantified_count = len(quantified)

    if total_bullets == 0:
        score = 50
    else:
        ratio = quantified_count / total_bullets
        if ratio >= 0.6:
            score = 100
        elif ratio >= 0.4:
            score = 80
        elif ratio >= 0.2:
            score = 60
        elif ratio > 0:
            score = 40
        else:
            score = 15

    return {
        "score": score,
        "total_bullets": total_bullets,
        "quantified_count": quantified_count,
        "flagged_bullets": flagged[:8],
        "detail": f"{quantified_count}/{total_bullets} bullets include metrics" if total_bullets > 0 else "No bullet points detected",
    }


def calculate_recruiter_tips_score(resume_text, job_description=""):
    """
    Calculate a Recruiter Tips score (0-100) based on resume quality signals.
    """
    checklist = []

    # --- Measurable results (30 pts) ---
    quant = check_bullet_quantification(resume_text)
    if quant["score"] >= 80:
        mr_points = 30
    elif quant["score"] >= 60:
        mr_points = 20
    elif quant["score"] >= 40:
        mr_points = 15
    else:
        mr_points = 5
    checklist.append({
        "label": "Measurable results",
        "passed": quant["score"] >= 60,
        "points": mr_points,
        "detail": quant["detail"],
    })

    # --- Action verb density (25 pts) ---
    resume_lower = resume_text.lower()
    verb_count = sum(1 for verb in ACTION_VERBS if _keyword_in_text(verb, resume_lower))
    word_count = len(resume_text.split())

    if verb_count >= 10:
        av_points = 25
    elif verb_count >= 7:
        av_points = 20
    elif verb_count >= 4:
        av_points = 15
    else:
        av_points = 5
    checklist.append({
        "label": "Action verb usage",
        "passed": verb_count >= 7,
        "points": av_points,
        "detail": f"{verb_count} action verbs found",
    })

    # --- Resume length (20 pts) ---
    if 400 <= word_count <= 800:
        rl_points = 20
        length_ok = True
    elif 300 <= word_count <= 1000:
        rl_points = 15
        length_ok = True
    elif word_count < 200:
        rl_points = 5
        length_ok = False
    else:
        rl_points = 10
        length_ok = False
    checklist.append({
        "label": "CV length",
        "passed": length_ok,
        "points": rl_points,
        "detail": f"{word_count} words. This check passes at 300 to 1,000",
    })

    # --- Job title alignment (25 pts) ---
    jt_points = 15  # default when can't assess
    if job_description:
        jd_first_lines = ' '.join(job_description.split('\n')[:3]).lower()
        stopwords = {'the', 'and', 'for', 'are', 'our', 'you', 'will', 'with', 'this', 'that', 'have', 'from', 'your', 'about', 'who', 'can', 'all', 'has', 'not', 'but', 'what', 'been', 'looking', 'seeking', 'role', 'position', 'join', 'team'}
        title_words = [w for w in re.findall(r'\b[a-z]{3,}\b', jd_first_lines) if w not in stopwords][:10]

        if title_words:
            matches = sum(1 for w in title_words if w in resume_lower)
            ratio = matches / len(title_words)
            if ratio >= 0.5:
                jt_points = 25
            elif ratio >= 0.3:
                jt_points = 18
            elif ratio >= 0.1:
                jt_points = 10
            else:
                jt_points = 3
    checklist.append({
        "label": "Job title alignment",
        "passed": jt_points >= 18,
        "points": jt_points,
        "detail": "Your CV aligns with the job requirements" if jt_points >= 18 else "Consider tailoring your CV to match the job title",
    })

    total_score = sum(item["points"] for item in checklist)
    total_score = max(0, min(100, total_score))

    return {
        "score": total_score,
        "checklist": checklist,
        "quantification": quant,
    }
