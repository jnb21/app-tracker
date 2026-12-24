"""Invented postings, and questions whose right answers are known.

They're written to be confused with each other: several mention Python, two are in customer
service, one is in French, and some questions share no word with their answer."""

POSTINGS: dict[str, tuple[str, str]] = {
    "Borealis Pay": (
        "Backend Developer Intern",
        """About the team
You will join the team that moves money between merchants and banks, about nine people.
What you will do
- Build and maintain REST APIs in Python with FastAPI
- Write SQL queries and tune slow ones in PostgreSQL
- Take part in code reviews and in the weekly on-call handover
What we ask
- Enrolled in a bachelor's degree in computer science or software engineering
- One course or project using Python
- Comfortable with Git
Nice to have
- Exposure to Docker or Kubernetes
What we offer
- $32 an hour, 37.5 hours a week
- Hybrid: three days a week in our Montreal office
- Transit pass paid by the company""",
    ),
    "Clinique Rivage": (
        "Analyste de données, stagiaire",
        """Votre mission
Vous aiderez nos cliniques à comprendre leurs temps d'attente.
Responsabilités
- Créer des tableaux de bord dans Power BI
- Nettoyer et valider les données des patients
- Présenter vos résultats aux gestionnaires chaque mois
Exigences
- Baccalauréat en statistiques, en mathématiques ou l'équivalent, en cours
- Bonne connaissance de SQL et d'Excel
- Excellente maîtrise du français; l'anglais n'est pas nécessaire
Conditions
- Poste entièrement en télétravail, partout au Québec
- Stage de quatre mois, 28 $ l'heure""",
    ),
    "Northgate Retail": (
        "Customer Support Agent",
        """The job
You answer customers by phone and chat, and find out where their parcel is.
Your day
- Handle 40 to 50 calls a day
- Log every conversation in Zendesk
- Calm down unhappy customers and offer refunds
You bring
- Fluent English and conversational Spanish
- Available on evenings and weekends, on a rotating schedule
We offer
- $21 an hour and a 20% discount in our shops
- Three weeks of paid training""",
    ),
    "Helio Robotics": (
        "Embedded Software Intern",
        """What you will work on
Firmware for warehouse robots: motor control, sensors and radio.
Tasks
- Write C and C++ for ARM microcontrollers
- Debug boards in the lab with an oscilloscope
- Write test scripts in Python
Requirements
- Third year or later in electrical or computer engineering
- You have used an RTOS or programmed a microcontroller
- Canadian citizenship or permanent residence, because of export rules
Practical
- On site in Waterloo every day; you will lift equipment up to 20 kg
- Company car available for visits to customers; a driver's licence is an asset""",
    ),
    "Quill & Fern": (
        "Frontend Developer",
        """Who we are
A small publisher of children's books, building an online reading app.
You will
- Turn Figma designs into accessible React and TypeScript components
- Make sure that people using a screen reader can enjoy every story
- Measure and improve loading speed on old phones
You have
- Two years of professional experience with React
- An eye for typography and spacing
Benefits
- Four-day week, five weeks of vacation
- Your choice of laptop
How we hire
- A short call, then a paid take-home exercise of three hours, then meeting the team""",
    ),
    "Granite Insurance": (
        "Machine Learning Engineer",
        """The role
Predict which claims need a closer look by a person.
Responsibilities
- Train and deploy models with Python and scikit-learn
- Watch models in production for drift, and explain their decisions to auditors
- Mentor two junior data scientists
Qualifications
- Master's degree in a quantitative field
- Four or more years of putting models into production
- Experience with Airflow and AWS SageMaker
Good to know
- We can sponsor work permits for candidates from abroad
- $125,000 to $150,000 a year, plus a bonus
- Interviews: one coding test on HackerRank and two technical rounds""",
    ),
    "Maple Transit": (
        "Cybersecurity Analyst Co-op",
        """Overview
Protect the systems that keep buses and trains running.
Duties
- Watch alerts in Splunk and investigate suspicious sign-ins
- Run phishing exercises for 3,000 employees
- Help patch servers during night maintenance, about once a month
Must have
- Student in information security or a related program
- Understanding of TCP/IP and Linux
- A criminal background check is done before you start
Assets
- Security+ certification
Term
- Eight months, from May to December, in Ottawa""",
    ),
    "Tidewater Games": (
        "Gameplay Programmer Intern",
        """About the project
A co-operative sailing game for PC and consoles.
You will
- Prototype game mechanics in Unity with C#
- Fix bugs found by the players of our weekly test sessions
- Work beside designers and animators
We want to see
- A portfolio with at least one finished game, even a tiny one
- Good knowledge of linear algebra
Perks
- Relocation help of $2,000 for students who move to Halifax
- Free lunch on Fridays""",
    ),
}

# (question, the companies that answer it, a passage must contain this)
QUESTIONS: list[tuple[str, set[str], str]] = [
    ("Which jobs use FastAPI?", {"Borealis Pay"}, "FastAPI"),
    ("Splunk", {"Maple Transit"}, "Splunk"),
    ("Which one uses SageMaker?", {"Granite Insurance"}, "SageMaker"),
    ("work from home", {"Clinique Rivage"}, "télétravail"),
    ("a job in French", {"Clinique Rivage"}, "français"),
    ("Who helps me get a visa?", {"Granite Insurance"}, "sponsor"),
    ("jobs where I talk to angry clients", {"Northgate Retail"}, "unhappy"),
    ("Do I have to work at night?", {"Maple Transit", "Northgate Retail"}, ""),
    ("web accessibility for blind users", {"Quill & Fern"}, "screen reader"),
    ("Which job has a homework assignment before the interview?", {"Quill & Fern"}, "take-home"),
    ("Who pays for moving to another city?", {"Tidewater Games"}, "Relocation"),
    ("making dashboards", {"Clinique Rivage"}, "tableaux de bord"),
    ("programming hardware and electronics", {"Helio Robotics"}, "ARM"),
    ("Which jobs check my criminal record?", {"Maple Transit"}, "criminal"),
    ("shorter work week", {"Quill & Fern"}, "Four-day"),
    ("Kubernetes experience", {"Borealis Pay"}, "Kubernetes"),
    ("Where would I supervise other people?", {"Granite Insurance"}, "Mentor"),
    ("Zendesk", {"Northgate Retail"}, "Zendesk"),
    ("Power BI", {"Clinique Rivage"}, "Power BI"),
    ("RTOS", {"Helio Robotics"}, "RTOS"),
    ("PostgreSQL tuning", {"Borealis Pay"}, "PostgreSQL"),
    ("Do I need to be a citizen?", {"Helio Robotics"}, "citizenship"),
]
