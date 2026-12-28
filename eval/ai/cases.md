# AI-features eval: input set

40 invented CV and job-ad pairs from the 7 Dec synthetic set. `train` comes from the dev split; `heldout` comes from fresh2 (new ads for a different half of the roles, never tuned on).

| # | id | split | variant | kind | job title |
|---|---|---|---|---|---|
| 1 | train--mismatch--graphic-designer--vs--pen-tester | train | mismatch | mismatch | Penetration Tester |
| 2 | train--mismatch--bookkeeper--vs--ml-engineer | train | mismatch | mismatch | Machine Learning Engineer |
| 3 | train--mismatch--mobile-ios--vs--office-admin | train | mismatch | mismatch | Office Administrator |
| 4 | train--dotnet-developer--strong_literal | train | strong_literal | tech | .NET / C# Developer |
| 5 | train--bookkeeper--strong_literal | train | strong_literal | nontech | Bookkeeper |
| 6 | train--project-manager--strong_literal | train | strong_literal | mixed | IT Project Manager (PRINCE2) |
| 7 | train--network-engineer--strong_literal | train | strong_literal | tech | Network Engineer |
| 8 | train--retail-manager--strong_literal | train | strong_literal | nontech | Store Manager |
| 9 | train--frontend-developer--strong_reworded | train | strong_reworded | tech | Frontend Developer (React) |
| 10 | train--sales-exec--strong_reworded | train | strong_reworded | nontech | Business Development Executive – Packaging Solutions |
| 11 | train--ecommerce-manager--strong_reworded | train | strong_reworded | mixed | E-commerce Manager |
| 12 | train--solutions-architect--strong_reworded | train | strong_reworded | tech | Solutions Architect – Cloud Platforms |
| 13 | train--data-engineer--partial | train | partial | tech | Data Engineer |
| 14 | train--graphic-designer--partial | train | partial | nontech | Graphic Designer |
| 15 | train--sre--partial | train | partial | tech | Site Reliability Engineer |
| 16 | train--site-manager--partial | train | partial | nontech | Site Manager – Residential New Build |
| 17 | train--mobile-ios--partial | train | partial | tech | iOS Developer |
| 18 | train--hr-advisor--partial | train | partial | nontech | HR Advisor |
| 19 | train--devops-engineer--career_changer | train | career_changer | tech | DevOps Engineer |
| 20 | train--care-worker--career_changer | train | career_changer | nontech | Domiciliary Care Worker |
| 21 | train--social-worker--career_changer | train | career_changer | nontech | Children's Social Worker – Assessment and Child Protection Team |
| 22 | train--chef-de-partie--career_changer | train | career_changer | nontech | Chef de Partie |
| 23 | train--events-coordinator--career_changer | train | career_changer | nontech | Events Coordinator |
| 24 | train--staff-nurse--career_changer | train | career_changer | nontech | Registered Staff Nurse – Adult Medical Ward (Band 5) |
| 25 | heldout--mismatch--electrician--vs--backend-developer | heldout | mismatch | mismatch | Backend Developer (Python) |
| 26 | heldout--mismatch--primary-teacher--vs--database-admin | heldout | mismatch | mismatch | Database Administrator (PostgreSQL) |
| 27 | heldout--data-analyst--strong_literal | heldout | strong_literal | tech | Data Analyst |
| 28 | heldout--accountant--strong_literal | heldout | strong_literal | nontech | Management Accountant |
| 29 | heldout--technical-writer--strong_literal | heldout | strong_literal | mixed | Technical Writer |
| 30 | heldout--security-analyst--strong_reworded | heldout | strong_reworded | tech | Security Operations Centre (SOC) Analyst |
| 31 | heldout--customer-service--strong_reworded | heldout | strong_reworded | nontech | Customer Service Advisor – Repairs Contact Centre |
| 32 | heldout--bi-analyst-nhs--strong_reworded | heldout | strong_reworded | mixed | Business Intelligence Analyst (Band 6) – Northern Lakes Ambulance Service NHS Trust |
| 33 | heldout--scrum-master--partial | heldout | partial | tech | Scrum Master – Train Control Software |
| 34 | heldout--warehouse-operative--partial | heldout | partial | nontech | Yard Operative – Forklift (Counterbalance) |
| 35 | heldout--product-manager--partial | heldout | partial | mixed | Digital Product Manager – Resident Services |
| 36 | heldout--it-support--partial | heldout | partial | tech | IT Support Technician (1st/2nd Line) |
| 37 | heldout--qa-automation--career_changer | heldout | career_changer | tech | QA Automation Engineer |
| 38 | heldout--primary-teacher--career_changer | heldout | career_changer | nontech | Class Teacher (Year 3/4 Mixed-Age Class), Fellside CE Primary School |
| 39 | heldout--cloud-engineer--career_changer | heldout | career_changer | tech | Cloud Platform Engineer |
| 40 | heldout--receptionist--career_changer | heldout | career_changer | nontech | Front of House Receptionist – Specialist Orthodontic & Implant Referral Practice |

## 1. train--mismatch--graphic-designer--vs--pen-tester (train, mismatch)

### Job ad

````
Penetration Tester
Halyard Cyber Ltd, Bristol (hybrid, 2 days a week in office), £45,000 to £58,000

Halyard Cyber is a CREST-accredited security consultancy working with financial services, healthcare and public sector clients across the UK. We are growing our testing team and are looking for a Penetration Tester to deliver technical assessments and help clients fix what you find.

What you'll do
- Deliver web application, API and infrastructure penetration tests, both internal and external
- Assess Active Directory environments and identify routes to domain compromise
- Scope engagements with clients and agree rules of engagement
- Write clear, accurate reports with risk-rated findings and practical remediation advice
- Present findings to client technical teams and senior stakeholders on debrief calls
- Develop scripts and tooling to make our testing more efficient
- Mentor junior testers and contribute to our internal methodology

Essential
- At least 2 years' commercial experience delivering penetration tests
- Web application testing against the OWASP Top 10
- Strong working knowledge of Burp Suite Professional
- Infrastructure testing using tools such as Nmap and Metasploit
- Practical experience of Active Directory attack techniques (e.g. Kerberoasting, BloodHound)
- Scripting in Python or Bash
- OSCP or CREST CRT
- Clear technical report writing for both technical and non-technical audiences
- Confident communicating findings to clients
- Eligible for SC clearance (you must have lived in the UK for the last 5 years)

Desirable
- CREST CCT INF or CCT APP
- Cloud security testing in AWS or Azure
- Mobile application testing (Android or iOS)
- Degree in computer science, cyber security or a related subject
- Experience of red team or social engineering engagements

What we offer
- 25 days' holiday plus bank holidays
- Funded certifications and 10 training days a year
- Pension with 6% employer contribution
- Dedicated research time each quarter

To apply, send your CV and a short note about a recent finding you were proud of (sanitised, please).
````

### CV

````
Hannah Whitlock
Graphic Designer | Harrogate, North Yorkshire

PROFILE
Graphic designer with four years' experience as a graphic designer in an agency. Strong working knowledge of Adobe InDesign, Illustrator and Photoshop, with experience preparing print-ready artwork (CMYK, bleed, PDF/X) and working with printers. A good eye for typography and layout, excellent attention to detail and clear communication skills.

EXPERIENCE
Graphic Designer, Northgate Design Studio, York | 2021 – present
- Develop design concepts from client briefs and present them to account managers and clients
- Take on client feedback and manage rounds of amends through to sign-off
- Produce layouts for brochures, annual reports, leaflets and exhibition graphics
- Prepare print-ready artwork and liaise with printers to check proofs
- Work within brand guidelines for more than 15 client brands
- Design social media assets and web banners for campaigns
- Create motion graphics using Adobe After Effects for social campaigns
- Design and prototype web pages in Figma for handover to developers
- Manage time across multiple deadlines, typically 8–10 live projects

Junior Graphic Designer, Pressmark Print & Design, Leeds | 2020 – 2021
- Prepared print-ready artwork for leaflets, posters and signage
- Checked files for CMYK colour, bleed and PDF/X compliance before press
- Supported senior designers with layouts in InDesign

EDUCATION
BA (Hons) Graphic Design, 2:1 – Aire Valley University, 2020

CERTIFICATION
Adobe Certified Professional – Adobe InDesign (2023)

PORTFOLIO
Portfolio showing a range of print and digital work available on request.

SKILLS
Adobe InDesign, Illustrator, Photoshop, After Effects | Figma | Typography and layout | Brand guidelines | Print-ready artwork | Time management
````

## 2. train--mismatch--bookkeeper--vs--ml-engineer (train, mismatch)

### Job ad

````
Machine Learning Engineer
Brightfold Analytics – Manchester (hybrid, 2 days in office)
£60,000–£75,000

Brightfold Analytics builds demand forecasting and pricing tools for UK retailers. Our data science team develops the models. As a Machine Learning Engineer, you will turn those models into reliable production services used by more than 40 retail clients.

What you'll do
- Build, train and optimise machine learning models with our data scientists
- Deploy models to production and monitor their performance, drift and cost
- Develop data and training pipelines that run on AWS
- Package services with Docker and maintain our CI/CD workflows
- Review code and help set engineering standards for the team
- Explain model behaviour and limitations to product managers and client teams

Essential requirements
- Strong Python programming skills
- Hands-on experience with PyTorch or TensorFlow
- Good SQL skills
- Experience deploying machine learning models to production
- Experience with Docker
- Experience with AWS, ideally including SageMaker
- Version control with Git
- Degree in Computer Science, Mathematics, Statistics or a related subject
- At least 3 years' experience in a machine learning engineering or similar role
- Clear communication skills, including explaining technical work to non-technical stakeholders
- Able to collaborate closely with data scientists and engineers

Desirable
- Kubernetes
- MLflow for experiment tracking and model registry
- Apache Spark
- Apache Airflow
- CI/CD pipelines (e.g. GitHub Actions)
- AWS Certified Machine Learning – Specialty
- MSc or PhD in a quantitative subject
- Experience mentoring junior engineers

What we offer
25 days' holiday plus bank holidays, 6% employer pension contribution, a £1,500 annual learning budget and flexible hours.

To apply, send your CV and a short note about a model you have taken to production.
````

### CV

````
Rachel Ormerod
Bookkeeper | Telford

Profile
Bookkeeper with five years' bookkeeping experience, most recently in an accountancy practice managing a portfolio of small business clients. Strong working knowledge of Xero and Sage 50. AAT Level 3 qualified and working towards AAT Level 4. Known for excellent attention to detail and clear, friendly communication with clients by phone and email.

Experience
Bookkeeper, Wenlock Bray Accountants, Telford (2021 to present)
- Maintain the sales ledger and purchase ledger for 35 clients, mostly in Xero
- Carry out weekly and monthly bank reconciliations
- Prepare and submit quarterly VAT returns under Making Tax Digital (MTD)
- Process supplier invoices and receipts using Dext (formerly Receipt Bank)
- Run monthly payroll for 8 clients using BrightPay, including RTI submissions
- Manage my own workload and meet deadlines for VAT quarters and month-end
- First point of contact for client bookkeeping queries

Accounts Assistant, Corvedale Timber Supplies Ltd, Ludlow (2019 to 2021)
- Purchase ledger processing and supplier payment runs in Sage 50
- Bank reconciliations and petty cash
- Month-end reports in Microsoft Excel using VLOOKUP and pivot tables

Qualifications
AAT Level 3 Advanced Diploma in Accounting, 2020
AAT Level 4 Professional Diploma, working towards, due 2025
Xero Advisor Certification

Skills
Xero, Sage 50, BrightPay, Dext, Microsoft Excel (VLOOKUP, pivot tables)
Sales and purchase ledger, bank reconciliations, VAT returns, payroll

Other
Full UK driving licence
````

## 3. train--mismatch--mobile-ios--vs--office-admin (train, mismatch)

### Job ad

````
Office Administrator
Harbourline Facilities Ltd – Ipswich
Full time, 37.5 hours, Monday to Friday | £24,000–£26,500

Harbourline Facilities is a family-run building maintenance company serving schools and offices across Suffolk. We are looking for an Office Administrator to keep our busy head office running smoothly and to support our directors and field engineers.

Key responsibilities
- Answer phone calls and emails, dealing with client enquiries and passing on messages
- Manage diaries for the directors and book engineer appointments
- Enter job sheets, timesheets and client details onto our database and keep records up to date
- Prepare letters, quotes and reports in Microsoft Word and maintain spreadsheets in Excel
- Process supplier invoices and match them to purchase orders
- Order office supplies and look after the reception area
- File and archive paper and digital documents in line with GDPR
- Support the Office Manager with ad hoc projects

Essential requirements
- At least 2 years' experience in an office administration role
- Proficient in Microsoft Office, including Word, Excel and Outlook
- Experience of diary and calendar management
- Accurate data entry and record keeping
- GCSEs (or equivalent) in English and Maths at grade 4/C or above
- Excellent written and verbal communication skills
- Strong organisational skills and the ability to prioritise your workload
- High attention to detail
- Understanding of GDPR and handling confidential information

Desirable
- Experience using Xero or Sage accounting software
- Experience processing invoices or working on a purchase ledger
- Level 3 qualification in Business Administration (NVQ or apprenticeship)
- Experience using Microsoft Teams or SharePoint
- A team player who is happy to help colleagues at busy times
- Full UK driving licence (occasional trips to client sites)

What we offer
- 25 days' holiday plus bank holidays
- Free on-site parking
- Company pension scheme
- Ongoing training and development

To apply, send your CV and a short covering note to our Office Manager. Closing date: 28 March.
````

### CV

````
Priya Kalsi
iOS Developer | Harrogate

Profile
iOS developer with 5 years of commercial iOS development experience building consumer apps in Swift. Comfortable with SwiftUI and UIKit, modern Swift concurrency (async/await) and unit and UI testing with XCTest. Clear communication with designers and non-technical stakeholders.

Experience
Senior iOS Developer, Brightwell Mobile, Leeds - 2021 to present
- Built new features in SwiftUI and maintained legacy UIKit screens for a banking app with 400,000 users
- Migrated the networking layer to async/await; consumed RESTful APIs and parsed JSON with Codable
- Wrote unit and UI tests with XCTest, raising coverage from 40% to 75%
- Set up CI/CD using Fastlane and GitHub Actions
- Used Core Data for offline storage and Combine for form validation
- Improved accessibility with VoiceOver labels and Dynamic Type support
- Mentoring junior developers: supported two graduates through their first year
- Worked in an Agile/Scrum team with two-week sprints

iOS Developer, Pennine Apps, Bradford - 2019 to 2021
- Shipped three apps to the App Store, including a ticketing app rated 4.7
- Used Git version control with a pull request workflow
- Presented sprint demos to clients and non-technical stakeholders

Education
BSc (Hons) Computer Science, 2:1, Northdale University, 2019

Skills
Swift, SwiftUI, UIKit, async/await, XCTest, RESTful APIs, JSON, Git, Combine, Core Data, Fastlane, GitHub Actions, Xcode
````

## 4. train--dotnet-developer--strong_literal (train, strong_literal)

### Job ad

