"""
ResumeRadar: rich per-role content for the programmatic SEO pages.

Written 27 Aug 2026 to replace the thin meta-swap pages (each page shared
~1,000 words with the homepage and differed by ~35). Every role gets a
genuine ~450-word page: role-specific intro, categorized keywords,
quantification tips, FAQs (also wired into FAQPage JSON-LD), and
related-role links. Update LASTMOD_ROLES in app.py when this file changes.

Framing rule (Dec 2026): give advice, not facts about hiring that we can't
back up. No figure, ranking, trend or "recruiters do X" unless the page links
to a source someone has opened. Numbers belong only inside example bullets.
Never claim the ATS auto-rejects you, and never promise a ranking, interviews
or a job. tests/test_site_copy.py checks the wording.
"""

ROLE_CONTENT = {
    "software-engineer": {
        "intro": [
            "Start with what the job description asks for: the languages, frameworks, practices and results it names. Where you have that experience, say so in the same words, so that a recruiter or a keyword search can match your resume to the job.",
            "Name the technology, not the category. \"Modern JavaScript frameworks\" does not tell a reader, or a search for React, that you know React. Scan your resume against a real posting to see exactly which terms you are missing.",
        ],
        "categories": {
            "Languages & frameworks": ["Python", "Java", "JavaScript", "TypeScript", "React", "Node.js"],
            "Infrastructure & delivery": ["AWS", "Docker", "Kubernetes", "CI/CD", "Git", "microservices"],
            "Practices & fundamentals": ["REST APIs", "SQL", "Agile", "unit testing", "code review", "system design"],
        },
        "tips": [
            "Attach numbers to shipping: \"Delivered checkout service handling 40K daily orders\" matches and reads better than \"worked on backend services\".",
            "Name the stack per role, not just in a skills list: terms inside experience bullets show where and how you used them.",
            "If the posting says \"microservices\" and you built them, use that word: a keyword search for it may miss \"distributed services\".",
        ],
        "faqs": [
            {"q": "Which keywords should a software engineer resume include?",
             "a": "The exact languages, frameworks and practices in each job description. Check for terms such as Python, Java, JavaScript/TypeScript, React, Node.js, AWS, Docker, Kubernetes, CI/CD, SQL and Agile, and name the ones you have used instead of writing \"various modern frameworks\"."},
            {"q": "Do software engineers need a different resume for every application?",
             "a": "You need the same experience described in each posting's vocabulary. Keep one master resume, then adjust the summary and the most relevant bullets to mirror the target job description's terms. ResumeRadar shows you which terms are missing."},
            {"q": "How long should a software engineer resume be?",
             "a": "There is no fixed rule. One page is a sensible aim early in your career, and two pages at most after that. Put your strongest work, and the work closest to the job description, in the top third of page one."},
        ],
        "related": ["frontend-developer", "backend-developer", "devops-engineer"],
    },
    "data-analyst": {
        "intro": [
            "Data analyst jobs exist in many industries, so read each posting for the tools it names. \"Dashboarding and reporting\" does not say which tools you know. If you have used Tableau or Power BI, name them.",
            "Pair each tool with a measured outcome: what you built, what you built it with, and what changed. Scan yours against a live posting to see which of its terms are missing.",
        ],
        "categories": {
            "Core tools": ["SQL", "Python", "Tableau", "Power BI", "Excel", "Looker"],
            "Techniques": ["data visualization", "ETL", "statistics", "A/B testing", "data modeling"],
            "Working with the business": ["stakeholder management", "reporting automation", "KPI definition", "requirements gathering"],
        },
        "tips": [
            "Quantify the decision, not just the dashboard: \"Built churn dashboard that redirected £40K of retention spend\" beats \"created dashboards in Tableau\".",
            "Name every tool at the point of use: \"automated weekly reporting in Python, saving 6 hours/week\" shows the tool and the result in one bullet.",
            "Mirror the posting's dialect: if it says \"business intelligence\", use that phrase alongside the tool names.",
        ],
        "faqs": [
            {"q": "What keywords matter most on a data analyst resume?",
             "a": "Match the specific tools each posting names. Check for SQL, Python or R, a visualisation tool (Tableau, Power BI or Looker), Excel, ETL, statistics and A/B testing. If the posting says Power BI and you have used it, write Power BI."},
            {"q": "Can I become a data analyst without a degree in data?",
             "a": "Check what each posting requires. Where a degree is not required, show the skills directly: real SQL projects, a portfolio dashboard, and quantified outcomes (\"analyzed 2M rows to identify a 12% pricing gap\"). Name each skill, so nobody has to guess it from the project."},
            {"q": "How do I quantify data analyst work on my resume?",
             "a": "Attach a number to the outcome of the analysis, not the analysis itself: rows or datasets handled, hours saved by automation, revenue or cost impact of a recommendation, adoption of a dashboard. \"Saved 6 hours weekly by automating reports in Python\" is the pattern."},
        ],
        "related": ["data-scientist", "business-analyst", "machine-learning-engineer"],
    },
    "project-manager": {
        "intro": [
            "Look for the methods and certifications each posting names, such as Agile, Scrum, PRINCE2 or PMP. \"Leading delivery across teams\" does not say which of them you have used, so name the ones you know.",
            "Then show scale: budgets, team sizes, timelines. \"Managed projects\" gives a reader nothing to weigh. \"Delivered a £1.2M migration across 4 teams, 2 weeks early\" does. Check your resume against a real posting.",
        ],
        "categories": {
            "Methodologies & certifications": ["Agile", "Scrum", "PMP", "PRINCE2", "Kanban", "SAFe"],
            "Tools": ["Jira", "Confluence", "MS Project", "roadmapping tools"],
            "Delivery skills": ["stakeholder management", "risk management", "budgeting", "sprint planning", "cross-functional leadership"],
        },
        "tips": [
            "Lead bullets with scale: budget, headcount, duration. \"£800K budget, 12 engineers, 9 months\" tells a reader what you can handle.",
            "Name your certifications in full and with their acronyms (PMP, PRINCE2, CSM), so either form can be found.",
            "Show outcomes over activity: \"cut release cycle from 6 weeks to 2\" beats \"ran sprint ceremonies\".",
        ],
        "faqs": [
            {"q": "What keywords should a project manager resume include?",
             "a": "The methods and certifications the posting names, such as Agile, Scrum, PMP or PRINCE2, plus stakeholder management, risk management, budgeting and tools such as Jira and Confluence. Use the exact terms from each posting where they are true: if it asks for SAFe and you have used it, write SAFe."},
            {"q": "Is PMP or PRINCE2 better for my resume?",
             "a": "Whichever the jobs you want ask for. Collect a few postings you would apply to, note which certifications they name (PMP, PRINCE2, CSM or PSM), and list the ones you hold by their exact names."},
            {"q": "How do I show project management impact without confidential numbers?",
             "a": "Use ranges and relative measures: \"budget in the seven figures\", \"cut delivery time by a third\", \"coordinated 5 workstreams\". Any honest number says more than \"responsible for project delivery\"."},
        ],
        "related": ["scrum-master", "product-manager", "business-analyst"],
    },
    "product-manager": {
        "intro": [
            "Product management covers many teams, which makes it easy to write general bullets such as \"worked with engineering and design\". Look for the terms the posting uses, such as product strategy, roadmap, user research, OKRs or A/B testing, and use the ones that describe your work.",
            "Pair each thing you shipped with the number it moved: activation, retention, conversion or revenue. That makes your resume clearer and gives you something to discuss in an interview. See how your resume scores against a real PM posting.",
        ],
        "categories": {
            "Product craft": ["product strategy", "roadmap", "user research", "PRD writing", "market research"],
            "Data & experimentation": ["A/B testing", "OKRs", "KPIs", "data-driven decision making", "analytics"],
            "Ways of working": ["Agile", "Scrum", "Jira", "stakeholder management", "go-to-market"],
        },
        "tips": [
            "Anchor every launch to a metric: \"Shipped onboarding redesign that lifted activation 18%\".",
            "Use the posting's framework language (OKRs, north-star metric, discovery) where it honestly describes your work.",
            "Name what you were responsible for: \"owned checkout for a 2M-user marketplace\" gives the scope in one line.",
        ],
        "faqs": [
            {"q": "Which keywords should a product manager resume include?",
             "a": "Look for product strategy, roadmap, user research, A/B testing, OKRs, KPIs, stakeholder management, Agile, go-to-market, product vision and P&L. Mirror the exact phrases in each posting: a keyword search for \"A/B testing\" may miss \"experimentation\"."},
            {"q": "How do I apply for PM roles without the PM title?",
             "a": "Describe the product work you have done, whatever your title was. If you ran discovery, wrote specs, prioritised a backlog, or owned a metric as an engineer, analyst, or founder, say so in PM vocabulary and quantify the outcome. A \"Product work\" section that names roadmap and user research is clearer than hoping a recruiter infers it."},
            {"q": "Should a product manager resume be one page?",
             "a": "There is no fixed rule. One page is a sensible aim, and two are fine if you have senior experience to show. Either way, use the top three bullets for your biggest shipped outcomes."},
        ],
        "related": ["project-manager", "business-analyst", "ux-designer"],
    },
    "cloud-engineer": {
        "intro": [
            "Name the platforms and services you have used. If a posting lists AWS, Terraform and Kubernetes, \"cloud infrastructure experience\" does not tell a reader, or a keyword search, that you know them.",
            "List certifications by their official names, such as \"AWS Certified Solutions Architect\" or \"HashiCorp Certified: Terraform Associate\". Scan your resume against a real cloud posting to see which services, tools, and certs you are missing.",
        ],
        "categories": {
            "Platforms": ["AWS", "Azure", "GCP", "EC2", "S3", "Lambda", "IAM"],
            "Infrastructure as code & containers": ["Terraform", "CloudFormation", "Kubernetes", "Docker", "CI/CD"],
            "Operations": ["Linux", "networking", "serverless", "monitoring", "cost optimization", "high availability"],
        },
        "tips": [
            "Name services at the point of impact: \"cut monthly AWS spend 22% by rightsizing EC2 and moving batch jobs to Spot\" shows the tools and the result together.",
            "List certifications exactly as titled, for example \"AWS Certified Solutions Architect – Associate\", so the full name can be found.",
            "Quantify reliability: uptime, incident response time, deployment frequency. \"reduced incident response time 45%\" is the pattern.",
        ],
        "faqs": [
            {"q": "Which keywords matter most on a cloud engineer resume?",
             "a": "The specific platform and services the posting names: AWS, Azure or GCP, plus EC2, S3, Lambda and IAM where true, Terraform or CloudFormation, Kubernetes, Docker, CI/CD, Linux, and networking. Use the names of the services you have actually used."},
            {"q": "Do AWS certifications help a resume get found?",
             "a": "They can, when a posting asks for one. Put the full official title in your certifications section. It does not replace bullets that show hands-on work."},
            {"q": "How do I show cloud cost optimization on my resume?",
             "a": "State the mechanism and the number: \"Reduced monthly cloud spend 22% through rightsizing, Savings Plans, and S3 lifecycle policies\". It shows what you did and gives you something concrete to discuss in an interview."},
        ],
        "related": ["devops-engineer", "solutions-architect", "backend-developer"],
    },
    "devops-engineer": {
        "intro": [
            "DevOps covers many tools, so read each posting for the ones it names: CI/CD, Kubernetes, Terraform, Ansible or Prometheus, for example. Name the tools you have used, even where the posting uses a different one for the same job. Jenkins experience is still worth showing to a team that runs GitHub Actions.",
            "Write bullets as before and after: deployment frequency up, lead time down, incidents shortened. Scan your resume against a real posting and see which pipeline, container, and monitoring terms you are missing.",
        ],
        "categories": {
            "Pipeline & automation": ["CI/CD", "Jenkins", "GitHub Actions", "Ansible", "infrastructure as code"],
            "Containers & cloud": ["Docker", "Kubernetes", "Terraform", "AWS", "Linux"],
            "Observability & reliability": ["monitoring", "Prometheus", "Grafana", "incident response", "SRE practices"],
        },
        "tips": [
            "Use before-and-after numbers: \"took deployments from weekly to daily\" or \"cut lead time from 3 days to 4 hours\".",
            "Say \"infrastructure as code\" and name the tool, so both the phrase and the tool can be found.",
            "Include the scripting languages you use (Python, Bash): they are easy to leave out by accident.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in DevOps postings?",
             "a": "Look for CI/CD, Docker, Kubernetes, Terraform, a pipeline tool (Jenkins or GitHub Actions), Ansible, AWS or another cloud, Linux, Python or Bash, and monitoring tools like Prometheus and Grafana. Then name the tools in that posting that you have used."},
            {"q": "DevOps engineer vs SRE: does the title on my resume matter?",
             "a": "Use the title you held, and let the skills show the overlap. If your work included SLOs, error budgets, or on-call incident response, use those SRE terms alongside your DevOps tools, so your resume covers both kinds of posting."},
            {"q": "How do I quantify DevOps work?",
             "a": "Deployment frequency, lead time, change failure rate, time to restore, plus cost and toil: \"automated environment provisioning with Terraform, cutting setup from 2 days to 20 minutes\". Pick the two or three numbers that moved most and put them in your top bullets."},
        ],
        "related": ["cloud-engineer", "software-engineer", "solutions-architect"],
    },
    "data-scientist": {
        "intro": [
            "Show both halves of the work: the modelling (machine learning, NLP, deep learning) and the delivery (Python, SQL, deployment). If your background is mostly academic, add what happened to the model afterwards: who used it, and what changed.",
            "Name your libraries and techniques, such as TensorFlow, PyTorch, scikit-learn or A/B testing. \"Experience with modern ML frameworks\" leaves a reader guessing. Scan your resume against a live posting.",
        ],
        "categories": {
            "Modeling": ["machine learning", "deep learning", "NLP", "TensorFlow", "PyTorch", "scikit-learn"],
            "Data engineering & analysis": ["Python", "SQL", "pandas", "Spark", "statistics", "data visualization"],
            "Applied science": ["A/B testing", "experiment design", "model evaluation", "feature engineering"],
        },
        "tips": [
            "Pair every model with its business number: \"churn model that saved an estimated £300K annually\" tells a reader why the model mattered.",
            "State dataset scale (\"trained on 40M events\"), so a reader can judge the size of the problem.",
            "If your models shipped, say \"deployed\" and name how (API, batch pipeline, SageMaker): it shows your work was used outside research.",
        ],
        "faqs": [
            {"q": "What keywords should a data scientist resume include?",
             "a": "Look for Python, SQL, machine learning, statistics, TensorFlow or PyTorch, NLP, scikit-learn, Spark, and A/B testing. Match each posting's emphasis: one may be about experiments, another about deployment."},
            {"q": "Do I need a PhD for data science roles?",
             "a": "Check each posting: some ask for an advanced degree and some do not. Where it is not required, show deployed models, quantified impact, and the technical terms the posting uses. Where it is required, no keyword will stand in for it."},
            {"q": "How is a data scientist resume different from a data analyst one?",
             "a": "The modelling layer. An analyst resume leads with SQL, dashboards, and business reporting. A scientist resume adds model building, ML libraries, and experiment design. If your experience spans both, let the target posting decide which comes first, and scan against it to check the balance."},
        ],
        "related": ["machine-learning-engineer", "data-analyst", "software-engineer"],
    },
    "ux-designer": {
        "intro": [
            "Describe your process as well as your tools: user research, wireframing, prototyping, usability testing. Your portfolio shows the work. Your resume should say enough to make someone open it.",
            "Name the tools you use, such as Figma, and mention accessibility work if you have done it. Scan your resume against a real UX posting to see which process and tool terms you are missing.",
        ],
        "categories": {
            "Process": ["user research", "wireframing", "prototyping", "usability testing", "design thinking", "user flows"],
            "Tools": ["Figma", "Sketch", "Adobe XD", "design systems"],
            "Quality & structure": ["accessibility", "information architecture", "responsive design", "interaction design"],
        },
        "tips": [
            "Quantify research and outcomes: \"12 usability sessions that cut checkout drop-off 15%\". A number helps people who are not designers understand the result.",
            "Name Figma, and any design-system work, explicitly.",
            "Write \"accessibility\" and the standard (WCAG) if you work to it.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in UX designer postings?",
             "a": "Look for user research, wireframing, prototyping, usability testing, Figma, information architecture, accessibility, design systems, user flows and interaction design. Use the process terms only for work you have done, because an interviewer may ask about it."},
            {"q": "Does my resume matter if I have a strong portfolio?",
             "a": "Yes. Someone may read your resume before they open your portfolio, and a keyword search can only find what the resume says. Use the same project names in both, include quantified outcomes, and put the portfolio link where it is easy to see."},
            {"q": "How do I quantify design work on a resume?",
             "a": "Task success, conversion, drop-off, support tickets, time-on-task: \"redesigned onboarding, raising completion from 61% to 84%\". Research effort counts too: participants interviewed, tests run. One honest number per project is enough."},
        ],
        "related": ["product-manager", "frontend-developer", "business-analyst"],
    },
    "cybersecurity-analyst": {
        "intro": [
            "Look for the frameworks and tools each posting names, such as SIEM, SOC, NIST or ISO 27001. \"Monitoring and responding to threats\" does not say which ones you have worked with, so name them.",
            "List the certifications you hold (Security+, CISSP, CEH) and show results: alerts triaged, dwell time cut, audits passed. Scan your resume against a real security posting to see which terms you are missing.",
        ],
        "categories": {
            "Detection & response": ["SIEM", "SOC", "incident response", "threat intelligence", "IDS/IPS"],
            "Assessment & hardening": ["penetration testing", "vulnerability assessment", "firewall", "encryption", "risk assessment"],
            "Frameworks & compliance": ["NIST", "ISO 27001", "compliance", "audit readiness", "security awareness"],
        },
        "tips": [
            "Name your SIEM and stack: \"tuned Splunk detections, cutting false positives 40%\" shows the tool and your judgment.",
            "List certifications by exact name (CompTIA Security+, CISSP), so they can be found.",
            "Quantify response: mean time to detect/respond, incidents handled per month, audit findings closed.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in cybersecurity postings?",
             "a": "Look for SIEM, SOC, incident response, vulnerability assessment, penetration testing, and the compliance frameworks the organisation answers to (NIST, ISO 27001, SOC 2, PCI DSS). List certifications precisely as titled."},
            {"q": "Can I move into security roles from IT support or networking?",
             "a": "Support and networking roles can include real security work: access management, patching, firewall changes, phishing response. Describe the work you did in security vocabulary (IAM, vulnerability remediation, incident response), and check which certifications the postings you want ask for."},
            {"q": "How do I show security impact without breaching confidentiality?",
             "a": "Use counts and changes, not details: \"triaged 200+ alerts weekly\", \"cut mean time to respond from 4 hours to 45 minutes\", \"closed 30 audit findings ahead of ISO 27001 certification\". The size of the work is clear and the specifics stay internal."},
        ],
        "related": ["cloud-engineer", "devops-engineer", "solutions-architect"],
    },
    "business-analyst": {
        "intro": [
            "\"Business analyst\" can mean process, data or technical work, so check which one the posting describes. Then use its terms where they are true for you: requirements gathering, process mapping, user stories, UAT or SQL.",
            "Cover both halves of the job: working with people (\"requirements gathering\", \"stakeholder management\") and the tools (Jira, SQL, Power BI). Scan your resume against a live BA posting to check both.",
        ],
        "categories": {
            "Analysis craft": ["requirements gathering", "process mapping", "user stories", "UAT", "gap analysis"],
            "Tools & data": ["SQL", "Jira", "Confluence", "Power BI", "Excel", "data analysis"],
            "Ways of working": ["stakeholder management", "Agile", "business intelligence", "workshop facilitation"],
        },
        "tips": [
            "Anchor bullets to the change delivered: \"documented 40 requirements that shaped a £500K system replacement\" beats \"gathered requirements\".",
            "Write \"user stories\" and \"UAT\" explicitly where true.",
            "If you query data yourself, say SQL by name.",
        ],
        "faqs": [
            {"q": "What keywords should a business analyst resume include?",
             "a": "Look for requirements gathering, stakeholder management, user stories, UAT, process mapping, Agile, Jira, SQL and Power BI. Match the kind of BA the posting describes: put SQL and BI tools first for a data role, and requirements and mapping first for a process role."},
            {"q": "Business analyst vs data analyst: which title fits my resume?",
             "a": "Lead with the work the target posting describes. If your days are requirements, workshops, and user stories, the BA vocabulary should dominate; if they are SQL, dashboards, and statistical analysis, you may match data analyst postings more closely. Scan against both and compare scores."},
            {"q": "How do I quantify business analyst work?",
             "a": "Requirements documented, processes mapped, hours or cost the improved process saved, defects caught in UAT, project value delivered: \"mapped a 12-step onboarding process and cut handling time 30%\" is the pattern, with the analysis tied to its outcome."},
        ],
        "related": ["project-manager", "data-analyst", "product-manager"],
    },
    "solutions-architect": {
        "intro": [
            "Show design work as well as delivery: the platforms you chose, the systems you designed, and how you handled scalability, availability and security. If your resume only says \"built\" and \"coded\", add \"designed\" and \"architected\" where that is what you did.",
            "Name your cloud certifications in full, and describe the trade-offs, migrations and stakeholders you dealt with. Scan your resume against a real architect posting to see which design-level terms are missing.",
        ],
        "categories": {
            "Platforms & patterns": ["AWS", "Azure", "GCP", "microservices", "serverless", "API design"],
            "Design vocabulary": ["system design", "cloud architecture", "scalability", "high availability", "security architecture"],
            "Delivery & tooling": ["Terraform", "Kubernetes", "networking", "migration", "cost optimization"],
        },
        "tips": [
            "Write about design: \"architected a multi-region failover design serving 5M users at 99.95% uptime\". It tells the reader what level you work at.",
            "Name professional-level certifications in full: \"AWS Certified Solutions Architect – Professional\".",
            "Show the trade-off: \"chose event-driven over polling, cutting compute cost 35%\" explains a decision as well as its result.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in solutions architect postings?",
             "a": "Look for the platforms (AWS, Azure, GCP), system design, microservices, scalability, high availability, security, API design, and migration. Check for phrases about people too, such as stakeholder management and technical leadership."},
            {"q": "How do I move my resume from engineer to architect?",
             "a": "Describe your most design-heavy work in architecture terms: decisions made, options weighed, systems that outlived you. Keep the engineering evidence, but lead with \"designed\" and \"architected\" where honest."},
            {"q": "Do certifications matter for architect roles?",
             "a": "Check the postings you want. If they name one, such as \"AWS Certified Solutions Architect\" (Associate or Professional), list it by its exact title. A certification does not replace evidence of design work."},
        ],
        "related": ["cloud-engineer", "devops-engineer", "software-engineer"],
    },
    "frontend-developer": {
        "intro": [
            "Name the framework the posting asks for, if you have used it. \"Modern component-based frameworks\" does not tell a reader, or a keyword search, that you know React and TypeScript.",
            "Look beyond the framework too. Postings may also name performance and accessibility terms: Core Web Vitals, WCAG, responsive design. Scan your resume against a real frontend posting to see your term coverage.",
        ],
        "categories": {
            "Core stack": ["React", "TypeScript", "JavaScript", "HTML", "CSS", "Next.js"],
            "Quality & performance": ["accessibility", "responsive design", "testing", "Core Web Vitals", "webpack"],
            "Working practices": ["Git", "REST APIs", "component libraries", "code review", "Agile"],
        },
        "tips": [
            "Quantify the user-facing result: \"cut Largest Contentful Paint from 4.2s to 1.8s\" or \"raised Lighthouse score to 96\".",
            "Name the framework in each role's bullets, not only the skills list: in-context mentions show how you used it.",
            "Say \"accessibility\" and \"WCAG\" if you practise them.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in frontend developer postings?",
             "a": "Look for React, TypeScript, JavaScript, HTML, CSS, a meta-framework (Next.js), testing, responsive design, and accessibility. If the posting names Vue or Angular instead, and you know it, use that name."},
            {"q": "Should I list every framework I have touched?",
             "a": "List what you can interview on. A focused stack with quantified work is clearer than a 20-item list of skills, which makes your strongest matches harder to see."},
            {"q": "How do I quantify frontend work?",
             "a": "Performance (load time, Web Vitals, Lighthouse), conversion on the surfaces you built, accessibility compliance, and adoption of shared components, such as \"built a component library adopted by 4 teams\"."},
        ],
        "related": ["software-engineer", "backend-developer", "ux-designer"],
    },
    "backend-developer": {
        "intro": [
            "Cover three things: the language (Python, Java, Go, Node.js), the data stores around it, and the load your services handled. Name databases and message queues by product: PostgreSQL, MongoDB, Redis, Kafka.",
            "Give the scale: requests per second, records, latency. \"Built APIs\" gives a reader nothing to weigh. \"Designed REST APIs serving 12K requests/minute at p95 under 120ms\" does. Scan yours against a live posting.",
        ],
        "categories": {
            "Languages & runtimes": ["Python", "Java", "Node.js", "Go"],
            "Data & messaging": ["SQL", "PostgreSQL", "MongoDB", "Redis", "message queues"],
            "Services & operations": ["REST APIs", "microservices", "Docker", "AWS", "CI/CD", "testing"],
        },
        "tips": [
            "Attach load numbers: requests/second, dataset size, p95 latency.",
            "Name databases and queues by product: a keyword search for PostgreSQL will not find \"relational databases\".",
            "Show reliability work: \"cut API error rate from 2.1% to 0.3%\".",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in backend developer postings?",
             "a": "Look for a primary language (Python, Java, Node.js, or Go), SQL plus a named database (PostgreSQL, MongoDB), REST APIs, microservices, Docker, a cloud platform, CI/CD, message queues (Kafka, RabbitMQ) and caching (Redis)."},
            {"q": "Does it hurt to know several languages but be expert in one?",
             "a": "No. Lead with your expert language in your summary and strongest bullets, and list the others honestly. Name them all: \"polyglot engineer\" does not say which languages you know."},
            {"q": "How do I show scale if my company was small?",
             "a": "Scale is relative. Use the real numbers you have: \"grew the API from 10 to 400 daily active integrations\", \"processed 3M records nightly on a two-person team\". If you built, deployed, and operated the service end to end, say so."},
        ],
        "related": ["software-engineer", "devops-engineer", "cloud-engineer"],
    },
    "scrum-master": {
        "intro": [
            "List your certifications (CSM, PSM, SAFe) and the methods you use: sprint planning, retrospectives, velocity, Kanban. Then go further than the meetings you ran, and show how the team's delivery changed.",
            "Useful results to show: predictability up, cycle time down, blockers cleared faster. Scan your resume against a real posting to see which methodology and tooling terms you are missing.",
        ],
        "categories": {
            "Framework & ceremonies": ["Scrum", "sprint planning", "retrospectives", "Kanban", "SAFe", "user stories"],
            "Metrics & tooling": ["velocity", "burndown", "Jira", "Confluence", "cycle time"],
            "Coaching craft": ["coaching", "facilitation", "servant leadership", "cross-functional teams", "impediment removal"],
        },
        "tips": [
            "Show what changed for the team: \"raised sprint predictability from 60% to 90% commitment hit-rate over two quarters\".",
            "List certifications by acronym and full name (CSM, Certified ScrumMaster), so either form can be found.",
            "Name the scale: teams coached, team sizes, and whether you worked within SAFe or scaled setups.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in Scrum Master postings?",
             "a": "Look for Scrum, Agile, sprint planning, retrospectives, coaching, facilitation, Jira, velocity, and Kanban, plus the certifications the posting names (CSM, PSM, SAFe). If it mentions SAFe and you have worked with it, say so."},
            {"q": "Scrum Master vs Agile Coach on a resume: which should I use?",
             "a": "Use the title you held, and describe the work in the posting's terms: coaching, facilitation, and team metrics fit both. If you have coached several teams or leaders, say so: it may match an Agile Coach posting more closely."},
            {"q": "How do I quantify Scrum Master impact?",
             "a": "Through the team's numbers: velocity stability, sprint commitment hit-rate, cycle time, defect escape rate, time-to-resolve blockers. For example: \"Cut average blocker resolution from 3 days to same-day by restructuring dependencies with a partner team\"."},
        ],
        "related": ["project-manager", "product-manager", "business-analyst"],
    },
    "machine-learning-engineer": {
        "intro": [
            "Show both halves of the job: the models (PyTorch, TensorFlow, feature engineering) and the systems that run them (MLOps, model deployment, Kubernetes, SageMaker).",
            "If you have worked with LLMs, name the technique: fine-tuning, RAG, inference optimization. Scan your resume against a real ML posting to check your coverage across modelling, infrastructure, and LLM terms.",
        ],
        "categories": {
            "Modeling": ["Python", "PyTorch", "TensorFlow", "deep learning", "NLP", "computer vision", "scikit-learn"],
            "Production ML": ["MLOps", "model deployment", "feature engineering", "AWS SageMaker", "Kubernetes", "Docker"],
            "Emerging": ["LLM", "fine-tuning", "RAG", "inference optimization", "model monitoring"],
        },
        "tips": [
            "Pair model and serving numbers: \"deployed a ranking model serving 30M daily predictions at p99 under 50ms\" covers both halves in one bullet.",
            "Say \"MLOps\" where true (pipelines, CI/CD for models, monitoring).",
            "Quantify model impact in product terms: CTR lift, fraud caught, cost per inference reduced.",
        ],
        "faqs": [
            {"q": "Which keywords should I look for in ML engineer postings?",
             "a": "Look for Python, PyTorch or TensorFlow, MLOps, model deployment, feature engineering, Docker, Kubernetes, and a cloud ML platform (SageMaker, Vertex AI). If the posting mentions fine-tuning, RAG or inference optimization, name the ones you have used."},
            {"q": "ML engineer vs data scientist: how should my resume differ?",
             "a": "Lead an ML engineering resume with production: deployment, serving latency, pipelines, monitoring. Lead a data science resume with analysis and modelling insight. If you do both, follow the posting."},
            {"q": "How do I show LLM experience credibly?",
             "a": "Name the technique and the measured result: \"cut support handling time 40% with a RAG pipeline over 12K internal documents\" or \"reduced inference cost 60% by quantizing and batching\"."},
        ],
        "related": ["data-scientist", "software-engineer", "devops-engineer"],
    },
}

