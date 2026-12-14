"""Helper: the demo account's sample data, the same as the old app's (job-tracker seed_demo.py)."""

# Weighted like a real search: most in Applied, fewer further along.
STAGE_WEIGHTS = {
    "applied": 51,
    "online_assessment": 15,
    "interviewing": 14,
    "offer": 1,
    "rejected": 18,
    "withdrawn": 1,
}
OPEN_PATH = ("applied", "online_assessment", "interviewing", "offer")

# Company → its website, for the posting links.
COMPANIES = {
    "Shopify": "shopify.com",
    "RBC": "rbc.com",
    "Coveo": "coveo.com",
    "Lightspeed": "lightspeedhq.com",
    "Ubisoft": "ubisoft.com",
    "Nuvei": "nuvei.com",
    "CGI": "cgi.com",
    "TD Bank": "td.com",
    "Datadog": "datadoghq.com",
    "Notion": "notion.so",
    "Stripe": "stripe.com",
    "Atlassian": "atlassian.com",
    "Cohere": "cohere.com",
    "Wealthsimple": "wealthsimple.com",
    "Hopper": "hopper.com",
    "Intact": "intact.ca",
    "CN Rail": "cn.ca",
    "BlackBerry": "blackberry.com",
    "Hootsuite": "hootsuite.com",
    "Vidyard": "vidyard.com",
}
ROLES = (
    "Software Engineering Intern",
    "Backend Developer Intern",
    "Full Stack Intern",
    "Data Engineering Intern",
    "Platform Engineering Intern",
    "Mobile Developer Intern",
    "QA Engineering Intern",
    "DevOps Intern",
    "Machine Learning Intern",
)
# Location → work mode.
LOCATIONS = {
    "Remote, Canada": "remote",
    "Montreal, QC": "onsite",
    "Toronto, ON": "onsite",
    "Vancouver, BC": "onsite",
    "Hybrid, Montreal, QC": "hybrid",
}
NOTES = (
    "Recruiter call went well; they mentioned a team-matching round.",
    "Online assessment: two coding questions, 90 minutes.",
    "Followed up by email, no answer yet.",
    "Interview prep: review system design basics and past projects.",
    "Referral from a friend on the platform team.",
    "They asked about availability for a May start.",
)
DESCRIPTION = (
    "You'll work with a small team building internal tools and customer-facing features. "
    "We use Python, TypeScript and PostgreSQL, ship often, and pair a lot. "
    "Ideal for students who enjoy learning a large codebase and owning a project end to end."
)