````
Software Developer (.NET / C#) - Harbourline Freight Systems, Leeds (hybrid, 2 days in office)
£45,000-£55,000 + benefits

Harbourline Freight Systems builds the booking and tracking platform used by over 300 UK hauliers and freight forwarders. We are growing our platform team and want a .NET developer to help modernise our core services and build new APIs for customers and partners.

What you'll do
- Design, build and maintain RESTful APIs using ASP.NET Core
- Write clean, testable C# code and unit tests for new and existing features
- Work with SQL Server databases, writing and optimising T-SQL queries and stored procedures
- Use Entity Framework Core for data access and migrations
- Take part in code reviews through pull requests in Git
- Work in a Scrum team with two-week sprints, contributing to planning and retrospectives
- Help explain technical options and trade-offs to product owners and customer support colleagues

Essential requirements
- At least 3 years' commercial software development experience
- Strong C# skills
- Experience with .NET 6 or later (.NET Core)
- Building RESTful Web APIs with ASP.NET Core
- Entity Framework Core
- SQL Server and T-SQL
- Unit testing with xUnit or NUnit
- Git version control, including pull-request code review
- Experience working in an Agile (Scrum) team
- Clear communication with non-technical colleagues

Desirable
- Microsoft Azure (App Service, Azure Functions, Service Bus)
- CI/CD pipelines using Azure DevOps or GitHub Actions
- Docker
- Front-end experience with Blazor or Angular
- Microsoft Certified: Azure Developer Associate (AZ-204)
- A degree in Computer Science or a related subject
- Experience mentoring junior developers

What we offer
25 days' holiday plus bank holidays, 6% matched pension, a £1,000 annual training budget with paid certification exams, and a hybrid working pattern agreed with your team.

To apply, send your CV and a short note about a project you're proud of.
````

### CV

````
Daniel Okafor
Leeds | daniel.okafor@example.com | 07700 900123

Profile
.NET developer with 5 years' commercial software development experience building RESTful Web APIs with ASP.NET Core and C#. Comfortable working in an Agile (Scrum) team and known for clear communication with non-technical colleagues.

Experience
Software Developer, Kestrelgate Payments, Leeds - 2021 to present
- Build and maintain RESTful Web APIs with ASP.NET Core on .NET 8, migrated from .NET 6.
- Use Entity Framework Core for data access and migrations against SQL Server; write and optimise T-SQL queries and stored procedures.
- Write unit tests with xUnit and NUnit; keep coverage above 80% on core services.
- Git version control with pull-request code review for every change.
- Work in a Scrum team with two-week sprints; lead retrospectives.
- Deploy to Microsoft Azure (App Service, Azure Functions, Service Bus) using CI/CD pipelines in Azure DevOps.
- Containerise services with Docker for local development and testing.
- Mentoring junior developers: two graduates onboarded in 2023.
- Present technical options to product owners and customer support colleagues.

Junior Developer, Brightwell Retail Systems, Bradford - 2019 to 2021
- C# development on an internal stock system; front-end pages in Blazor.
- Wrote T-SQL reports for the finance team.

Education
BSc (Hons) Computer Science, University of Huddersfield, 2019

Skills
C#, .NET 6/.NET 8, ASP.NET Core, Entity Framework Core, SQL Server, T-SQL, xUnit, NUnit, Git, Microsoft Azure, Azure DevOps, Docker, Blazor, Scrum
````

## 5. train--bookkeeper--strong_literal (train, strong_literal)

### Job ad

````
Bookkeeper
Harrowfield & Pike Chartered Accountants, Shrewsbury (hybrid, 3 days in office)
£26,000 to £30,000 depending on experience | Full time, 37.5 hours

Harrowfield & Pike is a friendly, eight-person accountancy practice serving sole traders, partnerships and small limited companies across Shropshire. We are looking for an experienced Bookkeeper to join our client services team and look after a portfolio of around 40 clients.

Responsibilities
- Maintain sales and purchase ledgers for a portfolio of small business clients
- Carry out weekly and monthly bank reconciliations
- Prepare and submit quarterly VAT returns under Making Tax Digital
- Process supplier invoices and receipts, chasing missing paperwork where needed
- Prepare month-end management information for the accounts team
- Run payroll for a small number of clients
- Be the first point of contact for clients' day-to-day bookkeeping queries

Essential
- At least two years' bookkeeping experience
- Strong working knowledge of Xero
- Sales ledger and purchase ledger processing
- Bank reconciliations
- Preparing VAT returns under Making Tax Digital (MTD)
- Good Microsoft Excel skills, including VLOOKUP and pivot tables
- AAT Level 3 or equivalent qualification
- Excellent attention to detail
- Ability to manage your own workload and meet deadlines
- Clear, friendly communication with clients by phone and email

Desirable
- AAT Level 4, or working towards it
- Experience with Sage 50
- Payroll experience, ideally using BrightPay, including RTI submissions
- Experience using Dext (formerly Receipt Bank)
- Knowledge of the Construction Industry Scheme (CIS)
- Previous experience in an accountancy practice
- Full UK driving licence (occasional client visits)

What we offer
- 25 days' holiday plus bank holidays
- Paid AAT study support
- A pension with 5% employer contribution
- Free parking and flexible start times

To apply, send your CV and a short covering note to our practice manager.
````

### CV

````
Rachel Ormerod
Bookkeeper | Telford

Profile
Bookkeeper with five years' bookkeeping experience, most recently in an accountancy practice managing a portfolio of small business clients. Strong working knowledge of Xero and Sage 50. AAT Level 3 qualified and working towards AAT Level 4. Known for excellent attention to detail and clear, friendly communication with clients by phone and email.

Experience
Bookkeeper, Wenlock Bray Accountants, Telford (2021 to present)
- Maintain the sales ledger and purchase ledger for 35 clients, mostly in Xero
- Carry out weekly and monthly bank reconciliations
- Prepare and submit quarterly VAT returns under Making Tax Digital (MTD)
- Process supplier invoices and receipts using Dext (formerly Receipt Bank)
- Run monthly payroll for 8 clients using BrightPay, including RTI submissions
- Manage my own workload and meet deadlines for VAT quarters and month-end
- First point of contact for client bookkeeping queries

Accounts Assistant, Corvedale Timber Supplies Ltd, Ludlow (2019 to 2021)
- Purchase ledger processing and supplier payment runs in Sage 50
- Bank reconciliations and petty cash
- Month-end reports in Microsoft Excel using VLOOKUP and pivot tables

Qualifications
AAT Level 3 Advanced Diploma in Accounting, 2020
AAT Level 4 Professional Diploma, working towards, due 2025
Xero Advisor Certification

Skills
Xero, Sage 50, BrightPay, Dext, Microsoft Excel (VLOOKUP, pivot tables)
Sales and purchase ledger, bank reconciliations, VAT returns, payroll

Other
Full UK driving licence
````

## 6. train--project-manager--strong_literal (train, strong_literal)

### Job ad

````
IT Project Manager (PRINCE2)
Northvale Homes Group - Wakefield (hybrid, 2 days a week in the office)
Salary: £48,000 - £54,000 plus pension

Northvale Homes Group is a not-for-profit housing association providing 14,000 homes across West Yorkshire. Our Digital Services team is midway through a three-year modernisation programme. We are looking for an IT Project Manager to lead a portfolio of infrastructure and business system projects.

About the role
You will run projects from initiation through to closure using PRINCE2. You will work with in-house technical teams, business leads and external suppliers. Current projects include:
- replacing our housing management system
- moving remaining on-premise services to Microsoft Azure
- rolling out new mobile working tools for repairs operatives

Responsibilities
- Produce Project Initiation Documents, plans and business cases, and keep them up to date
- Build and maintain project schedules in Microsoft Project
- Own RAID logs and escalate risks and issues to the Project Board
- Manage project budgets, including forecasting and reporting monthly variances to Finance
- Manage suppliers against contracts and statements of work
- Produce highlight and exception reports for the Digital Programme Board
- Work closely with service managers to plan business change and training

Essential
- PRINCE2 Practitioner certification
- At least 3 years' experience managing IT projects end to end
- Experience managing project budgets of up to £500k
- Risk and issue management using RAID logs
- Microsoft Project or a similar scheduling tool
- Strong stakeholder management, including with senior leaders
- Experience managing third-party suppliers
- Clear written and verbal communication skills

Desirable
- Experience of Agile delivery (e.g. Scrum)
- Jira and Confluence
- Degree in computing or a related subject
- Experience of cloud migration (Microsoft 365 or Azure)
- Experience in housing or the wider public sector
- ITIL 4 Foundation

What we offer
- 27 days' holiday plus bank holidays
- 8% employer pension contribution
- Funded professional development, including certification renewals

To apply, send your CV and a short covering letter telling us which project you are proudest of and why.
````

### CV

````
RACHEL THORNBURY
IT Project Manager | Leeds | Phone and email on request

PROFILE
PRINCE2 Practitioner certified IT Project Manager with 7 years' experience managing IT projects end to end in the public sector. I bring strong stakeholder management and clear written and verbal communication skills. I have a track record of delivering infrastructure and business system projects on time and within budget.

EXPERIENCE
IT Project Manager - Calderbrook Borough Council, Halifax (2019 - present)
- Manage IT projects end to end using PRINCE2, from Project Initiation Document to closure
- Manage project budgets of up to £500k, with monthly forecasting and variance reporting to Finance
- Maintain RAID logs and lead risk and issue management, escalating to the Project Board
- Build and maintain project schedules in Microsoft Project
- Led cloud migration of 2,200 users to Microsoft 365 and moved file servers to Azure
- Managed third-party suppliers against contracts and statements of work
- Stakeholder management with senior leaders, including directors and elected members

Project Coordinator - Ridgeway Health Partnership, Bradford (2016 - 2019)
- Supported Agile delivery of a patient booking app using Scrum, in a team of 8
- Maintained Jira boards and Confluence documentation
- Produced highlight reports and exception reports for the Project Board

EDUCATION
BSc (Hons) Computing - Northern Pennine University (2016)

CERTIFICATIONS
PRINCE2 Practitioner (2018)
AgilePM Foundation (2020)

SKILLS
Microsoft Project, Jira, Confluence, RAID logs, stakeholder management, supplier management, Microsoft 365, Azure
````

## 7. train--network-engineer--strong_literal (train, strong_literal)

### Job ad

````
Network Engineer
Harbourline Networks – Leeds (hybrid, with travel to client sites)
£40,000–£48,000 + on-call allowance

Harbourline Networks is a managed service provider supporting around 60 clients across Yorkshire, from multi-site retailers to housing associations. We are growing our infrastructure team and looking for a Network Engineer to design, deploy and support client networks.

What you'll do
- Configure, deploy and maintain Cisco routers and switches across client LAN and WAN estates
- Build and troubleshoot site-to-site IPsec VPNs and remote access
- Manage firewall rules and policies on Palo Alto and Fortinet devices
- Monitor network health using PRTG and SolarWinds, responding to alerts and escalated tickets
- Plan and carry out changes, including out-of-hours maintenance windows
- Produce clear documentation, network diagrams and change records
- Explain issues and fixes to client contacts and our service desk

Essential
- At least 3 years' experience in a network engineering or network support role
- Strong hands-on experience with Cisco routing and switching (IOS / IOS-XE)
- Working knowledge of routing protocols, specifically BGP and OSPF
- Layer 2 switching: VLANs, trunking and Spanning Tree Protocol (STP)
- Firewall configuration on Palo Alto or Fortinet FortiGate
- Site-to-site IPsec VPN configuration and troubleshooting
- CCNA certification (current)
- Experience with network monitoring tools such as PRTG or SolarWinds
- Clear written and verbal communication skills
- A methodical, logical approach to problem-solving and troubleshooting
- Full UK driving licence (regular travel to client sites)

Desirable
- CCNP Enterprise or working towards it
- Python scripting or Ansible for network automation
- Wireless networking experience with Cisco Meraki or Aruba
- SD-WAN deployment experience
- Degree in computer science, networking or a related subject
- ITIL Foundation
- Azure networking (VNets, NSGs, ExpressRoute)

What we offer
25 days' holiday plus bank holidays, a £1,500 annual training budget with paid exam fees, pension matched to 5%, and a 1-in-6 on-call rota with a flat weekly allowance.

To apply, send your CV to our recruitment team quoting reference NE-24.
````

### CV

````
Daniel Pryce
Network Engineer | Wakefield | daniel.pryce@example.com

Profile
Network Engineer with 5 years' experience in network engineering and network support roles. CCNA certified, with strong hands-on experience with Cisco routing and switching, BGP and OSPF, and firewall configuration on Palo Alto and Fortinet FortiGate. Methodical, logical approach to problem-solving and troubleshooting, with clear written and verbal communication skills.

Experience
Network Engineer – Calderbrook IT Services, Wakefield (2021–present)
- Configure, deploy and maintain Cisco routers and switches (IOS / IOS-XE) for 40 client sites
- Run BGP to two ISPs and OSPF across the internal WAN
- Layer 2 switching: VLANs, trunking and Spanning Tree Protocol (STP) design and fault-finding
- Firewall configuration on Palo Alto PA-series and Fortinet FortiGate
- Site-to-site IPsec VPN configuration and troubleshooting between branch offices
- Monitor networks with PRTG and SolarWinds, responding to alerts and escalated tickets
- Deployed SD-WAN for a 12-site retail client
- Wrote Python scripting and Ansible playbooks for network automation of config backups

Network Support Engineer – Northgate Data Ltd, Leeds (2019–2021)
- Supported wireless networking on Cisco Meraki and Aruba
- Produced documentation, network diagrams and change records
- Carried out out-of-hours maintenance windows
- Explained issues and fixes to client contacts and the service desk

Certifications
- CCNA (current, renewed 2023)
- ITIL Foundation

Education
BSc (Hons) Computer Networking – Northfield University (2015–2018)

Other
Full UK driving licence
````

## 8. train--retail-manager--strong_literal (train, strong_literal)

### Job ad

````
Store Manager - Hollins & Webb Home, Shrewsbury
Full time, 40 hours per week | £32,000 - £36,000 plus bonus

Hollins & Webb Home is an independent homeware and kitchenware retailer with 24 stores across the Midlands and Wales. We are looking for a Store Manager to lead our busy Shrewsbury town centre store and its team of 14 colleagues. You will be responsible for the commercial performance of the store, the development of your team and the experience every customer has when they walk through the door.

Key responsibilities
- Drive sales and deliver against weekly and monthly KPIs, including sales, average transaction value and conversion
- Manage the store P&L and control costs, including the wage budget
- Plan rotas and labour scheduling to match trading patterns
- Oversee stock control and inventory management, including deliveries, stock counts and shrinkage reduction
- Maintain high standards of visual merchandising, working to head office planograms
- Recruit, train and develop your team, carrying out one-to-ones and appraisals
- Ensure the store complies with health and safety requirements and company procedures
- Resolve customer complaints and escalated queries
- Produce weekly sales reports for your Area Manager

Essential requirements
- At least 2 years' experience as a Store Manager or Assistant Store Manager in retail
- Proven track record of hitting sales targets and KPIs
- Experience managing a store P&L and budgets, including the wage budget
- Rota planning and labour scheduling
- Stock control and inventory management, including stock counts and shrinkage reduction
- Visual merchandising, including working to planograms
- Experience recruiting, training and developing a team
- Good working knowledge of health and safety compliance in a store environment
- Strong communication skills
- Flexibility to work weekends and bank holidays
- GCSE English and Maths at grade C/4 or above

Desirable
- IOSH Managing Safely certificate
- Experience using EPOS systems
- Confident using Microsoft Excel for sales reporting
- CMI Level 3 or Level 5 management qualification, or a Retail Leadership apprenticeship
- Full UK driving licence (for occasional visits to other stores)
- Experience handling customer complaints
- First Aid at Work certificate

What we offer
33 days' holiday including bank holidays, 25% staff discount, quarterly bonus scheme, company pension and a clear route to Area Manager for those who want it.

To apply, send your CV to our recruitment team. We review applications as they arrive, so early applications are encouraged.
````

### CV

````
Rachel Ashdown
Telford | rachel.ashdown@example.com | 07700 900412

Profile
Retail Store Manager with 6 years' management experience in homeware and lifestyle retail. Proven track record of hitting sales targets and KPIs, with strong communication skills and a hands-on approach to developing teams. Fully flexible to work weekends and bank holidays.

Experience
Store Manager - Brightwell Living, Telford (2021 - present)
- Lead a team of 16 in a £2.1m turnover store
- Manage the store P&L and budgets, including the wage budget, finishing 3% under budget in 2023
- Rota planning and labour scheduling around peak trading and seasonal events
- Stock control and inventory management: deliveries, quarterly stock counts and shrinkage reduction from 1.8% to 0.9%
- Visual merchandising to head office planograms, scoring 95%+ on area visits
- Recruiting, training and developing a team; promoted two supervisors to Assistant Store Manager
- Health and safety compliance: risk assessments, fire checks and incident reporting
- Handle customer complaints and escalated queries
- Weekly sales reporting in Microsoft Excel

Assistant Store Manager - Fernley Kitchen & Home, Wolverhampton (2018 - 2021)
- Delivered KPIs on sales, average transaction value and conversion, beating target 9 months out of 12 in 2020
- Ran the store in the manager's absence
- Trained new starters on EPOS systems and till procedures

Sales Assistant - Fernley Kitchen & Home (2016 - 2018)

Education and Training
- IOSH Managing Safely certificate (2022)
- First Aid at Work certificate (2023)
- GCSEs: 9 including English (C) and Maths (B), Madeley Academy

Additional
- Full UK driving licence
````

## 9. train--frontend-developer--strong_reworded (train, strong_reworded)

### Job ad

````
Frontend Developer (React)
Brightwell Digital – Leeds (hybrid, 2 days a week in the office) – £38,000 to £48,000

Brightwell Digital builds booking and customer portal software for independent gyms and leisure centres across the UK. More than 400 sites use our apps to manage classes, memberships and payments. We're growing our product team and are looking for a Frontend Developer to help build and improve the React applications our customers use every day.

What you'll do
- Build new features in our React and TypeScript web apps, from design through to release
- Turn Figma designs into responsive, accessible interfaces
- Integrate with our REST APIs alongside the backend team
- Write unit tests and take part in code reviews
- Help improve page performance and load times
- Contribute to our shared component library
- Join sprint planning and help shape how features are delivered

Essential
- At least 2 years' commercial experience as a frontend developer
- Strong experience with React
- TypeScript
- Modern JavaScript (ES6+)
- HTML5 and CSS3, including responsive design
- State management with Redux or React Query
- Unit testing with Jest and React Testing Library
- Git, including working with pull requests
- Building accessible interfaces to WCAG 2.1 AA
- Consuming REST APIs
- Clear communication with designers and backend developers
- Attention to detail

Desirable
- Next.js
- End-to-end testing with Cypress or Playwright
- CI/CD pipelines, ideally GitHub Actions
- Working from designs in Figma
- Storybook, or experience contributing to a design system
- Performance optimisation, including Core Web Vitals
- Experience working in an Agile/Scrum team
- Degree in Computer Science or a related subject

What we offer
- 25 days' holiday plus bank holidays
- £1,000 yearly learning budget
- Company pension with 5% employer contribution
- Flexible hours around core time of 10am to 3pm
- Free membership at any partner gym

To apply, send your CV and, if you have one, a link to your GitHub or portfolio. We read every application and aim to reply within two weeks.
````

### CV

````
Tom Okafor
Front-End Engineer – Bristol
Portfolio and references on request

About me
Front-end engineer, 5 yrs shipping React SPAs for e-commerce and SaaS companies. I like working closely with designers and the API folks so nothing gets lost between the mock-up and the live site. Careful and accurate – usually the one who spots the 2px misalignment before it ships.

Tech
React (hooks, context), TS, JS (ES2020), Next, Redux Toolkit, Jest + RTL, Playwright, Sass, semantic markup, a11y, GitHub, GitHub Actions, Lighthouse, Figma

Work
Senior Front-End Engineer – Kestrel Commerce, Bristol (2021 – now)
- Rebuilt the checkout in Next + TS; cut LCP from 4.1s to 1.9s and fixed CLS issues flagged by Lighthouse
- Moved our global store over to Redux Toolkit
- Hooked the UI up to the backend team's RESTful endpoints for products, basket and orders
- Ran a11y audits against WCAG AA using axe and screen readers, then fixed what we found
- Set up a Playwright e2e suite that runs in GitHub Actions on every PR

Front-End Developer – Lumen Software, Bath (2019 – 2021)
- Built mobile-first layouts with semantic markup and Sass
- Wrote unit tests with Jest + RTL and kept coverage above 80%
- Two-week sprints with stand-ups and retros (Scrum)
- Paired with designers in Figma and with backend devs to agree API contracts
- Reviewed teammates' PRs and kept our GitHub branches tidy

Education
BSc Software Engineering, Severnside University (2015 – 2019)

Other
Run a small meetup for local front-end devs; enjoy climbing.
````

## 10. train--sales-exec--strong_reworded (train, strong_reworded)

### Job ad

````
Business Development Executive – Packaging Solutions
Harrowfield Packaging Ltd – Leicester (field-based, East Midlands)
£28,000–£32,000 basic + uncapped commission (OTE £45,000), company car, 25 days' holiday

Harrowfield Packaging supplies corrugated boxes, protective packaging and pallet wrap to manufacturers, wholesalers and e-commerce businesses across the Midlands. We are growing our field sales team and need a Business Development Executive to win new trade customers and grow existing accounts.

Key responsibilities
- Identify and win new business through cold calling, networking and LinkedIn outreach
- Arrange and run face-to-face meetings with operations, warehouse and procurement managers
- Present tailored packaging proposals and negotiate pricing and contract terms
- Manage your sales pipeline and log all activity in our CRM (HubSpot)
- Develop and grow a portfolio of existing key accounts
- Achieve monthly and quarterly sales targets
- Produce weekly sales forecasts and activity reports for the Sales Manager
- Attend occasional trade shows

Essential requirements
- At least 2 years' experience in a B2B sales role
- Proven track record of new business development, including cold calling
- Experience managing a sales pipeline in a CRM system such as Salesforce or HubSpot
- Track record of meeting or exceeding sales targets
- Strong negotiation skills
- Excellent communication and presentation skills
- Self-motivated and able to work independently
- Full UK driving licence

Desirable
- Experience selling in the packaging, manufacturing or distribution sectors
- Key account management experience
- Good working knowledge of Microsoft Excel
- A recognised sales qualification, such as the ISMM Level 3 Certificate in Sales
- Knowledge of consultative selling methods such as SPIN Selling
- A degree in business or a related subject
- Experience using LinkedIn Sales Navigator

What we offer
Full product training, a supportive team, a clear route to Senior Account Manager and a fully expensed company car.

To apply, send your CV and a short covering note to our recruitment team.
````

### CV

````
PRIYA NANDRA
Coalville, Leicestershire

ABOUT ME
Field sales rep with 4 yrs selling to trade customers, mostly in wholesale distribution of catering disposables. I like finding new customers, getting in front of decision-makers and closing deals. Own car.

WORK HISTORY
Territory Sales Rep — Fenmoor Catering Disposables, Leicester (Mar 2020–present)
- Outbound prospecting by phone and door-knocking on industrial estates; opened 45 new trade customers
- Hit 112% of quota in FY23 and 105% in FY24
- Kept every lead, call and quote up to date in HubSpot
- Looked after our 30 biggest customers, growing their spend by 22%
- Agreed prices, rebates and payment terms with buyers and procurement teams
- Pitched to buying groups and ran product demos at customer sites
- Planned my own week across Leics, Notts and Derbys with little supervision
- Needs-based, question-led selling: find out the customer's problem before proposing anything
- Used LI Sales Nav to find and message warehouse managers

Telesales Advisor — Brightline Wholesale, Hinckley (2018–2020)
- Took and chased orders from cafés and caterers
- Built price comparison spreadsheets in Excel with pivot tables and lookups

EDUCATION
A levels: Business (B), English (C), Maths (C)

OTHER
Full clean UK licence
````

## 11. train--ecommerce-manager--strong_reworded (train, strong_reworded)

### Job ad

````
E-commerce Manager
Hollowbrook Home & Garden, Harrogate (hybrid, 3 days in office)
Full time, permanent, £42,000 - £48,000

Hollowbrook Home & Garden is an independent retailer of outdoor furniture, planters and garden accessories, with two shops in North Yorkshire and a growing online business. Online sales now make up 55% of our turnover, and we are looking for an E-commerce Manager to own the website and drive profitable growth.

You will report to the Commercial Director and work closely with our buying, warehouse and customer service teams.

Key responsibilities
- Manage the day-to-day running of our online store, including product launches, merchandising and promotions
- Plan and optimise paid search and paid social campaigns
- Run email marketing, including automated flows and weekly campaigns
- Improve organic visibility through SEO
- Manage the online trading budget and report weekly on KPIs such as conversion rate, average order value and return on ad spend
- Use web analytics to spot problems and opportunities on the site
- Brief and manage external agencies and freelancers

Essential requirements
- At least 3 years' experience managing an e-commerce website
- Hands-on experience with Shopify (ideally Shopify Plus)
- Confident user of Google Analytics 4 (GA4)
- Experience running paid search and paid social campaigns (Google Ads, Meta Ads)
- Email marketing experience using Klaviyo
- Good working knowledge of SEO
- Experience managing an online trading budget and reporting on KPIs such as conversion rate and average order value
- Strong communication skills and the ability to work with stakeholders across the business
- Excellent attention to detail

Desirable
- Degree in marketing, business or a related subject
- Google Ads certification
- Experience of A/B testing and conversion rate optimisation (CRO)
- Experience selling on Amazon (Seller Central)
- Line management experience
- Basic HTML/CSS

What we offer
- 25 days' holiday plus bank holidays
- Staff discount of 30%
- Annual performance bonus
- Hybrid working and free parking

To apply, please send your CV and a short covering note explaining what you would change first on our website.
````

### CV

````
TOM OKAFOR
York

ABOUT ME
Online trading lead with 5+ years running DTC web shops for food and drink brands. I like turning numbers into clear actions and getting the basics right every day.

WORK HISTORY
Head of Online, Ridgeway Pantry, York (2021 - now)
- Run the brand's Shopify+ store (around £2.5m turnover a year).
- Own the digital P&L (c. £350k spend) and report on CVR, AOV and ROAS every Monday.
- Run PPC and paid social through Google Ads and Facebook/Instagram ads.
- Set up welcome, browse-abandon and winback flows plus weekly newsletters in Klaviyo.
- Organic search: keyword research, on-page fixes and site speed work, taking non-brand clicks up 40%.
- Split-tested checkout and landing pages, lifting CVR from 1.9% to 2.6%.
- Managed two e-com execs and a freelance designer.
- Worked closely with buying, ops and our agency to keep launches on track.

Digital Marketing Exec, Copperkettle Coffee, Selby (2019 - 2021)
- Built GA4 dashboards and Looker Studio reports for the leadership team.
- Looked after the online shop day to day: uploads, promos, stock levels.
- Careful and accurate with pricing, promo codes and product data - no pricing errors in two Black Fridays.

EDUCATION
BA Business & Marketing (2019)

CERTS
Google Ads Search certified

TOOLS
Shopify+, GA4, Looker Studio, Google Ads, Meta, Klaviyo, Screaming Frog, Excel
````

## 12. train--solutions-architect--strong_reworded (train, strong_reworded)

### Job ad

````
Solutions Architect – Cloud Platforms
Harrowgate Digital, Leeds (hybrid, 2 days a week in office)
£75,000–£90,000 + benefits

Harrowgate Digital builds and runs cloud platforms for clients in retail, logistics and the public sector. We are looking for a Solutions Architect to turn client requirements into secure, scalable designs and to guide our delivery teams from discovery through to go-live.

What you'll do
- Lead technical discovery with clients and translate business needs into solution designs
- Design cloud architectures on AWS, balancing cost, performance, security and operability
- Produce solution design documents, C4 diagrams and architecture decision records (ADRs)
- Define API and integration approaches, including REST APIs and event-driven patterns
- Set standards for infrastructure as code and containerised workloads
- Review designs for security and data protection, including GDPR
- Work alongside engineers, testers and delivery managers to keep builds aligned with the design
- Support the sales team with technical input on proposals and bids

Essential requirements
- At least 5 years in software engineering or cloud infrastructure, including 2 or more years in a solutions architect or technical lead role
- Hands-on experience with AWS (for example EC2, Lambda, RDS, S3 and VPC networking)
- Infrastructure as code using Terraform
- Experience with Docker and Kubernetes
- API and integration design, including REST APIs and event-driven architecture
- Writing architecture documentation: solution designs, C4 diagrams and architecture decision records
- Cloud security knowledge, including IAM, encryption and GDPR
- Ability to explain technical options clearly to non-technical stakeholders

Desirable
- AWS Certified Solutions Architect (Associate or Professional)
- TOGAF certification
- Experience with Microsoft Azure
- CI/CD pipelines, for example GitHub Actions or Azure DevOps
- Pre-sales or bid support experience
- Degree in Computer Science or a related subject
- Mentoring engineers

What we offer
25 days' holiday plus bank holidays, a £2,000 annual training budget, paid certification exams, private medical cover and a 6% matched pension.

To apply, send your CV and a short note about a solution you designed and what you would change about it now.
````

### CV

````
AISHA RAHMAN
Cloud Architect | Manchester | aisha.r@example.com

SUMMARY
Cloud architect with 10 years in tech: started as a backend dev, then platform engineering, and for the last 3 years designing systems end to end for clients. Happy in a room with finance directors or engineers and good at putting trade-offs in plain English.

EXPERIENCE
Lead Cloud Architect – Pennine Data Works, Manchester (2021–present)
- Own the target design for client platforms on Amazon Web Services: EC2, Lambda, Postgres on RDS, S3 and VPCs
- Write HLDs and LLDs, draw system context and container diagrams, and keep a decision log for every significant choice
- Design APIs (OpenAPI/REST) and async messaging with Kafka and SQS
- All environments provisioned with TF modules; I review every pull request touching infra
- Threat-model designs: least-privilege IAM roles, KMS encryption at rest and in transit, DPIAs for personal data under UK data protection law
- Walked board members through options and costs so they could make the call
- Coached two junior devs through their first design reviews
- Moved a client workload from Azure to AWS

Platform Engineer – Ravelin Cloud, Stockport (2017–2021)
- Ran containerised services on K8s (EKS and AKS), wrote Helm charts and Dockerfiles
- Built deployment pipelines in GH Actions
- Tech lead for a squad of six from 2019

Backend Developer – Coldharbour Software, Bolton (2014–2017)
- Node.js and Go services, mostly order and payments APIs

EDUCATION
BSc Comp Sci, University of Salford, 2014

CERTS
AWS SA Pro (2023)
CKA (2020)
````

## 13. train--data-engineer--partial (train, partial)

### Job ad

````
Data Engineer
Northgate Ledger - Leeds (hybrid, 2 days a week in the office)
Salary: £50,000-£60,000 plus 8% pension and 27 days' holiday

Northgate Ledger provides payments and reconciliation software to UK credit unions and small lenders. Our data team of six builds the platform behind finance reporting, fraud monitoring and customer analytics. We are moving more of our batch workloads onto a modern AWS stack, and we are looking for a Data Engineer to help us do it well.

What you'll do
- Design, build and maintain ETL/ELT pipelines that bring data from our transactional databases and third-party APIs into Amazon Redshift
- Write and schedule workflows in Apache Airflow
- Build and test data models in dbt, following dimensional modelling (star schema) principles
- Monitor data quality, investigate failing jobs and fix the root cause
- Review code through pull requests and keep our CI/CD pipelines healthy
- Work with analysts, finance and product colleagues to understand what data they need, and explain trade-offs in plain terms

Essential requirements
- At least 2 years' experience in a data engineering or similar role
- Strong Python for data processing
- Advanced SQL
- Experience building and maintaining ETL/ELT pipelines in production
- Apache Airflow
- AWS data services, especially S3, Glue and Redshift
- dbt
- Dimensional data modelling (star schema, Kimball)
- Git and CI/CD
- Able to explain technical work clearly to non-technical stakeholders
- Strong attention to detail and a focus on data quality

Desirable
- Apache Spark / PySpark
- Kafka or other event streaming tools
- Terraform
- Docker
- AWS Certified Data Engineer - Associate
- Degree in computer science, mathematics or a related subject
- Experience in financial services or payments

What we offer
A small, friendly team where your work is used every day, a yearly training budget of £1,500, paid certification exams and flexible working hours. We welcome applications from people of all backgrounds and are happy to discuss reasonable adjustments at any stage.

To apply, send your CV and a short note about a pipeline you are proud of.
````

### CV

````
MEGAN FAIRLEY
Junior Data Engineer | Wakefield | megan.fairley@example.org

SUMMARY
Junior Data Engineer with 1.5 years' experience at a retail business, building and maintaining ETL pipelines in production on Microsoft Azure. Comfortable with Python and SQL and keen to broaden into AWS and modern analytics engineering tools.

EXPERIENCE
Junior Data Engineer - Hollinsworth Home Stores, Wakefield (Jan 2023-present)
- Build and maintain ETL pipelines in Azure Data Factory, loading till and stock data into Azure SQL Database
- Write Python scripts to clean supplier files and handle data processing for daily stock reports
- Write SQL queries and stored procedures for reporting, including window functions and query tuning
- Pipelines are scheduled with Data Factory triggers and cron jobs; no hands-on experience with Airflow yet
- Use Git for version control, with build and release pipelines (CI/CD) in Azure DevOps
- Added row-count and null checks after spotting a stock error, which improved data quality and stopped wrong figures reaching stores
- Meet store operations managers each fortnight to explain report changes in plain English
- Run some of our services locally using Docker

Graduate IT Support Analyst - Hollinsworth Home Stores (Jul 2022-Dec 2022)
- Supported store systems and logged issues

EDUCATION
BSc (Hons) Computer Science, 2:2 (2022)

DEVELOPMENT
- Currently working towards learning dbt through an online fundamentals course; not yet used it at work
- No commercial AWS experience - all my cloud work so far has been in Azure

SKILLS
Python, SQL, Azure Data Factory, Azure SQL, Git, Azure DevOps, Docker, Power BI
````

## 14. train--graphic-designer--partial (train, partial)

### Job ad

````
Graphic Designer
Brightwell & Hart Creative – Harrogate (hybrid, 3 days in studio)
£27,000–£31,000 per annum, full time, permanent

Brightwell & Hart is an independent design studio of twelve people. We work with regional businesses, housing associations and charities across Yorkshire. We produce brand identities, brochures, annual reports, signage and campaign materials, both print and digital. We are looking for a Graphic Designer to join our studio team and take projects from brief to finished artwork.

What you'll do
- Develop design concepts from client briefs and present them to account managers and clients
- Produce layouts for brochures, reports, leaflets, posters and exhibition graphics
- Prepare print-ready artwork and liaise with printers to check proofs
- Apply and extend client brand guidelines across a range of materials
- Create social media assets and web banners for campaigns
- Manage your own workload across several live projects, keeping job sheets up to date

Essential requirements
- Strong working knowledge of Adobe InDesign, Illustrator and Photoshop
- A degree or HND in graphic design or a related subject
- At least two years' experience as a graphic designer, in an agency or in-house
- Experience preparing print-ready artwork (CMYK, bleed, PDF/X) and working with printers
- A good eye for typography and layout
- Experience working within brand guidelines
- A portfolio showing a range of print and digital work
- Excellent attention to detail
- Ability to manage time and meet multiple deadlines
- Clear communication skills and the ability to take on client feedback

Desirable
- Experience with Figma
- Motion graphics skills using Adobe After Effects
- Experience designing social media assets and web banners
- Experience working with charity or not-for-profit clients
- Adobe Certified Professional certification

What we offer
25 days' holiday plus bank holidays, a training budget of £750 a year, a pension with 5% employer contribution, and an early finish every other Friday.

To apply, send your CV and a link to your portfolio. Closing date: 14 March. We are happy to talk about flexible working; tell us what you need.
````

### CV

````
PRIYA MISTRY
Junior Designer – Bradford

PROFILE
Junior designer with one year's experience at a digital marketing agency. Confident in Photoshop and Illustrator; I'm still learning InDesign. Most of my work has been digital, so I have limited print experience so far – I haven't yet prepared artwork for a printer myself.

EXPERIENCE
Junior Designer, Pixelfold Digital, Bradford | 2023 – present
- Design social media assets and web banners for retail and hospitality clients
- Build email and landing page layouts with clear typography and hierarchy
- Follow each client's brand guidelines on every asset
- Mock up page designs in Figma
- Work to tight turnarounds, often five or six deadlines a week
- Check copy, spacing and sizes carefully before anything is signed off

Retail Assistant, Bramley Stationers, Bradford | 2020 – 2023 (part time)
- Designed in-store promotional cards in Canva

EDUCATION
Level 3 Extended Diploma in Art & Design – Kirkgate College, 2022
I don't have a degree or HND yet and am looking at part-time HND options.

PORTFOLIO
Online portfolio of social, web and email work.

SKILLS
Photoshop, Illustrator, Figma, Canva | Typography | Social content
No motion graphics experience yet.
````

## 15. train--sre--partial (train, partial)

### Job ad

````
Site Reliability Engineer
Larchfield Payments, Manchester (hybrid, 2 days a week in the office)
£65,000 to £78,000 + bonus

Larchfield Payments processes card and open banking transactions for over 4,000 UK merchants. Our platform team keeps that service fast and available around the clock. We are hiring a Site Reliability Engineer to help us scale it safely as volumes grow.

What you'll do
- Run and improve our Kubernetes clusters on AWS (EKS), including upgrades, capacity planning and cost.
- Manage infrastructure as code with Terraform and review changes from product teams.
- Build and maintain monitoring and alerting with Prometheus and Grafana, and reduce noisy alerts.
- Define SLOs and SLIs with service owners, and use error budgets to guide release decisions.
- Join a paid on-call rota (one week in six) and lead incident response when things go wrong.
- Write blameless post-incident reviews and follow up on the actions.
- Automate repetitive operational work with Python or Go.
- Improve our CI/CD pipelines in GitHub Actions so teams can deploy several times a day.

Essential
- At least 3 years' experience in an SRE, DevOps or infrastructure engineering role
- Running Kubernetes in production
- Hands-on experience with AWS
- Terraform or another infrastructure-as-code tool
- Monitoring and alerting using Prometheus and Grafana
- Scripting or programming in Python or Go
- Solid Linux administration skills
- Building and maintaining CI/CD pipelines
- On-call incident response experience
- Working knowledge of SLOs, SLIs and error budgets
- Clear written and verbal communication, especially during incidents
- Works collaboratively with development teams

Desirable
- AWS certification (Solutions Architect Associate or SysOps Administrator)
- Certified Kubernetes Administrator (CKA)
- Helm and GitOps tooling such as Argo CD
- Experience in payments, fintech or another regulated environment
- Degree in computer science or a related subject
- Chaos engineering or load testing (for example k6)
- Writing blameless postmortems

What we offer
- 25 days' holiday plus bank holidays
- 8% employer pension contribution
- £1,500 annual learning budget
- Private healthcare
- Paid on-call allowance

Apply through our careers page with your CV. We are happy to discuss flexible working and any adjustments you need during the process.
````

### CV

````
Tom Hargreaves
DevOps Engineer, Sheffield

Profile
DevOps engineer with 2 years' experience, looking to move into site reliability. I'm strong on AWS and Terraform and still building my Kubernetes and observability skills.

Experience
DevOps Engineer, Ashgrove Logistics Software (2023 to present)
- Manage AWS infrastructure (EC2, RDS, S3, IAM) with Terraform.
- Maintain Jenkins CI/CD pipelines for 12 services.
- Write Python scripts to automate AMI builds and cost reports.
- Administer Ubuntu Linux servers: patching, user accounts and systemd services.
- Monitoring is CloudWatch alarms only. I have not used Prometheus or Grafana yet.
- Work with developers to fix failed builds and speed up test stages.

IT Support Analyst, Ashgrove Logistics Software (2021 to 2023)
- Provided first-line and second-line support for 300 staff.
- Moved the team's support scripts into Git.

Gaps I'm working on
- No production Kubernetes experience yet. I run a small k3s cluster at home to learn.
- Not yet on an on-call rota, because our support is business hours only.
- Working towards AWS Certified SysOps Administrator.

Education
BSc Computer Science, Riverside Metropolitan University (2021)

Skills
AWS, Terraform, Jenkins, Python, Bash, Ubuntu, Git, Docker
````

## 16. train--site-manager--partial (train, partial)

### Job ad

````
Site Manager – Residential New Build
Kestrel Ridge Construction – Northampton
£55,000–£62,000 + car allowance

Kestrel Ridge Construction is a regional contractor delivering housing and mixed-use schemes across the East Midlands. We are looking for an experienced Site Manager to run a 120-plot residential development from groundworks through to handover.

Responsibilities
- Manage day-to-day site operations, making sure work is delivered safely, on time and to specification
- Plan and monitor the build programme, updating it weekly
- Coordinate and supervise subcontractors and direct labour
- Produce and review RAMS and run site inductions and toolbox talks
- Ensure compliance with CDM Regulations 2015 and company health and safety procedures
- Carry out quality inspections and prepare plots for NHBC inspections
- Liaise with the client, design team and building control
- Maintain site records, daily diaries and progress reports

Essential requirements
- At least 3 years' experience as a Site Manager on residential or commercial new-build projects
- SMSTS certificate (in date)
- CSCS Black Card (Manager)
- First Aid at Work certificate
- Sound working knowledge of CDM Regulations 2015
- Experience managing subcontractors on site
- Ability to read and interpret construction drawings and specifications
- Experience writing and reviewing RAMS
- Experience managing build programmes using MS Project or Asta Powerproject
- Strong communication skills, able to liaise confidently with clients and design teams
- Leadership skills to motivate site teams
- Full UK driving licence

Desirable
- HNC, HND or degree in Construction Management or a related subject
- NEBOSH Construction Certificate
- Experience of NHBC inspections and quality standards
- Temporary Works Supervisor training
- Membership of the CIOB
- Experience with digital site tools such as Procore or Fieldview
- Well organised, with a practical approach to problem-solving

What we offer
25 days' holiday plus bank holidays, company pension, car allowance and funded training towards CIOB chartership.

To apply, send your CV and a short covering note through our careers page.
````

### CV

````
TOM WESTCOTT
Assistant Site Manager | Corby

PROFILE
Assistant Site Manager with 2 years in the role, looking to step up to Site Manager. Good at keeping clients and trades informed and keeping site records in order.

EXPERIENCE
Assistant Site Manager – Lindqvist Homes, Corby (2022–present)
- Support the Site Manager on an 80-plot housing development
- Coordinate subcontractors daily, checking attendance and progress against tasks
- Carry out checks under CDM Regulations 2015 including site inductions and welfare checks
- Read construction drawings to set out and check plots
- Snagging and preparing plots for NHBC inspections
- Keep daily diaries and progress logs
- Have reviewed subcontractor paperwork but no experience writing RAMS yet
- Track progress against the programme issued by our planning team; no hands-on experience with MS Project or Asta yet

Groundworker / Ganger – P&J Civils, Kettering (2016–2022)
- Drainage, foundations and road works on housing sites

QUALIFICATIONS
- SMSTS (2023)
- CSCS Gold Card (Supervisor) – will apply for the Black Card once I hold a Site Manager post
- First Aid at Work – booked for next month
- NVQ Level 2 Groundworks

OTHER
Full UK driving licence
````

## 17. train--mobile-ios--partial (train, partial)

### Job ad

````
iOS Developer
Larkfield Health Technologies - Leeds (hybrid, 2 days in office)
£50,000-£62,000 + benefits

Larkfield builds the patient-facing apps used by GP surgeries across the north of England to book appointments, order repeat prescriptions and message clinicians. Our iOS app has over 300,000 monthly users, and we are growing the mobile team from three to five engineers.

What you'll do
- Build and maintain features in our Swift codebase, with new screens in SwiftUI and legacy screens in UIKit
- Work with our designers and product manager to shape features from early sketches to release
- Integrate with our RESTful APIs and handle JSON data securely
- Write unit and UI tests and keep our test coverage healthy
- Review pull requests and help improve our release process
- Take part in sprint planning, stand-ups and retrospectives

Essential
- 3+ years of commercial iOS development experience
- Strong Swift skills
- Production experience with SwiftUI
- Solid working knowledge of UIKit
- Modern Swift concurrency (async/await)
- Unit and UI testing with XCTest
- Consuming RESTful APIs and parsing JSON
- Git version control
- Has shipped at least one app to the App Store
- Clear communication with designers and non-technical stakeholders
- Experience working in an Agile/Scrum team

Desirable
- Combine
- Core Data
- CI/CD using Fastlane or GitHub Actions
- Accessibility (VoiceOver, Dynamic Type)
- Objective-C
- Degree in Computer Science, Mathematics or a related subject
- Experience mentoring junior developers

What we offer
25 days' holiday plus bank holidays, 5% employer pension contribution, a £1,000 annual learning budget and a new MacBook Pro.

To apply, send your CV. We will invite shortlisted candidates to a short call, followed by a paired coding session. There are no take-home tests.
````

### CV

````
Aisha Mensah
Junior iOS Developer | Wakefield

Profile
Junior iOS developer with 18 months' commercial experience writing Swift and UIKit apps. Keen to grow into SwiftUI and modern concurrency.

Experience
Junior iOS Developer, Fernbridge Retail Tech, Wakefield - Jan 2023 to present
- Built UIKit screens with Auto Layout for a loyalty card app
- Integrated REST APIs and decoded JSON responses with Codable
- Used GCD and completion handlers for background work; no async/await experience yet
- Took part in Scrum ceremonies: sprint planning, daily stand-ups and retrospectives
- Helped ship version 2.0 of the app to the App Store
- Stored offline loyalty data with Core Data
- Git for version control, feature branches and pull requests

Placement Developer, Ostler Software, Leeds - Jun 2021 to Jun 2022 (year in industry)
- Fixed bugs in an internal desktop tool
- Shadowed senior developers in code reviews

Education
BSc (Hons) Computer Science, 2:1, Calder Valley University, 2022

Skills
Swift, UIKit, Auto Layout, Core Data, REST/JSON, Git, Xcode
Learning: SwiftUI (personal tutorials only, no commercial SwiftUI yet)
Testing: limited so far; I have not written XCTest suites in production
````

## 18. train--hr-advisor--partial (train, partial)

### Job ad

````
HR Advisor
Harrowgate Foods Ltd – Leicester (hybrid, with travel to our Corby and Kettering sites)
Full time, permanent, £32,000–£36,000

Harrowgate Foods produces chilled ready meals for UK retailers and employs around 650 people across three sites. We are looking for an HR Advisor to join our small, busy HR team and give practical, first-line advice to managers and employees.

What you will do
- Provide day-to-day generalist HR advice to line managers on policy, procedure and best practice
- Manage a caseload of employee relations matters, including disciplinaries, grievances, capability and absence management
- Attend formal hearings as HR support, prepare investigation packs and draft outcome letters
- Keep employee records accurate and up to date in our HRIS (Cezanne HR)
- Produce monthly absence and turnover reports in Microsoft Excel
- Support recruitment and onboarding, including right to work checks
- Contribute to change projects such as restructures and shift pattern consultations
- Help review and update HR policies in line with changes to employment law

Essential
- CIPD Level 5 qualification (Associate Diploma) or above
- At least two years' experience in a generalist HR advisor role
- Experience of managing employee relations casework, including disciplinaries, grievances and absence management
- Sound working knowledge of UK employment law
- Experience using an HRIS such as Cezanne HR, BreatheHR or similar
- Proficient in Microsoft Excel
- Strong written and verbal communication skills, with the confidence to challenge managers
- Able to handle confidential information with discretion
- Well organised, able to prioritise a varied caseload

Desirable
- CIPD Level 7 qualification or Chartered membership
- Experience in a manufacturing, logistics or multi-site environment
- Experience of TUPE transfers or redundancy consultation
- Experience supporting recruitment and onboarding, including right to work checks
- Full UK driving licence (regular travel between sites)
- Degree in HR, business or a related subject

What we offer
25 days' holiday plus bank holidays, 5% matched pension, free on-site parking, subsidised canteen and paid CIPD membership.

To apply, send your CV and a short covering note explaining why this role suits you. Closing date: 28 March.
````

### CV

````
SOPHIE LANGLEY
Leicester | Contact details on request

PROFILE
HR Assistant with 18 months' experience, looking to step up into an advisor role. I have supported casework but have not yet led my own employee relations cases, and my employment law knowledge is still developing. I am working towards CIPD Level 5 (expected completion 2026).

EXPERIENCE
HR Assistant – Greystone Insurance Services, Leicester | 2023–present
- Maintain employee records and run reports in Cezanne HR
- Build monthly headcount and absence trackers in Microsoft Excel (pivot tables, conditional formatting)
- Take notes at disciplinary and grievance hearings
- Carry out right to work checks and prepare offer letters and onboarding packs for new starters
- Answer day-to-day HR queries from employees by phone and email, with clear written and verbal communication
- Handle personnel files and sensitive information confidentially
- Keep on top of a busy shared inbox and prioritise tasks against deadlines

Customer Service Adviser – Greystone Insurance Services, Leicester | 2021–2023
- Resolved customer complaints by phone and email
- Mentored two new starters in the team

EDUCATION
CIPD Level 5 Associate Diploma in People Management – in progress
BSc Business Management, Midshire University – 2021

SKILLS
Cezanne HR, Microsoft Excel, Microsoft Word, Outlook
````

## 19. train--devops-engineer--career_changer (train, career_changer)

### Job ad

````
DevOps Engineer - Larkfield Digital, Leeds (hybrid, 2 days a week in the office)
Salary: £50,000 - £62,000

Larkfield Digital builds booking and payments software used by over 400 independent leisure venues across the UK. Our platform team of five looks after the infrastructure behind more than 30 services. We are hiring a DevOps Engineer to help us scale reliably as we grow.

What you'll do
- Build and maintain our AWS infrastructure using Terraform
- Run and improve our Kubernetes clusters (EKS) and containerised services
- Own and improve our CI/CD pipelines in GitHub Actions
- Set up monitoring, alerting and dashboards with Prometheus and Grafana
- Automate routine operational tasks with Python and Bash
- Work with developers to make deployments faster and safer
- Take part in incident response and post-incident reviews
- Keep our Linux hosts patched, secure and well documented

Essential requirements
- At least 3 years' experience in a DevOps, platform or infrastructure engineering role
- Strong hands-on experience with AWS (EC2, VPC, IAM, RDS, S3)
- Infrastructure as code with Terraform
- Containerisation with Docker
- Running workloads on Kubernetes in production
- Building and maintaining CI/CD pipelines (GitHub Actions or GitLab CI)
- Solid Linux administration skills
- Scripting in Python or Bash
- Monitoring and alerting with Prometheus and Grafana
- Clear communication with developers and non-technical colleagues
- Calm, methodical troubleshooting under pressure

Desirable
- AWS Certified Solutions Architect - Associate or Certified Kubernetes Administrator (CKA)
- Configuration management with Ansible
- Packaging applications with Helm
- Experience of an on-call rotation and incident management
- Degree in Computer Science, Software Engineering or a related subject
- Secrets management with HashiCorp Vault

What we offer
- 25 days' holiday plus bank holidays
- £1,500 annual learning budget, including certification exam fees
- 6% matched pension
- Paid on-call allowance
- Hybrid working from our Leeds office

To apply, send your CV and a short note about a production problem you helped solve.
````

### CV

````
HANNAH PRICE
Aspiring DevOps Engineer | Norwich

PROFILE
Secondary geography teacher of 7 years, retraining as a DevOps engineer. I have completed a 16-week DevOps course and run a home lab where I build, containerise and deploy my own app. Good at explaining technical ideas clearly and keeping complex work organised.

TRAINING AND PROJECTS
DevOps Foundations course - Codeway Academy (online), 2024
- Linux command line, Git, Docker and CI/CD fundamentals

Home lab project: homework-tracker web app
- Ubuntu Server on an old PC: user accounts, SSH hardening, cron jobs, firewall rules
- App containerised with Docker and docker-compose
- GitHub Actions workflow runs tests and deploys to a DigitalOcean droplet on every push
- Python scripts to back up the database and email a nightly report

Currently studying for AWS Certified Cloud Practitioner; no hands-on AWS work yet. I have not yet used Terraform or Kubernetes.

EXPERIENCE
Geography Teacher - Wensum Park Academy, Norwich (2017 - 2024)
- Explained complex ideas clearly to students, parents and colleagues, adapting for very different audiences
- Led the department's move to a new online homework platform, training 12 staff and writing step-by-step guides
- Kept department assessment data accurate and up to date in shared spreadsheets
- Planned and ran fieldwork trips for 60+ students, managing risk assessments and tight timetables

EDUCATION
BA (Hons) Geography - Calderbrook University, 2016
PGCE Secondary Geography, 2017

SKILLS
Linux (Ubuntu), Docker, GitHub Actions, Python, Git, clear written guides, training others
````

## 20. train--care-worker--career_changer (train, career_changer)

### Job ad

````
Domiciliary Care Worker – Shrewsbury and surrounding villages

Brightwell Home Care is a family-run provider rated Good by the CQC. We support older adults and people with disabilities to live safely and independently in their own homes. We are looking for caring, dependable Domiciliary Care Workers to join our community teams covering Shrewsbury, Bayston Hill and Pontesbury. Full-time and part-time contracts are available, with paid travel time and mileage at 45p per mile.

Pay: £12.60–£13.40 per hour, with enhanced rates at weekends and on bank holidays.

Responsibilities
- Visit clients in their homes to provide personal care, including washing, bathing, dressing, oral care and continence care
- Administer and prompt medication in line with care plans and complete MAR charts
- Support clients to move safely using equipment such as hoists, stand aids and slide sheets
- Prepare simple meals and drinks and encourage good nutrition and hydration
- Write clear daily care notes and report changes in a client's health or wellbeing to the office
- Recognise and report safeguarding concerns following our policy
- Offer companionship and support clients to stay connected to their community

Essential requirements
- Full UK driving licence and access to a car for work
- At least six months' experience in a care or support role, paid or unpaid (including caring for a family member)
- Experience of delivering personal care
- Experience of administering or prompting medication
- Moving and handling training, including safe use of hoists
- Understanding of safeguarding adults
- Good written English and accurate record keeping
- An Enhanced DBS check, or willingness to undergo one
- Compassion and patience
- Reliability and punctuality
- Good communication skills with clients and their families

Desirable
- The Care Certificate
- NVQ or QCF Level 2 or 3 in Health and Social Care
- Experience of supporting people living with dementia
- Experience using an electronic care planning app such as Birdie or PASS
- Level 2 Food Hygiene certificate
- Basic Life Support or First Aid certificate

What we offer
We offer a full paid induction with shadow shifts, a funded Care Certificate and diplomas, and guaranteed hours contracts. You will also get a company phone and a friendly office team on call 24 hours a day.

To apply, send your CV to our recruitment team. We welcome applications from people new to care who have relevant life experience.
````

### CV

````
Mark Whitfield — Oswestry

Profile
Café manager with nine years in hospitality. I am moving into home care after spending a year as the main carer for my mother following her stroke. I want to use my people skills and calm approach to help others stay independent at home. Full UK driving licence and my own car. Happy to undergo an Enhanced DBS check.

Experience
Café Manager, The Larder, Oswestry — 2015 to 2024
- Ran a busy café with a team of six; opened up at 7am every day for eight years and was never late
- Kept accurate daily temperature, cleaning and allergen records for environmental health inspections (5-star rating)
- Served customers of all ages, including many regulars who were older or lived alone; took time to listen and remember their needs
- Handled complaints calmly and wrote rotas, stock orders and staff reports

Family Carer — 2024 to 2025
- Main carer for my mother for 12 months after her stroke
- Helped her wash, dress and get to the toilet, and kept her diary of appointments
- Liaised with her GP, physiotherapist and social worker, and kept my brothers updated
- Learned to be patient and gentle on difficult days

Training
- Level 2 Food Hygiene certificate (2023)
- Emergency First Aid at Work (2024)
- Looking for an employer to support me through the Care Certificate

Education
Oswestry Borders College — BTEC Level 2 in Hospitality
GCSEs including English and Maths
````

## 21. train--social-worker--career_changer (train, career_changer)

### Job ad

````
Children's Social Worker – Assessment and Child Protection Team
Northvale Council, Kettering | £37,000–£43,500 | 37 hours per week, hybrid

Northvale Council's Children's Services is looking for a qualified Children's Social Worker to join our Assessment and Child Protection Team. We are a stable team with manageable caseloads, weekly group supervision and a commitment to relationship-based practice. You will work with children and families where there are concerns about significant harm, helping them to make safe and lasting change.

Key responsibilities
- Lead Section 47 enquiries and Child and Family Assessments within statutory timescales
- Hold a caseload of children subject to Child in Need and Child Protection plans
- Undertake direct work with children to understand their wishes and feelings
- Prepare reports for Initial Child Protection Conferences and core groups
- Work with police, health, schools and other partner agencies through strategy meetings and multi-agency forums
- Keep accurate, timely case records on Liquidlogic
- Contribute to pre-proceedings work under the Public Law Outline (PLO) where needed

Essential requirements
- Degree in social work (BA, MA or equivalent qualifying qualification)
- Current registration with Social Work England
- Experience of statutory child protection work, including Section 47 enquiries
- Sound knowledge of the Children Act 1989 and Working Together to Safeguard Children
- Ability to complete clear, analytical Child and Family Assessments
- Accurate case recording on an electronic case management system (e.g. Liquidlogic or Mosaic)
- Effective multi-agency working with partner agencies
- Excellent communication skills with children and families, including direct work
- Ability to manage a caseload and prioritise competing deadlines
- Full UK driving licence and access to a car for work

Desirable requirements
- Experience of the Signs of Safety approach
- Court work experience, including writing statements for care proceedings
- Completed ASYE (Assessed and Supported Year in Employment)
- Training in systemic practice

What we offer
A £2,000 welcome payment, protected caseloads, a clear progression route to Senior Practitioner, a funded post-qualifying training budget, 28 days' annual leave rising with service, and a local government pension. If you want to do good social work in a team that backs you, we would like to hear from you.
````

### CV

````
Gemma Reid
Northampton | Full driving licence, own car

Profile
Primary teacher and Designated Safeguarding Lead for eight years, now retraining as a children's social worker. I am in the final year of a postgraduate social work course and will apply for Social Work England registration when I qualify in summer 2025.

Education
MA Social Work (in progress, due 2025), Carrow University
PGCE Primary, Carrow University, 2015
BA English, University of Lindhurst, 2014

Social work placement
Final placement, Child in Need Team – Fenwold County Council (100 days)
- Co-worked Child and Family Assessments with my practice educator and wrote up the analysis sections
- Direct work with children using worksheets, drawing and play to capture their wishes and feelings
- Attended Child in Need meetings and home visits

Teaching experience
Class Teacher and Designated Safeguarding Lead – Ashcombe Primary School, 2016–2024
- Made referrals to children's social care and provided information to social workers during Section 47 enquiries
- Attended strategy meetings, core groups and Child Protection Conferences, working with social workers, school nurses and police
- Built trusting relationships with children and parents, including difficult conversations about concerns
- Balanced a full teaching timetable with safeguarding duties and deadlines
- Trained staff on Working Together to Safeguard Children and Keeping Children Safe in Education

Training
Signs of Safety introduction (local safeguarding partnership)
Children Act 1989 – university family law module

Skills
Patient listener, organised, calm in a crisis, confident speaking up for children in meetings.
````

## 22. train--chef-de-partie--career_changer (train, career_changer)

### Job ad

````
Chef de Partie – The Larch House, Harrogate
£30,000–£33,000 plus tronc | 45 hours over 4.5 days | Full time, permanent

The Larch House is a 70-cover independent restaurant with rooms on the edge of Harrogate. We hold one AA Rosette and cook seasonal Yorkshire produce from scratch. We are looking for a Chef de Partie to join our brigade of eight and take ownership of a section. You will work closely with our Head Chef and Sous Chef as we push for a second Rosette.

What you'll do
- Run your own section (mains, garnish or larder, on rotation) during lunch and dinner service
- Prepare mise en place to spec and keep it consistent across services
- Follow HACCP procedures, complete temperature and cleaning records, and manage allergens accurately on every dish
- Help with stock rotation, ordering and reducing waste on your section
- Support and train commis chefs and kitchen porters
- Contribute ideas to seasonal menu development

Essential
- Previous experience as a Chef de Partie, or a strong Demi Chef de Partie ready to step up, in a fresh-food kitchen
- Level 2 Food Hygiene and Safety certificate
- NVQ Level 2 in Professional Cookery or equivalent
- Working knowledge of HACCP and allergen management, including the 14 allergens
- Strong knife skills and sound classical cooking techniques
- Able to run a section independently through a busy service
- Good teamwork and clear communication on the pass
- Calm under pressure
- Flexible to work evenings, weekends and bank holidays

Desirable
- Level 3 Food Safety in Catering
- Butchery or fish preparation experience
- Pastry experience
- Experience of stock control and ordering
- Previous experience in an AA Rosette or Michelin Guide kitchen
- Experience mentoring commis chefs

What we offer
Straight shifts where possible, staff meals, 28 days' holiday, paid training towards Level 3 qualifications, and a kitchen that values a calm, respectful atmosphere.

To apply, send your CV and a short note about your cooking to our Head Chef through the application form.
````

### CV

````
DANA OKAFOR
Trainee Chef (career change) | Keighley, West Yorkshire

PROFILE
After eight years leading shifts in a busy food distribution warehouse, I retrained as a chef through an evening course and now want a full-time kitchen role. I bring stock control experience, a steady head when things go wrong and years of shift work, including nights and weekends. I know I have not worked a restaurant service as a section chef yet and I am realistic about the step up.

CAREER CHANGE TRAINING
City & Guilds Level 2 Diploma in Professional Cookery – Airedale College (evenings), 2023–2024
- Practical units in knife skills, stocks and sauces, braising, roasting, fish and shellfish
- Pastry and bread units: shortcrust, choux, enriched doughs
- Allergen awareness unit covering the 14 allergens
Level 2 Food Hygiene and Safety certificate, 2023

COOKING EXPERIENCE
Co-host, Second Table Supper Club, Keighley | 2023–present
- Plan and cook a five-course menu for 24 guests once a month
- Work alongside one other cook and two volunteers serving

PREVIOUS EXPERIENCE
Shift Team Leader – Northfold Distribution, Bradford | 2016–2024
- Led a team of 14 on rotating day, night and weekend shifts in a chilled food warehouse
- Ran stock control, FIFO rotation and supplier ordering for chilled lines
- Trained and mentored new starters, writing simple induction checklists
- Kept things moving calmly during system failures and peak Christmas volumes
- Clear communication with drivers, managers and other shifts at every handover

Warehouse Operative – Northfold Distribution | 2014–2016

OTHER
- Fully flexible: happy to work evenings, weekends and bank holidays
- Full UK driving licence
````

## 23. train--events-coordinator--career_changer (train, career_changer)

### Job ad

````
Events Coordinator
Kestrel Hall Conference Centre, York
Full-time, permanent | £26,000–£28,500

Kestrel Hall is an independent conference and events venue on the edge of York. We host around 300 corporate conferences, award dinners, weddings and community events each year. We are looking for an organised, calm Events Coordinator to join our team of six and take events from first enquiry to final invoice.

What you'll do
- Act as the main point of contact for clients, from initial enquiry through to the day of the event
- Plan event timelines, room layouts and running orders
- Book and coordinate suppliers, including caterers, AV technicians, florists and entertainment
- Track event budgets, raise purchase orders and check supplier invoices
- Manage ticketed events and delegate registration through our event management platform
- Be on site to oversee set-up, delivery and breakdown of events
- Complete post-event reports and gather client feedback

Essential
- At least two years' experience coordinating events, conferences or functions
- Experience managing event budgets and supplier invoices
- Good working knowledge of Microsoft Office, particularly Excel and Outlook
- Experience using event management or ticketing software such as Eventbrite or Cvent
- Experience liaising and negotiating with suppliers and venues
- Excellent organisational skills and the ability to manage several events and deadlines at once
- Strong written and verbal communication skills
- A friendly, professional approach to customer service
- Full UK driving licence
- Flexibility to work evenings and weekends when events require it

Desirable
- Degree or diploma in events management, hospitality or a related subject
- Experience writing event risk assessments and knowledge of health and safety requirements for events
- Experience using a CRM system such as Salesforce
- First Aid at Work certificate
- Experience promoting events on social media, including creating graphics in Canva
- Experience running hybrid or virtual events using Zoom or Microsoft Teams

What we offer
- 25 days' holiday plus bank holidays
- Time off in lieu for weekend work
- Free on-site parking
- Staff meals on event days
- A contributory pension

To apply, send your CV and a short covering note to our HR team. Closing date: 14 March.
````

### CV

````
SAMUEL OKAFOR
Doncaster

PROFILE
Assistant store manager with six years in retail, moving into events after organising charity events in my spare time. Used to planning around tight deadlines, looking after customers and working weekends and late nights. Full UK driving licence.

EXPERIENCE
Assistant Store Manager – Brightwell Home & Garden, Doncaster (2019–present)
- Run the store with the manager, leading a team of 14 across early, late and weekend shifts
- Plan staff rotas, stock deliveries and seasonal promotions in Excel, often with several deadlines landing in the same week
- Handle customer complaints face to face and by phone, and write clear handover notes and emails for the team
- Manage the store diary and supplier delivery slots in Outlook
- Appointed first aider for the store

VOLUNTEER EXPERIENCE
Fundraising Volunteer – Riverside Hospice (2023–present)
- Organised four quiz nights and a summer fun day, raising £6,200
- Sold tickets through Eventbrite and handled guest questions on the night
- Designed posters and Facebook posts in Canva to promote each event
- Booked a local hall and a quiz host and kept a simple spreadsheet of costs

TRAINING
First Aid at Work certificate (renewed 2024)
Online short course: Introduction to Event Planning (2024)

EDUCATION
A levels: Business Studies, English Language, Geography

SKILLS
Microsoft Excel, Outlook and Word; Eventbrite; Canva; customer service; team leadership
````

## 24. train--staff-nurse--career_changer (train, career_changer)

### Job ad

````
Registered Staff Nurse – Adult Medical Ward (Band 5)
Wellbrook General Hospital, Kettering | Full time, 37.5 hours | Permanent | Day and night rotation

Ward 7 is a busy 28-bed adult acute medical ward. We care for patients with respiratory, cardiac and frailty-related conditions. We are looking for a Registered Staff Nurse who wants to develop their acute skills in a supportive team, with a strong preceptorship and education programme.

Main responsibilities
- Assess, plan, deliver and evaluate care for a group of patients across day and night shifts.
- Administer medicines safely in line with Trust policy and the NMC Code, including intravenous medications.
- Record observations, calculate NEWS2 scores and escalate deteriorating patients to the medical team and critical care outreach.
- Carry out wound care and pressure ulcer risk assessments using the Waterlow score.
- Keep accurate, contemporaneous records on our electronic patient record.
- Work with doctors, therapists, social workers and families to plan safe discharges.
- Support healthcare assistants and student nurses on the ward.

Essential requirements
- Current NMC registration as a Registered Nurse (Adult)
- Degree or diploma in Adult Nursing
- Safe administration of medicines
- IV medication competency
- Recognising and escalating the deteriorating patient using NEWS2
- Wound care and pressure ulcer prevention, including Waterlow assessment
- Accurate record keeping, including electronic patient records
- Immediate Life Support (ILS) certificate
- Clear communication with patients, families and the multidisciplinary team
- Works well as part of a team
- Able to prioritise workload under pressure

Desirable requirements
- Previous experience on an acute adult medical or surgical ward
- Venepuncture and cannulation competency
- Practice supervisor or practice assessor experience with student nurses
- Experience of discharge planning
- Experience of electronic observations systems such as Nervecentre

What we offer
A structured preceptorship for newly registered nurses, funded IV and cannulation training, protected study time, and a clear route to Band 6 through our clinical development programme. We welcome flexible working requests.

Informal visits are encouraged. Please speak to the Ward Manager through the recruitment team.
````

### CV

````
Daniel Fenwick
Student Nurse (Adult), moving from teaching | Kettering | Contact details on request

Profile
Former secondary science teacher completing a pre-registration MSc in Adult Nursing. Due to finish in September 2025, after which I will apply for NMC registration. Ten years in the classroom taught me to communicate clearly, stay calm and plan a busy day.

Nursing placements (MSc Adult Nursing, Midshire University)
Acute Medical Ward, Calderbrook University Hospital (10 weeks, 2025)
- Administered oral and subcutaneous medicines under the supervision of a registered nurse.
- Took observations, calculated NEWS2 scores and escalated concerns to my supervisor and the doctors.
- Carried out simple dressings and pressure area care, completing Waterlow assessments.
- Documented care on the electronic patient record, checked by my practice assessor.
- Not yet trained in IV medications, venepuncture or cannulation.

Community Nursing Team, Brixworth (8 weeks, 2024)
- Home visits for wound care and diabetes reviews.

Teaching experience
Science Teacher, Hollinsby Academy, Corby (2014 to 2023)
- Explained complex ideas to students and kept parents updated at meetings and by phone.
- Worked with colleagues in a department of eight, sharing planning and covering classes.
- Managed five lessons a day, marking deadlines and pastoral issues, deciding what came first.

Education
MSc Adult Nursing (pre-registration), Midshire University, 2023 to 2025 (in progress)
PGCE Secondary Science, 2014
BSc (Hons) Biology, 2013

Training
Basic Life Support (BLS), 2025
````

## 25. heldout--mismatch--electrician--vs--backend-developer (heldout, mismatch)

### Job ad

````
Backend Developer (Python) - Fenmark Agronomics, Norwich (hybrid)

Fenmark Agronomics builds software that helps arable farmers and agronomists plan crop inputs, track field trials and report on soil health. Our platform processes satellite imagery, soil sample results and yield data for over 4,000 farms across East Anglia and the Midlands. We are a team of 30, including 9 engineers, based near Norwich.

We are looking for a backend developer to join the team that owns our field data platform.

What you will do
- Design, build and maintain backend services and REST APIs in Python
- Model and query field, trial and soil data in PostgreSQL
- Write automated tests and take part in code review
- Package and deploy services with Docker on AWS
- Build background jobs that process imagery and lab results
- Work with our in-house agronomists to turn their questions into features
- Write clear documentation for other developers and support staff

Essential
- At least two years' commercial experience as a backend developer using Python
- Experience with Django or FastAPI
- Good SQL skills and experience with PostgreSQL
- Designing and building REST APIs
- Automated testing with pytest
- Version control with Git
- Docker
- Clear written communication
- Comfortable working with non-technical colleagues and explaining technical decisions in plain language

Desirable
- PostGIS or other experience working with geospatial data
- AWS (ECS, S3, Lambda)
- Celery or another task queue
- CI/CD pipelines, ideally GitHub Actions
- Infrastructure as code with Terraform
- Degree in computer science or a related STEM subject
- AWS Certified Developer - Associate

What we offer
GBP 42,000 to 52,000 depending on experience, 27 days' holiday plus bank holidays, 6% employer pension contribution, a GBP 1,000 yearly learning budget, and a hybrid pattern of two days a week in our office near Norwich. We are happy to talk about part-time or compressed hours.

To apply, send your CV and a short note about a backend system you have worked on that you are proud of.
````

### CV

````
CALLUM REARDON
Approved Electrician | Dereham, Norfolk | Full UK driving licence

PROFILE
Approved electrician with nine years' experience of domestic rewires, consumer unit changes and fault-finding, the last four in social housing and void properties. Able to work on my own initiative and organise my own workload, with good communication with tenants, including vulnerable residents.

QUALIFICATIONS
- NVQ Level 3 in Electrotechnical Services (2015)
- 18th Edition Wiring Regulations (BS 7671:2018+A2)
- City & Guilds 2391 Inspection and Testing
- AM2 passed 2015; ECS Gold Card
- UKATA Asbestos Awareness (renewed 2024)
- Enhanced DBS check (2023)

EXPERIENCE
Electrician – Breckland Homes Maintenance Ltd, Thetford (2020–present)
- Full and partial rewires and consumer unit changes in void properties for a housing association
- Responsive repairs and fault-finding in occupied tenanted homes
- Completing EICRs, Electrical Installation Certificates and Minor Works Certificates using electronic certification software
- Installing fire alarm systems to BS 5839-6: interlinked smoke and heat detectors
- Recording jobs and photos on a job management app (Totalmobile)

Electrician – J. Holloway Electrical, King's Lynn (2015–2020)
- Domestic rewires, kitchen and bathroom circuits, consumer unit upgrades
- Periodic inspection and testing for private landlords

Apprentice Electrician – J. Holloway Electrical (2011–2015)

SKILLS
Fault-finding, inspection and testing, electronic certification, BS 5839-6 smoke and heat detection, tenant liaison

INTERESTS
Five-a-side football, restoring old bicycles
````

## 26. heldout--mismatch--primary-teacher--vs--database-admin (heldout, mismatch)

### Job ad

````
Database Administrator (PostgreSQL)
Pennine Freightlink Ltd – Wakefield (hybrid, 2 days a week on site)
£48,000–£56,000 + on-call allowance

Pennine Freightlink runs route planning, warehouse and vehicle tracking systems for more than 300 hauliers across the North of England. Our platforms sit on over 40 PostgreSQL clusters, a mix of on-premises servers and AWS, and handle around 2 million vehicle position updates a day. We are looking for a Database Administrator to join our four-person platform team and keep that data fast, safe and available.

What you'll do
- Look after the health, capacity and availability of our PostgreSQL estate
- Run and test backups, including regular point-in-time recovery drills
- Maintain our Patroni high-availability clusters and streaming replicas
- Investigate slow queries with developers and recommend indexing and schema changes
- Plan and carry out version upgrades and patching through our change control process
- Build and improve monitoring and alerting
- Write runbooks and documentation the wider team can follow
- Take part in a 1-in-5 on-call rota

Essential
- At least 3 years administering PostgreSQL in production
- Backup and recovery, including point-in-time recovery, using pgBackRest or Barman
- Streaming replication and high availability with Patroni
- Query performance tuning using EXPLAIN ANALYZE and indexing
- Linux server administration (RHEL or Ubuntu)
- Scripting in Bash or Python
- Monitoring with Prometheus and Grafana
- Clear written communication, including documentation for developers
- A careful, methodical approach to change control
- Willingness to join the on-call rota

Desirable
- Amazon RDS or Aurora PostgreSQL
- Ansible or Terraform
- PostGIS (much of our tracking data is spatial)
- Experience migrating from Oracle or SQL Server to PostgreSQL
- EDB PostgreSQL certification or AWS Certified Database – Specialty
- Degree in computer science or a related subject

What we offer
- 27 days' holiday plus bank holidays
- 6% matched pension
- £1,500 yearly training budget, including certification costs
- On-call allowance plus time off in lieu for call-outs

To apply, send your CV and a short note about a database incident you helped resolve and what you changed afterwards.
````

### CV

````
Hannah Brightwell
Kendal, Cumbria | Email and phone available on request

PROFILE
Primary teacher with Qualified Teacher Status (QTS) and seven years' experience teaching in Key Stage 2, including three years teaching mixed-age classes in a small rural school. Secure knowledge of the Key Stage 2 National Curriculum and confident using assessment for learning and tracking pupil progress. Qualified Forest School leader and science subject leader.

EXPERIENCE
Class Teacher, Year 4/5 mixed-age class – Thornbeck Primary School, Kendal (2021–present)
- Plan and teach the Key Stage 2 National Curriculum across a mixed-age class of 26 pupils, using a two-year rolling programme.
- Use assessment for learning and track pupil progress using Arbor, reporting at termly pupil progress meetings.
- Adapt teaching for pupils with SEND, working with the SENCO to write and review support plans.
- Maintain consistent, positive behaviour management using the school's restorative approach.
- Communicate with parents through weekly newsletters, parents' evenings and informal conversations at the gate.
- Work as part of a team with a teaching assistant and three colleagues to plan whole-school themes.
- Science subject leader since 2022: wrote the progression map, monitored books and led staff training.
- Lead weekly Forest School sessions for Key Stage 2 pupils.

Class Teacher, Year 5 – Ashgill Junior School, Lancaster (2017–2021)
- Taught Year 5 and Year 6, including preparing pupils for end of Key Stage 2 assessments.
- Organised the Year 6 residential and supported transition to secondary school.

EDUCATION
BA (Hons) Primary Education with QTS (2:1), 2017
A levels: Biology, English Literature, Geography

CERTIFICATES
- Forest School Leader Level 3
- Paediatric First Aid (12-hour), renewed 2024
- Enhanced DBS check (on the Update Service)
- Full driving licence

INTERESTS
Fell walking, gardening and volunteering with the local wildlife trust.
````

## 27. heldout--data-analyst--strong_literal (heldout, strong_literal)

### Job ad

````
Data Analyst
Fieldmark Sensors – Norwich (hybrid, 2 days a week in office)
£36,000 – £44,000

Fieldmark Sensors makes soil-moisture and weather sensors used by more than 2,000 farms across the UK, and a subscription web app that turns those readings into irrigation and planting advice. We are a team of 60 and our data team is growing. We are looking for a Data Analyst to help farmers, and our own product teams, make better decisions from the data our devices collect.

What you'll do
- Write and maintain SQL queries against our data warehouse to answer questions from product, sales and agronomy teams
- Build and maintain dashboards tracking device health, subscription retention and feature usage
- Analyse A/B tests on new app features and report on whether changes worked
- Investigate sensor readings over time to find faulty devices and seasonal patterns
- Check incoming data for gaps and errors, and fix the root cause with engineering
- Present findings clearly to colleagues who are not data specialists

Essential
- Advanced SQL, including window functions
- Python for data analysis, especially pandas
- Experience with a BI tool such as Looker, Power BI or Tableau
- Sound grasp of statistical methods, including hypothesis testing and A/B test analysis
- At least 2 years' experience in a data analyst role
- A degree in a quantitative subject (maths, statistics, economics, science or similar), or equivalent experience
- Able to communicate findings to non-technical stakeholders
- Strong attention to detail and care for data quality
- Comfortable working collaboratively with product and engineering teams

Desirable
- Experience with dbt
- Experience with Google BigQuery
- Version control with Git
- Experience analysing time-series or IoT sensor data
- Background in agriculture, agritech or a SaaS business
- Working knowledge of GDPR

What we offer
25 days' holiday plus bank holidays, 6% pension contribution, a learning budget of £1,000 a year and the occasional muddy-boots day out on a customer farm.

To apply, send your CV and a short note about a piece of analysis you're proud of.
````

### CV

````
HARRIET OSEI
Norwich

PROFILE
Data analyst with 4 years' experience in a SaaS business. Strong in advanced SQL including window functions, Python (pandas) and Looker. Experienced in communicating findings to non-technical stakeholders and working collaboratively with product and engineering teams. High attention to detail and a focus on data quality.

EXPERIENCE
Data Analyst, Brightloop Software, Norwich — 2021 to present
- Write advanced SQL with window functions in Google BigQuery to analyse product usage.
- Build and maintain dbt models for the core reporting layer, using Git version control and code review.
- Design Looker dashboards for sales, customer success and product teams.
- Run A/B test analysis and hypothesis testing for onboarding experiments.
- Analyse time-series data from device event logs to spot usage trends and anomalies.
- Present findings to non-technical stakeholders in monthly business reviews.
- Lead data quality checks and reconciliations, with strong attention to detail.

Junior Data Analyst, Kestrel Insurance Services, Ipswich — 2020 to 2021
- Built Power BI reports on claims volumes.
- Used Python (pandas) to clean and automate monthly data extracts.
- Worked collaboratively with product and engineering teams on a new claims portal.

EDUCATION
BSc Mathematics and Statistics, Northgate University, 2:1

SKILLS
SQL (window functions), Python (pandas), Looker, Power BI, Google BigQuery, dbt, Git, A/B testing, hypothesis testing, time-series analysis
````

## 28. heldout--accountant--strong_literal (heldout, strong_literal)

### Job ad

````
Management Accountant
Humber Shoreline Buses Ltd, Hull (hybrid, three days a week in the office)
Salary £42,000 to £47,000 plus benefits

Humber Shoreline Buses is an independent bus operator. We run 140 vehicles from four depots across East Yorkshire and carry around nine million passengers a year on commercial and council-tendered routes. We are looking for a Management Accountant to join our finance team of five, reporting to the Financial Controller. You will help depot and operations managers understand what drives cost and revenue at each site.

What you will do
- Prepare the monthly management accounts for each depot and the consolidated company, to a working-day-5 deadline
- Carry out variance analysis against budget and forecast, and explain the results to depot managers and the operations director
- Lead the annual budget process and quarterly reforecasts
- Complete balance sheet reconciliations, accruals and prepayments
- Maintain the fixed asset register for our fleet, including depreciation
- Prepare Bus Service Operators Grant (BSOG) claims and support council contract reporting
- Improve our reporting by moving more of it from spreadsheets into Power BI
- Visit depots regularly to build relationships with operational managers

Essential
- CIMA, ACCA or ACA qualified, or finalist
- Proven experience preparing monthly management accounts
- Budgeting and forecasting experience
- Variance analysis
- Balance sheet reconciliations
- Advanced Excel (pivot tables, XLOOKUP/VLOOKUP)
- Experience using Sage 200 or a similar accounting system
- Ability to explain financial information clearly to non-finance managers
- Strong attention to detail
- Able to work to tight month-end deadlines

Desirable
- Power BI
- Experience in transport, logistics or another multi-site business
- Fixed asset register and depreciation experience
- Experience of grant claims, ideally BSOG
- Degree in accounting, finance or a related subject
- Full UK driving licence (for depot visits)

What we offer
- 25 days' holiday plus bank holidays
- Free travel on our network for you and your household
- Study support for qualified staff, including CPD funding
- Pension with 6% employer contribution
- A small, friendly team where your work is seen and used

To apply, send your CV and a short covering note to our finance team. Closing date is four weeks from the date of this advert.
````

### CV

````
Hannah Brightwell
Hull | hannah.brightwell@example.com | 07700 900412

Profile
CIMA qualified Management Accountant (ACMA, CGMA) with seven years' experience in transport and logistics. Experienced in preparing monthly management accounts, budgeting and forecasting, and variance analysis for a multi-site business. Strong attention to detail and able to work to tight month-end deadlines.

Experience
Management Accountant, Eastgate Freight Services Ltd, Hull, 2020 to present
- Prepare monthly management accounts for five depots and the consolidated group by working day 5
- Lead the annual budget and quarterly reforecasts with depot managers
- Carry out variance analysis against budget and forecast and present results to the operations board
- Explain financial information clearly to non-finance managers at monthly depot reviews
- Complete balance sheet reconciliations, accruals and prepayments
- Maintain the fixed asset register for 210 HGVs and trailers, including depreciation
- Built Power BI dashboards for depot cost per mile and fuel usage
- Use Sage 200 daily; advanced Excel including pivot tables and XLOOKUP

Assistant Accountant, Ridings Community Transport, Selby, 2017 to 2020
- Prepared grant claims for local authority and lottery funders
- Posted journals and reconciled bank and control accounts in Sage 200
- Supported the year-end audit

Education and qualifications
CIMA Chartered Global Management Accountant, 2021
BA (Hons) Accounting and Finance, University of Lincoln, 2017

Skills
Monthly management accounts, budgeting and forecasting, variance analysis, balance sheet reconciliations, Sage 200, advanced Excel, Power BI, fixed asset register, grant claims

Other
Full UK driving licence
````

## 29. heldout--technical-writer--strong_literal (heldout, strong_literal)

### Job ad

````
Technical Writer
Harrowgate Agritech Ltd – Lincoln (hybrid, 3 days on site)
£34,000–£40,000 + pension + profit share

Harrowgate Agritech designs and builds precision seed drills and crop sprayers, along with the FieldLink tablet app that controls them. Our machines are sold across the UK and Europe. We are growing our documentation team and need a Technical Writer who is equally comfortable on the workshop floor and in a software release cycle.

What you'll do
- Write and maintain operator manuals, maintenance manuals and safety instructions for our machines
- Produce in-app help and release notes for the FieldLink app
- Interview design engineers and service technicians to gather information, and attend machine builds and field trials
- Author and reuse content in DITA XML using MadCap Flare
- Make sure safety information meets the Machinery Directive and ISO 20607
- Prepare source content for translation into seven languages
- Track documentation tasks alongside engineering in Jira

Essential
- At least 3 years' experience as a technical writer
- Experience writing operator or maintenance manuals for machinery or other hardware products
- Structured authoring in DITA XML
- Hands-on experience with MadCap Flare
- Writing in Simplified Technical English (ASD-STE100)
- Working knowledge of the Machinery Directive and ISO 20607 requirements for instruction handbooks
- Excellent written English and strong attention to detail
- Confident working with engineers and subject matter experts to gather information
- Degree in an engineering, scientific or communications-related subject, or equivalent

Desirable
- Creating technical illustrations in Adobe Illustrator
- Using Git for version control of documentation
- Familiarity with Jira
- Experience documenting software, such as in-app help or release notes, in Markdown
- Membership of the ISTC (Institute of Scientific and Technical Communicators)
- Full UK driving licence (field trials take place across Lincolnshire)
- Experience preparing content for translation and localisation

What we offer
- 25 days' holiday plus bank holidays
- Hybrid working after probation
- Training budget, including STE and Flare courses
- Free on-site parking

To apply, send your CV and two short writing samples. We welcome applications from people at all stages of their careers.
````

### CV

````
Fiona Delaney
Grantham, Lincolnshire | fiona.delaney@example.com | 07700 900412

Profile
Technical writer with 6 years' experience writing operator manuals, maintenance manuals and safety instructions for machinery. Skilled in structured authoring in DITA XML, MadCap Flare and Simplified Technical English (ASD-STE100). Excellent written English and strong attention to detail.

Experience
Senior Technical Writer, Kestrel Compaction Equipment, Newark (2021–present)
- Write and maintain operator manuals and maintenance manuals for rollers and plate compactors
- Author reusable topics in DITA XML using MadCap Flare
- Ensure safety information meets the Machinery Directive and ISO 20607 requirements for instruction handbooks
- Work with engineers and subject matter experts to gather information, attending machine builds and field trials
- Create technical illustrations in Adobe Illustrator
- Prepare content for translation and localisation into nine languages
- Track documentation tasks in Jira

Technical Writer, Orrin Pumps Ltd, Lincoln (2018–2021)
- Wrote installation and maintenance manuals for industrial pumps in Simplified Technical English (ASD-STE100)
- Documented the PumpWatch monitoring software, writing in-app help and release notes in Markdown
- Used Git for version control of documentation

Education
BSc (Hons) Mechanical Engineering, 2017

Skills
DITA XML, MadCap Flare, Simplified Technical English, Adobe Illustrator, Git, Jira, Markdown

Additional
Full UK driving licence
````

## 30. heldout--security-analyst--strong_reworded (heldout, strong_reworded)

### Job ad

````
SOC Analyst - Aire & Wharfe Water Services, Bradford (hybrid, 3 days on site)

Aire & Wharfe Water Services supplies drinking water and treats wastewater for over a million customers across West and North Yorkshire. Our in-house Security Operations Centre protects both our corporate IT estate and the operational technology (OT) that runs our treatment works and pumping stations. We are growing the team and looking for an analyst who wants to defend critical national infrastructure.

What you will do
- Monitor, triage and investigate security alerts across our Microsoft security stack.
- Lead first-line incident response, following documented playbooks and escalating where needed.
- Write KQL queries for threat hunting and to tune analytics rules in Microsoft Sentinel.
- Investigate endpoint activity and contain compromised devices.
- Map detections and incidents to the MITRE ATT&CK framework.
- Produce clear incident reports for IT, engineering and senior managers.
- Work with IT and operational engineering teams to contain threats without disrupting water services.
- Take part in an on-call rota (roughly one week in six, paid allowance).

Essential
- At least one year's experience in a SOC or security operations role.
- Experience with a SIEM platform, ideally Microsoft Sentinel.
- Ability to write KQL (Kusto Query Language) queries.
- Hands-on experience with an EDR tool, ideally Microsoft Defender for Endpoint.
- Working knowledge of the MITRE ATT&CK framework.
- Experience of incident triage and response using documented playbooks.
- Good understanding of networking: TCP/IP, DNS and firewalls.
- Clear written communication, including incident reports.
- A calm, methodical approach under pressure.
- Ability to work collaboratively with IT and operational engineering teams.
- Willingness to join an on-call rota.

Desirable
- CompTIA Security+ or CySA+.
- Microsoft SC-200 (Security Operations Analyst).
- Awareness of OT/ICS security (e.g. SCADA, IEC 62443).
- Scripting in Python or PowerShell.
- A degree in cyber security, computing or a related subject.

What we offer
Salary £36,000 - £42,000, on-call allowance, 27 days' holiday plus bank holidays, defined contribution pension up to 10%, and a funded certification budget. Successful candidates will need to pass BPSS checks and be willing to undergo SC clearance.
````

### CV

````
AOIFE BRENNAN
Halifax | aoife.b@example.org | 07700 900456

ABOUT ME
Security analyst with two and a half years on a 24x7 monitoring desk, plus an earlier IT role in food manufacturing where I looked after factory systems. I like getting to the bottom of odd alerts and explaining them in plain English.

WORK HISTORY
Security Operations Analyst (Tier 1 then Tier 2) - Kestrel Cyber Defence, Huddersfield (2022 - now)
- Triaged alerts in Sentinel and built Kusto hunting queries to find suspicious sign-ins.
- Used MDE to pull device timelines and isolate compromised laptops.
- Tagged detections against ATT&CK techniques (e.g. T1566 phishing, T1059 scripting).
- Worked through runbooks for phishing, malware and account compromise, handing over to senior staff when needed.
- Wrote up incidents so managers could understand what happened and what we did about it.
- Kept a level head during a ransomware scare at 3am and worked it through step by step.
- Worked closely with the desktop and network teams to block and clean up threats.
- Happy to do out-of-hours cover; currently on the standby rota.
- Wrote PowerShell scripts to bulk-check file hashes and user accounts.

IT Technician - Holme Valley Foods, Brighouse (2019 - 2022)
- Looked after the segmented SCADA network on the factory floor alongside the engineering team.
- Managed firewall rules, VLANs and DNS; comfortable reading packet captures and troubleshooting routing.

QUALIFICATIONS
- BSc Computer Science - Northern Fells University (2019)
- CompTIA CySA+

TOOLS
Sentinel, KQL, MDE, Wireshark, PowerShell, ATT&CK Navigator.
````

## 31. heldout--customer-service--strong_reworded (heldout, strong_reworded)

### Job ad

````
Customer Service Advisor – Repairs Contact Centre
Calder Vale Homes – Wakefield (office-based, hybrid after training)
£23,400 per year, 37 hours, shift rota

Calder Vale Homes is a not-for-profit housing association managing around 9,000 homes across West Yorkshire. Our Repairs Contact Centre is the first point of contact for tenants reporting a leak, a broken boiler or a damp problem. We want advisors who get it right first time and treat every tenant with respect.

What you'll do
- Handle inbound calls, emails and webchat from tenants about repairs, rent and tenancy queries
- Raise and schedule repair jobs, booking appointments with our in-house trades teams
- Record every contact accurately on our CRM system
- Identify vulnerable tenants and make referrals to our tenancy support team
- Resolve issues at first contact wherever possible and log complaints using our complaints procedure
- Meet team KPIs including average handling time, first contact resolution and customer satisfaction scores

Essential
- At least 6 months' experience in a contact centre or customer service role
- Experience handling inbound calls, emails and webchat
- Experience using a CRM system
- Accurate data entry with a typing speed of at least 35 wpm
- Confident using Microsoft Outlook and Word
- GCSE English and Maths at grade 4/C or above (or equivalent)
- Clear, friendly telephone manner
- Empathy and patience when supporting vulnerable customers
- Experience working to KPIs such as average handling time and first contact resolution
- Able to work a shift rota between 8am and 8pm, including one Saturday in four

Desirable
- Experience in social housing or repairs scheduling
- Working knowledge of GDPR and data protection
- Experience of complaint handling
- A customer service qualification, such as the Level 2 Customer Service Practitioner apprenticeship or an NVQ in Customer Service
- Experience using Microsoft Dynamics 365

What we offer
- 26 days' holiday plus bank holidays, rising with service
- Four-week paid training programme
- Pension with 6% employer contribution
- Free on-site parking

To apply, send your CV and a short covering note telling us about a time you helped a customer who was having a difficult day. Closing date: 14 March.
````

### CV

````
TARIQ BENYON
Barnsley | t.benyon@example.com | 07700 900587

ABOUT ME
Contact centre adviser with 2+ years on the phones and online. I'm calm with upset or elderly callers, I like sorting out problems properly the first time, and I'm careful and accurate with records.

WORK HISTORY
Customer Adviser – Ridgeway Home Insurance, Barnsley | Mar 2022 – present
- Take 60+ incoming calls a day, plus email and live chat queries about claims
- Update policy and claim records in Salesforce
- Hit targets on AHT, FCR and NPS most months; top 3 in team for Q3 2023
- Spot callers in vulnerable circumstances (bereavement, ill health) and take extra time with them, arranging callbacks where needed
- Deal with escalated complaints and draft final response letters
- Use MS Dynamics for claims notes since the 2023 system move
- Work a rotating shift pattern, weekends included

Sales Assistant – Halden Outdoor, Barnsley | 2020 – 2022
- Till work, returns and phone orders

EDUCATION
9 GCSEs incl. English Language 6 and Maths 5

SKILLS
- Typing 52 wpm
- MS Office – Outlook, Word, Excel
- Data protection (GDPR) training refreshed yearly
- Friendly, clear phone voice – regular positive call-quality feedback
- Work closely with the team and share tips with new starters
````

## 32. heldout--bi-analyst-nhs--strong_reworded (heldout, strong_reworded)

### Job ad

````
Business Intelligence Analyst – Band 6
Northern Lakes Ambulance Service NHS Trust – Penrith (hybrid, 2 days a week at our Carleton House HQ)
£37,338 – £44,962 per annum, 37.5 hours per week, permanent

Our Performance and Information team turns 999, NHS 111 and patient transport data into information that helps control room managers, clinicians and the Trust Board make better decisions. We are moving our reporting from legacy spreadsheets to a modern Power BI estate. We are looking for a Business Intelligence Analyst to join a small, friendly team and help us get there.

What you will do
- Write and maintain SQL queries and stored procedures against our SQL Server data warehouse
- Design, build and publish Power BI dashboards and reports for operational and clinical leads
- Produce response-time reporting against the Ambulance Response Programme (ARP) standards and support the monthly AmbSYS submission to NHS England
- Validate data and investigate data quality issues with source system owners (CAD and electronic patient records)
- Present findings to non-technical colleagues, from duty managers to directors
- Make sure all reporting follows Trust information governance policy and UK GDPR

Essential
- Strong SQL skills (T-SQL / SQL Server)
- Experience building Power BI reports and dashboards
- Data modelling in Power BI, including DAX measures
- Advanced Excel
- Degree in a numerate subject, or equivalent experience
- Experience working with NHS or other healthcare data
- Experience of data validation and data quality checking
- Understanding of information governance and UK GDPR
- Ability to explain data clearly to non-technical audiences
- High attention to detail
- Ability to manage your own workload and meet deadlines

Desirable
- Python or R for analysis
- Statistical process control (SPC) charts, ideally using the NHS Making Data Count approach
- Knowledge of ARP response standards and AmbSYS returns
- ETL experience, for example SSIS
- Experience with Microsoft Azure or Microsoft Fabric
- Microsoft PL-300 (Power BI Data Analyst) certification

What we offer
NHS Pension Scheme, 27 days' annual leave rising with service plus bank holidays, flexible and hybrid working, and protected time for training and Analysis in Health community events.

Interviews will include a short practical SQL and Power BI exercise. We welcome applications from people with lived experience of using ambulance services and from those returning to work.
````

### CV

````
DANIEL PRYCE
Lancaster | contact details on request

ABOUT ME
Data analyst who has spent six years making sense of hospital activity data. Happiest writing T-SQL, building PBI reports people actually use, and sitting down with ward managers to talk through what the numbers mean.

WORK HISTORY
Senior Information Analyst, Lune Valley Hospitals NHS Foundation Trust, Lancaster – 2021 to now
- Write T-SQL views and procs on our MS SQL warehouse covering ED attendances, admissions and SUS submissions
- Built 20+ PBI apps for divisional leads; set up star schemas and wrote the measures in DAX (time intelligence, rolling 12-month averages)
- Moved our nightly loads from old scripts to Azure Data Factory pipelines
- Chased down duplicate NHS numbers and mismatched discharge dates, and agreed fixes with the EPR team so the same errors stopped coming back
- Ran XmR charts in R to show whether changes in ED waits were real or just noise
- Walked matrons and ops managers through the numbers in plain English at monthly performance meetings
- Kept on top of weekly SitReps and monthly national returns alongside ad hoc requests – never missed a submission

Information Officer, Lune Valley Hospitals NHS Foundation Trust – 2018 to 2021
- Heavy Excel user: Power Query, pivots, XLOOKUP, macros
- Handled patient-identifiable data under Caldicott principles and the DPA 2018; completed IG training every year and helped draft a DPIA for a new data feed

EDUCATION
BSc Economics and Statistics, 2:1 (2018)

STRENGTHS
Careful and accurate – I double-check every figure before it leaves the team. Calm under pressure when the board pack is due.
````

## 33. heldout--scrum-master--partial (heldout, partial)

### Job ad

````
Scrum Master – Train Control Software
Castlegate Signalling Software Ltd – Derby (hybrid, 2 days a week in the office)
£52,000–£60,000 + pension + 25 days' leave

Castlegate builds the timetable planning and train control software used by rail operators across the UK. Our engineering group of around 40 people works in four cross-functional squads. Because our products feed into safety-critical systems, we balance agile delivery with rigorous assurance. We are looking for a Scrum Master to join two of those squads and help them deliver predictably.

What you'll do
- Facilitate Scrum ceremonies for two squads: sprint planning, daily stand-ups, sprint reviews and retrospectives.
- Coach and mentor team members and product owners in Scrum and Kanban practices.
- Identify and remove impediments, escalating where needed.
- Track and report agile metrics such as velocity, cycle time and burn-up charts, and use them to drive improvement.
- Manage stakeholders across engineering, safety assurance and our customer delivery team.
- Maintain team boards and documentation in Jira and Confluence.
- Work with our DevOps engineers to shorten feedback loops through the release pipeline.

Essential
- At least two years' experience as a Scrum Master for software development teams.
- Professional Scrum Master (PSM I) or Certified ScrumMaster (CSM) certification.
- Strong working knowledge of Jira and Confluence.
- Experience tracking agile metrics (velocity, cycle time, burn-up charts).
- Proven ability to facilitate Scrum ceremonies.
- Practical experience with Kanban.
- Excellent stakeholder management skills.
- Ability to coach and mentor teams.
- A proactive approach to removing impediments and solving problems.

Desirable
- SAFe Scrum Master (SSM) certification.
- Experience in a regulated or safety-critical environment, ideally rail, aerospace or medical devices.
- Understanding of CI/CD and DevOps practices.
- A degree in computing or a related subject.
- Experience with Miro or similar remote collaboration tools.
- Confident conflict resolution skills.

How to apply
Send your CV and a short covering note through our careers page. We are happy to discuss reasonable adjustments at any stage of the process.
````

### CV

````
AISLING BRENNAN
Derby | aisling.brennan@example.com

PROFILE
Delivery coordinator who has spent the last year acting as Scrum Master for a small development team. Organised, good with people and keen to move into a full Scrum Master role. Working towards PSM I.

EXPERIENCE
Delivery Coordinator (acting Scrum Master) – Larchmere Logistics Software, Derby (2023–present)
- Facilitate sprint planning, daily stand-ups, sprint reviews and retrospectives for a team of six.
- Manage the team's Jira board and keep Confluence pages up to date.
- Run a Kanban board for support tickets.
- Stakeholder management with warehouse operations clients and our account managers.
- Chase down and remove impediments, such as waiting on test data or access requests.
- We don't yet track velocity or cycle time formally; this is something I want to learn.
- Run retrospectives using Miro.

Project Administrator – Larchmere Logistics Software, Derby (2020–2023)
- Maintained project plans, RAID logs and meeting notes.
- Booked release windows with customers.

Customer Service Advisor – Pennine Freight Ltd, Chesterfield (2018–2020)
- Handled customer queries and delivery issues.

EDUCATION
BSc (Hons) Business Information Technology, De Montfort University, 2018

TRAINING
- Working towards Professional Scrum Master (PSM I), exam booked
- Agile Fundamentals one-day course

SKILLS
Jira, Confluence, Miro, Kanban, Excel, stakeholder management
````

## 34. heldout--warehouse-operative--partial (heldout, partial)

### Job ad

````
Yard Operative – Forklift (Counterbalance)
Pennine Timber & Building Supplies – Huddersfield
Full time, 42.5 hours, Monday to Friday 7:00–16:30 plus one Saturday morning in four. £12.90 per hour.

Pennine Timber & Building Supplies is an independent builders' merchant serving trade customers across Kirklees and Calderdale. Our open yard holds timber, sheet materials, aggregates and heavy building products, and we run our own fleet of rigid and crane-offload lorries. We are looking for an experienced forklift operator to join our yard team of eight.

Responsibilities
- Unloading incoming deliveries from HGVs and curtain-siders and putting stock away in the correct racking or bays
- Picking and loading customer orders onto our delivery vehicles and customer vans in the right sequence
- Stacking timber and sheet materials safely, using bearers and straps
- Booking stock in and out with handheld scanners
- Carrying out daily pre-use checks on forklifts and reporting faults
- Keeping the yard tidy, safe and clear of obstructions
- Helping trade counter customers with collections

Essential
- Valid counterbalance forklift licence (RTITB or ITSSAR accredited)
- At least 12 months' experience operating forklifts in a yard or warehouse
- Experience loading and unloading HGVs
- Good understanding of manual handling and safe stacking
- Willing to work outdoors in all weathers
- Confident using handheld scanners
- Clear communication with drivers, colleagues and trade counter staff
- Reliable and punctual

Desirable
- Side-loader or rough terrain forklift licence
- Knowledge of timber, sheet materials or building products
- Full UK driving licence
- First Aid at Work certificate
- Experience with BisTrack or a similar merchant stock system

What we offer
- 25 days' holiday plus bank holidays
- Overtime paid at time and a half
- Company pension and staff discount
- Full PPE and winter workwear provided
- Paid refresher training and further licences for the right person

To apply, send your CV to our yard manager. We are a small, friendly team and will reply to every applicant.
````

### CV

````
Jordan Pickles
Halifax

PROFILE
Warehouse operative with two years' reach truck experience in an indoor chilled distribution centre. Looking to move into a yard role with more variety. I hold a reach truck licence but have no counterbalance licence yet – I am booked on a novice counterbalance course next month.

EXPERIENCE
Warehouse Operative – Coldline Foods DC, Brighouse (2022–present)
- Operating reach trucks to put away and replenish pallets at height
- Picking orders on pick faces using a handheld scanner
- Following manual handling procedures and stacking pallets safely within height limits
- Mostly pick-face and put-away work; I have not yet loaded or unloaded HGVs as this is done by the goods-in team
- Rotating stock by date and reporting shortages to the shift supervisor
- 98% attendance and never late in 2024

Retail Assistant – ValuePlus Stores, Halifax (2019–2022)
- Unpacking deliveries and filling shelves
- Serving customers on the till
- Cashing up at the end of shifts

TRAINING
- Reach truck licence – RTITB (2022)
- Manual handling (in-house)
- Full UK driving licence

EDUCATION
Calder High School – GCSEs including English and Maths

INTERESTS
Five-a-side football and cycling. I am keen to learn and pick things up quickly.
````

## 35. heldout--product-manager--partial (heldout, partial)

### Job ad

````
Digital Product Manager – Resident Services
Ribble Vale Homes, Preston (hybrid, two days a week in the office)
Permanent, full time

Ribble Vale Homes is a not-for-profit housing association managing around 14,000 homes across Lancashire. Our residents increasingly want to report repairs, pay rent and manage their tenancy online. We are building a small in-house digital team, and we are looking for a Digital Product Manager to own our resident portal and repairs app.

You will work with a delivery team of developers, a designer and a tester, and with an external development partner. You will spend time with residents, housing officers and the repairs team to understand what is and isn't working, then decide what we build next.

What you'll do
- Own the vision, roadmap and backlog for the resident portal and repairs app
- Plan and run user research with residents, including older and disabled residents and those who are less confident online
- Turn research and data into well-defined user stories the team can deliver
- Measure the impact of changes and report progress to the leadership team
- Make sure our services are accessible and meet legal accessibility requirements
- Work with our development partner on priorities, releases and quality

Essential
- At least three years' experience as a product manager or product owner on digital services
- Working knowledge of agile methods such as Scrum or Kanban
- Writing user stories with clear acceptance criteria
- Managing a product backlog in Jira
- Planning and running user research and usability testing
- Using analytics data, ideally Google Analytics 4, to measure outcomes and guide decisions
- Understanding of accessibility requirements, including WCAG 2.2 AA
- Strong stakeholder management, from senior leaders to frontline teams
- Able to explain technical topics clearly to non-technical audiences
- Confident prioritising work and explaining trade-offs

Desirable
- Certified Scrum Product Owner (CSPO) or a similar product certification
- Experience in social housing, local government or another regulated public service
- Familiarity with the GDS Service Standard
- Basic SQL for querying data
- Prototyping in Figma
- Experience managing third-party suppliers or agencies

What we offer
Salary £48,000–£54,000, 27 days' holiday plus bank holidays, a 6% matched pension contribution, a learning budget and flexible working. We welcome applications from people of all backgrounds, and we guarantee an interview to disabled applicants who meet the essential criteria.

To apply, send your CV and a short covering note explaining why this role interests you.
````

### CV

````
Priya Nandakumar
Blackburn

Profile
Product owner looking to step up to a full product manager role. I have 18 months' experience as a product owner, following three years as a business analyst. I have not yet led user research myself, and my experience of accessibility standards such as WCAG is limited so far, which I am keen to develop.

Experience
Product Owner, Pendle Moor Borough Council, Nelson (2023–present)
- Product owner for the council's online parking permits service.
- Work in a Scrum team with two-week sprints.
- Write user stories with acceptance criteria and maintain the product backlog in Jira.
- Run monthly updates for councillors and service managers, explaining technical changes in plain English.
- Manage stakeholders across the parking, finance and IT teams.
- Work with our third-party supplier on release planning and fixes.

Business Analyst, Pendle Moor Borough Council, Nelson (2020–2023)
- Mapped processes and gathered requirements for the revenues team.
- Wrote SQL queries to pull reports from the revenues database.
- Supported the move to a new case management system.

Education
BSc Business Management, University of Central Lancashire, 2019

Skills
Scrum, Jira, user stories, SQL, Excel, process mapping, stakeholder management
````

## 36. heldout--it-support--partial (heldout, partial)

### Job ad

````
IT Support Technician (1st/2nd Line)
Coldmere Precision Components – Telford (two sites: Telford and Bridgnorth)
£26,000–£30,000 + paid overtime | 37.5 hours, Monday to Friday | Permanent

Coldmere Precision Components machines aerospace and automotive parts for customers across Europe. Our in-house IT team of three looks after around 180 users across offices, a design department and two production floors. We are looking for an IT Support Technician to handle day-to-day 1st and 2nd line support and help keep production running.

What you'll do
- Log, prioritise and resolve incidents and requests through our Freshservice ticketing system
- Support Windows 10 and Windows 11 laptops, desktops and shop-floor terminals
- Create and manage user accounts, groups and permissions in Active Directory
- Administer Microsoft 365, including Exchange Online mailboxes, Teams and licensing
- Troubleshoot hardware faults, printers, label printers and handheld barcode scanners
- Diagnose basic network issues (TCP/IP, DHCP, DNS) and escalate to our network partner where needed
- Set up new starters and build devices
- Travel between our Telford and Bridgnorth sites as required

Essential
- At least one year's experience in a 1st or 2nd line IT support role
- Good working knowledge of Windows 10/11 desktop support
- Active Directory user and group administration
- Microsoft 365 administration (Exchange Online, Teams)
- Experience using a ticketing system / ITSM tool
- Understanding of basic networking: TCP/IP, DHCP and DNS
- Hardware troubleshooting, including printers and peripherals
- Clear communication with non-technical users
- Well organised and able to prioritise a busy workload
- Full UK driving licence

Desirable
- CompTIA A+ certification
- ITIL 4 Foundation
- Experience with Microsoft Intune or Autopilot
- PowerShell scripting for routine tasks
- Experience supporting manufacturing or warehouse systems, such as an ERP (we use Sage X3) and barcode scanners
- Familiarity with Veeam backup

What we offer
25 days' holiday plus bank holidays, company pension, free on-site parking, a fuel allowance for travel between sites, and funded training towards industry certifications.

To apply, send your CV to our HR team quoting reference ITS-24.
````

### CV

````
CALLUM BREEN
Wolverhampton, West Midlands | Contact details on request

PROFILE
1st line service desk analyst with just over a year in the role, looking for a step up into a broader IT support position where I can build my admin skills.

EXPERIENCE
1st Line Service Desk Analyst – Peakhurst Insurance Services, Wolverhampton (Feb 2023–present)
- Handle around 40 calls and emails a day from 300 staff
- Log and update every call in ManageEngine ServiceDesk Plus
- Support Windows 10 and Windows 11 laptops: Outlook profiles, mapped drives, software installs, updates
- Swap faulty keyboards, mice and monitors, and fix printer jams and paper feed errors
- Talk callers through fixes step by step, explaining things clearly to people who aren't confident with computers
- Password resets through the self-service portal; I have no hands-on Active Directory administration yet, as account changes are handled by 2nd line
- I've used Microsoft 365 as an end user only and have no admin experience with it

Customer Service Adviser – Tallis Mobile, Wolverhampton (2020–2023)
- Dealt with customer queries about phones and broadband in store
- Regularly hit customer satisfaction targets

QUALIFICATIONS
- CompTIA A+ (2023)
- Networking (TCP/IP, DNS) is an area I'm still learning – currently working towards CompTIA Network+
- GCSEs including English, Maths and ICT

ADDITIONAL INFORMATION
I don't currently hold a driving licence (lessons booked).
Interests: building PCs, five-a-side football.
````

## 37. heldout--qa-automation--career_changer (heldout, career_changer)

### Job ad

````
QA Automation Engineer
Harrowgate Freight Systems, Swindon (hybrid, 2 days a week in the office)
£45,000 to £52,000

Harrowgate Freight Systems builds the route-planning platform and driver app used by more than 300 UK haulage firms. Our web dashboard, REST APIs and Android/iOS driver app ship every two weeks. We want to grow our automated test coverage so that releases stay calm and predictable. You will join a squad of six developers, a product owner and one other QA engineer.

What you'll do
- Design, write and maintain automated end-to-end tests for our web dashboard using Playwright and TypeScript
- Build and extend automated tests for our driver app with Appium
- Test our REST APIs, checking contracts, error handling and data integrity
- Run test suites in our GitLab CI pipelines and keep them fast and reliable
- Query our databases with SQL to set up test data and verify results
- Raise clear, reproducible bug reports and work with developers to resolve them
- Take part in sprint planning, refinement and retrospectives

Essential
- At least two years' experience in a test automation role
- Playwright with TypeScript (or strong Cypress/JavaScript experience and a willingness to move across)
- API testing of REST services using Postman or a similar tool
- Mobile app test automation with Appium
- Running automated tests in CI pipelines (we use GitLab CI)
- Working knowledge of SQL
- Version control with Git
- Experience working in an Agile/Scrum team
- Clear written communication, especially in bug reports
- Strong attention to detail

Desirable
- ISTQB Foundation Level certification
- BDD using Cucumber and Gherkin
- Performance testing with k6 or JMeter
- Docker
- Experience with AWS
- A degree in Computer Science or a related subject
- Experience mentoring junior testers

What we offer
- 25 days' holiday plus bank holidays
- 6% matched pension
- A £1,000 yearly training budget
- A rack of real test devices, so you are not stuck with emulators
- Free parking at our Swindon office

To apply, send your CV. A short note about a test suite you are proud of is welcome but optional. We interview with a 45-minute technical conversation. There is no unpaid take-home task.
````

### CV

````
Rhiannon Dace
Aspiring QA Automation Engineer | Swindon | r.dace@example.com

Profile
Quality inspector with eight years in automotive manufacturing, now moving into software test automation. I am used to working to tight tolerances with strong attention to detail, and to writing clear reports that engineers can act on. I completed a 16-week test automation bootcamp in 2024.

Projects
Bookshop test suite (personal project, GitHub)
- End-to-end tests for a demo shop website written in Playwright with TypeScript
- API tests against the site's REST endpoints using Postman
- Tests run automatically on every push with GitHub Actions
- Code kept in Git with small, descriptive commits
- README explains how to run the suite and how each test maps to a user journey

Experience
Quality Inspector, Wexcombe Automotive Components, Swindon (2016 to 2024)
- Inspected machined parts against drawings and specifications; caught out-of-tolerance batches before shipping
- Wrote non-conformance reports explaining the fault, how to reproduce the measurement and the likely cause
- Trained and mentored five new inspectors on measuring equipment and procedures
- Took part in lean and continuous improvement workshops with production engineers

Production Operative, Wexcombe Automotive Components, Swindon (2014 to 2016)
- Ran CNC machines and carried out first-off checks

Training and Certification
- Test Automation Bootcamp, Fernhill Code Academy (2024)
- ISTQB Foundation Level (2024)
- HNC Mechanical Engineering (2015)

Skills
Playwright, TypeScript, Postman, Git, GitHub Actions, root cause analysis, report writing
````

## 38. heldout--primary-teacher--career_changer (heldout, career_changer)

### Job ad

````
Class Teacher – Year 3/4 Mixed-Age Class
Fellside Church of England Primary School, near Kirkby Lonsdale
Part of the Lune Valley Learning Trust
Full-time, permanent, from September. MPS/UPS.

Fellside is a small village school of 92 pupils, organised into four mixed-age classes. We sit at the edge of the fells and make full use of our outdoor space, with a weekly Forest School afternoon for every class. We are looking for a skilled, caring Key Stage 2 teacher to lead our Year 3/4 class. Our staff team is small, so everyone pitches in, and you will be well supported by the Trust's subject networks and a dedicated teaching assistant.

The role
- Plan and teach engaging lessons across the curriculum for a mixed Year 3/4 class of around 24 pupils.
- Use a two-year rolling programme so that both year groups cover the full Key Stage 2 National Curriculum.
- Assess pupils regularly, track their progress and contribute to termly pupil progress meetings.
- Adapt teaching for pupils with special educational needs and disabilities, working with our SENCO on support plans.
- Keep parents well informed and build strong home-school links.
- Contribute to the life of the school, including collective worship, trips and the annual residential.

Essential
- Qualified Teacher Status (QTS)
- A degree
- Successful experience teaching in Key Stage 2
- Experience teaching mixed-age classes
- Secure knowledge of the Key Stage 2 National Curriculum
- Effective use of assessment for learning and tracking pupil progress
- Experience adapting teaching for pupils with SEND, working with the SENCO
- Positive, consistent behaviour management
- Clear communication with parents
- Ability to work as part of a small team
- Willingness to undergo an enhanced DBS check

Desirable
- Forest School Leader Level 3 qualification
- Experience leading a curriculum subject
- Paediatric First Aid certificate
- Experience using Arbor or a similar school MIS
- Ability to lead music, such as playing an instrument or running a choir
- Full driving licence (the school is rural and not served by public transport)

We are a Church of England school and welcome applicants of all faiths and none who will support our Christian ethos.

Visits are warmly encouraged; please contact the school office to arrange one. Lune Valley Learning Trust is committed to safeguarding and promoting the welfare of children. This post is subject to an enhanced DBS check and satisfactory references. Closing date: Friday 14 March, 12 noon. Interviews will be held the following week and will include a short teaching session.
````

### CV

````
Callum Rees
Ambleside, Cumbria | Contact details on request

PROFILE
Outdoor activity instructor with eight years' experience working with primary school groups, now moving into primary teaching. I start an employment-based PGCE route to QTS in September; I do not hold QTS yet. I bring calm group management, a Forest School qualification and lots of experience reassuring nervous children and parents.

EXPERIENCE
Senior Instructor – Fellreach Outdoor Centre, Ambleside (2017–present)
- Lead residential and day visits for Year 4–6 groups from schools across Cumbria and Lancashire.
- Manage behaviour of groups of up to 15 children on crags, rivers and fells, using clear expectations and lots of praise.
- Brief parents and visiting teachers before residentials and answer their questions on the phone.
- Work as part of a team of nine instructors, sharing planning and covering each other's sessions.
- Run Forest School sessions for three local primary schools.
- Train new instructors in safeguarding procedures and session planning.

Volunteer Reading Helper – Year 3, local primary school (2024–present)
- One morning a week hearing readers and supporting a small spelling group.

EDUCATION
BSc (Hons) Outdoor Education, 2016

QUALIFICATIONS
- Forest School Leader Level 3
- Paediatric First Aid (12-hour)
- Enhanced DBS check, 2024
- Full driving licence with D1 minibus entitlement

MUSIC
Play fiddle in a local ceilidh band and lead campfire singing on every residential.

INTERESTS
Climbing, kayaking and coaching junior football.
````

## 39. heldout--cloud-engineer--career_changer (heldout, career_changer)

### Job ad

````
Cloud Platform Engineer
Saltire Tidal Power, Inverness (hybrid, 2 days a week in office), £52,000 to £60,000

Saltire Tidal Power operates tidal stream arrays in the Pentland Firth. We are building the cloud platform that brings turbine telemetry, forecasting models and business systems together. We are moving the last of our on-premises workloads into Microsoft Azure and need a Cloud Platform Engineer to join a small platform team of four.

What you'll do
- Build and maintain our Azure landing zone, subscriptions and shared networking
- Write and review infrastructure as code in Terraform, delivered through Azure DevOps pipelines
- Run and improve our AKS clusters hosting internal data services
- Manage identity and access in Entra ID, including role-based access control and managed identities
- Set up monitoring, alerting and dashboards in Azure Monitor and Log Analytics
- Automate routine tasks with PowerShell or Python
- Work with the data engineering and operational technology (OT) teams to connect site systems securely to the cloud
- Keep clear documentation and runbooks for the platform

Essential
- At least 3 years' hands-on experience engineering and operating Microsoft Azure infrastructure
- Infrastructure as code using Terraform
- Building CI/CD pipelines in Azure DevOps or GitHub Actions
- Scripting in PowerShell or Python
- Azure networking: virtual networks, private endpoints, VPN gateways or ExpressRoute
- Entra ID (Azure AD) and Azure RBAC
- Containers: Docker and Azure Kubernetes Service (AKS)
- Monitoring with Azure Monitor and Log Analytics, including KQL queries
- Clear written documentation
- A collaborative approach, working across teams with different priorities

Desirable
- A Microsoft certification such as AZ-104 (Azure Administrator) or AZ-305 (Azure Solutions Architect)
- Bicep or ARM templates
- Azure Policy and landing zone governance
- Cloud cost management (FinOps) experience
- Experience with industrial or IoT data, for example Azure IoT Hub
- A degree in computing, engineering or a related subject

What we offer
33 days' holiday including bank holidays, an 8% employer pension contribution, a training budget that covers certification exam fees, and a share of the company's annual performance bonus. Occasional travel to our Caithness operations base.

To apply, send your CV and a short note on a platform change you are proud of.
````

### CV

````
Ewan MacAskill
Thurso | ewan.macaskill@example.com

Profile
Controls and SCADA technician with eight years in renewable energy, retraining into cloud platform engineering. I have spent the last year learning Azure and building a home lab, and I bring a solid understanding of how site systems and industrial data work.

Experience
SCADA and Controls Technician, Pentland Wind Services, Thurso, 2017 to present
- Maintain SCADA servers, PLCs and process historians across 11 wind sites
- Configure site firewalls, VLANs and site-to-site VPNs back to the control room
- Wrote Python scripts to pull turbine alarms from the historian into daily reports
- Helped the IT team pilot sending turbine sensor data to Azure IoT Hub
- Wrote clear method statements and fault-finding guides used by the whole field team
- Coordinate with operators, manufacturer engineers and IT to plan outages, balancing different priorities on each side

Electrical Apprentice, Caithness Grid Contracting, Wick, 2013 to 2017
- Installation and testing of substation control panels

Cloud learning
- Microsoft Certified: Azure Fundamentals (AZ-900)
- Home lab: Terraform deploying an Azure VM, storage account and Key Vault, run from a GitHub Actions pipeline
- Currently learning Docker; not yet used Kubernetes or AKS
- No commercial Azure experience yet

Skills
Python, Terraform (home lab), GitHub Actions, SCADA, PLCs, Modbus, process historians, networking (VLANs, firewalls, VPNs)

Education
HNC Electrical Engineering, 2016
````

## 40. heldout--receptionist--career_changer (heldout, career_changer)

### Job ad

````
Front of House Receptionist – Nidd Valley Orthodontics & Implant Centre, Harrogate
Full time, 37.5 hours (Mon–Fri, one late evening to 7pm) | £23,500–£25,500

Nidd Valley Orthodontics & Implant Centre is a private specialist referral practice. We receive patients from general dental practices across North Yorkshire. Our team of two specialist orthodontists and an implant surgeon sees around 60 patients a day, from children starting braces to adults having implant treatment. We are looking for a receptionist who can give every patient a calm, professional welcome and keep a busy diary running smoothly.

Responsibilities
- Greet patients, check them in and keep clinics running to time
- Answer calls and emails, and book and rearrange appointments in our practice management software
- Process incoming referrals from general dental practitioners and send acknowledgement letters
- Take payments for consultations and treatment, set up patient finance plans and reconcile the card terminal at the end of each day
- Keep patient records accurate and confidential in line with GDPR
- Deal with queries and concerns, and escalate complaints to the Practice Manager in line with our complaints procedure
- Support the clinical team with recalls, lab work tracking and appointment reminders

Essential
- At least one year's receptionist or front-of-house experience in a healthcare or customer-facing setting
- Experience using dental practice management software such as R4, Dentally or SOE Exact
- Experience taking card payments and cashing up or reconciling takings
- Working knowledge of GDPR and patient confidentiality
- GCSE English and Maths at grade 4/C or above
- Excellent telephone manner and communication skills
- Well organised, with strong attention to detail
- Confident with Microsoft Office (Outlook, Word and Excel)

Desirable
- GDC registration as a dental nurse, or the NEBDN Certificate in Dental Reception Skills
- Experience processing referrals from other practices
- Knowledge of orthodontic or implant treatments and dental terminology
- Experience setting up patient finance (for example 0% interest payment plans)
- Calm and tactful when handling complaints

What we offer: 28 days' holiday including bank holidays, staff dental treatment, paid CPD and free on-site parking.

To apply, send your CV and a short covering note to our Practice Manager.
````

### CV

````
Gareth Okafor
Harrogate | gareth.okafor@example.com | 07700 900321

Profile
Hotel front desk supervisor with six years in hospitality, moving into dental reception. Used to a busy desk, a ringing phone and keeping guests happy. Currently studying for the NEBDN Certificate in Dental Reception Skills (exam due this spring).

Experience
Front Desk Supervisor – Montpellier Rise Hotel, Harrogate | 2019 – present
- Check in up to 80 guests a day and handle reservations by phone and email
- Take card and cash payments and cash up and reconcile takings at the end of each shift
- Handle guest complaints calmly, resolving most at the desk without escalation
- Train new receptionists and plan the desk rota in Excel
- Follow GDPR rules for guest data; completed GDPR training in 2022
- Spot and correct booking errors before arrival lists go to housekeeping

Receptionist – Montpellier Rise Hotel, Harrogate | 2017 – 2019
- Front desk, switchboard and guest enquiries
- Wrote confirmation letters and kept the events diary up to date

Education
BTEC Level 3 Extended Diploma in Travel and Tourism, 2016
GCSEs including English (C) and Maths (B), 2014

Skills
Opera PMS reservations system; Microsoft Word, Excel and Outlook; clear, friendly phone manner; cash handling
````
