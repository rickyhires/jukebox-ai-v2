"""Deterministic passage pools for the fictional, English evidence reranking study."""
from itertools import product
from random import Random


VERSION = "evidence-1"
SPLIT_SIZES = {"train": 2400, "dev": 360, "test": 900}

# Each activity is a pair of interchangeable surface forms for one authored fact.
# Tools come from the same profession so a tool match alone is weak evidence.
_DOMAINS = {
    "Data engineering": (
        "Airflow|Dagster|Prefect|Spark|Databricks|Dataflow",
        "event ingestion/stream intake|data backfills/historical reloads|batch processing/batch jobs|"
        "schema validation/schema checks|pipeline monitoring/data flow observability|"
        "duplicate detection/record deduplication"),
    "Product analytics": (
        "Amplitude|Mixpanel|Heap|PostHog|SQL|Looker",
        "cohort analysis/cohort comparisons|conversion funnels/funnel reporting|"
        "retention analysis/return usage studies|experiment reporting/A-B test readouts|"
        "feature adoption analysis/feature uptake measurement|event tracking/product instrumentation"),
    "Platform engineering": (
        "Kubernetes|OpenShift|Terraform|AWS|Azure|Google Cloud",
        "cluster provisioning/cluster setup|resource quotas/capacity limits|"
        "service deployment/application rollout|workload scaling/autoscaling|"
        "storage provisioning/volume allocation|environment isolation/workspace separation"),
    "Web development": (
        "React|Vue|Angular|Svelte|TypeScript|Next.js",
        "checkout flows/purchase journeys|interactive charts/dynamic visualizations|"
        "form validation/input checks|navigation menus/site navigation|"
        "component libraries/reusable UI kits|multilingual interfaces/localized screens"),
    "Backend development": (
        "Go|Rust|Java|Python|Kotlin|C#",
        "payment reconciliation/transaction matching|invoice generation/billing document creation|"
        "message routing/event dispatch|catalog search/product lookup|"
        "order tracking/purchase status updates|inventory synchronization/stock level updates"),
    "Mobile development": (
        "Swift|Kotlin|Flutter|React Native|Dart|SwiftUI",
        "offline sync/disconnected data updates|push notifications/mobile alerts|"
        "onboarding flows/first use journeys|image uploads/photo submission|"
        "in-app purchases/mobile checkout|deep links/direct app links"),
    "Quality engineering": (
        "Playwright|Cypress|Selenium|WebdriverIO|TestCafe|Puppeteer",
        "checkout tests/purchase flow testing|browser regression checks/browser regression tests|"
        "visual comparisons/screenshot testing|form tests/input validation testing|"
        "navigation tests/site journey checks|localization tests/multilingual UI testing"),
    "Design": (
        "Figma|Sketch|Adobe XD|Framer|Penpot|Axure",
        "navigation prototypes/menu mockups|mobile layouts/phone interface design|"
        "design systems/shared interface patterns|dashboard redesign/reporting screen refreshes|"
        "checkout prototypes/purchase flow mockups|user journey maps/customer flow diagrams"),
    "Research": (
        "Dovetail|Notion|Miro|Airtable|Excel|Google Sheets",
        "interview synthesis/interview analysis|field study reporting/observational study summaries|"
        "survey coding/questionnaire tagging|usability findings/usability test summaries|"
        "feedback clustering/comment grouping|research repositories/insight libraries"),
    "Sales operations": (
        "Salesforce|HubSpot|Pipedrive|Zoho CRM|Dynamics 365|Freshsales",
        "lead routing/prospect assignment|deal forecasting/pipeline projections|"
        "account segmentation/customer grouping|sales dashboards/revenue reporting views|"
        "opportunity tracking/deal monitoring|pipeline cleanup/stale deal removal"),
    "Customer support": (
        "Zendesk|Freshdesk|Intercom|Help Scout|Front|Kustomer",
        "ticket triage/request prioritization|response templates/saved replies|"
        "queue reporting/inbox metrics|escalation workflows/issue handoff processes|"
        "ticket categorization/case tagging|support automation/service desk rules"),
    "Marketing operations": (
        "Mailchimp|Klaviyo|HubSpot|Braze|Marketo|ActiveCampaign",
        "welcome campaigns/onboarding emails|audience segmentation/subscriber grouping|"
        "retention campaigns/customer retention sequences|campaign reporting/email performance analysis|"
        "newsletter production/subscriber bulletin delivery|re-engagement campaigns/win-back sequences"),
    "Financial planning": (
        "Excel|Anaplan|Workday Adaptive Planning|Google Sheets|Pigment|Vena",
        "budget forecasting/spending projections|revenue planning/sales projections|"
        "variance analysis/budget gap reviews|scenario planning/what-if modeling|"
        "expense reporting/cost breakdowns|cash flow forecasts/liquidity projections"),
    "Supply planning": (
        "SAP|Oracle SCM|Kinaxis|Blue Yonder|Excel|Anaplan",
        "demand forecasting/demand projections|inventory planning/stock planning|"
        "replenishment scheduling/restock calendars|supplier performance reporting/vendor scorecards|"
        "capacity modeling/capacity planning|order allocation/order distribution"),
    "Project management": (
        "Asana|Jira|Monday.com|ClickUp|Trello|Smartsheet",
        "milestone tracking/delivery checkpoint monitoring|workload planning/resource allocation|"
        "dependency mapping/task dependency diagrams|release planning/launch scheduling|"
        "status reporting/progress updates|request intake/work request collection"),
    "Technical writing": (
        "Markdown|Confluence|GitBook|Notion|ReadMe|Docusaurus",
        "API documentation/developer reference guides|release notes/version change summaries|"
        "onboarding guides/getting started documentation|troubleshooting guides/problem resolution manuals|"
        "configuration manuals/setup references|integration tutorials/connector walkthroughs"),
    "Machine learning": (
        "PyTorch|TensorFlow|scikit-learn|JAX|Python|Keras",
        "text classification/document categorization|demand prediction/demand forecasting|"
        "product recommendations/item suggestions|image recognition/image classification|"
        "semantic search/meaning-based retrieval|topic clustering/topic grouping"),
    "Business intelligence": (
        "Tableau|Power BI|Looker|Metabase|Qlik Sense|Apache Superset",
        "executive scorecards/leadership metrics|inventory dashboards/stock reporting views|"
        "sales reports/revenue dashboards|customer churn dashboards/attrition reporting|"
        "service quality reporting/support quality dashboards|regional comparisons/territory analysis"),
    "Accounting": (
        "QuickBooks|Xero|NetSuite|Sage Intacct|Excel|SAP",
        "month-end reporting/monthly close reports|vendor payments/supplier disbursements|"
        "bank reconciliation/bank account matching|invoice processing/invoice handling|"
        "expense reviews/spending checks|fixed asset tracking/asset register maintenance"),
    "Learning design": (
        "Moodle|Canvas|Blackboard|Docebo|TalentLMS|Absorb LMS",
        "course publishing/lesson deployment|learner progress reporting/training completion reports|"
        "quiz design/knowledge check design|course enrollment/class registration|"
        "learning paths/course sequences|certification programs/credential courses"),
}

_SETTINGS = (
    "a retail chain", "a logistics company", "a software startup", "a travel marketplace",
    "a national distributor", "a subscription business", "a media company",
    "an online learning platform", "a consumer goods manufacturer",
)

_BRIEFS = {
    "train": (
        "Find someone who led {task} using {tool}, ideally for {setting}.",
        "Looking for an owner of {task} with {tool}. Prioritize work at {setting}.",
        "Who was responsible for {task} with {tool}? Experience at {setting} is a plus.",
        "Seek hands-on leadership of {task} using {tool}, preferably at {setting}.",
    ),
    "dev": (
        "Who has run {task} in {tool}? Favor projects for {setting}.",
        "Want a lead for {task} with {tool}, ideally from {setting}.",
    ),
    "test": (
        "Prioritize {setting}. Who took ownership of {task} using {tool}?",
        "Need evidence of leading {task} with {tool}. Give extra credit for work at {setting}.",
        "For {task} in {tool}, find a hands-on owner. Prefer experience with {setting}.",
        "Who managed {task} using {tool}? A background at {setting} would help.",
    ),
}

# Select evidence facts before rendering. The same ownership, contribution and
# setting forms occur at multiple grades. Split templates differ in surface syntax.
_CLAIMS = {
    "train": (
        "{action} {task} using {tool} at {setting}.",
        "At {setting}, I {verb} {task} with {tool}.",
        "For {setting} I {verb} {task} in {tool}.",
    ),
    "dev": (
        "I {verb} {task} for {setting}, working in {tool}.",
        "{tool} was my platform at {setting}, where I {verb} {task}.",
    ),
    "test": (
        "With {tool}, I {verb} {task} for {setting}.",
        "During my time at {setting} I {verb} {task} using {tool}.",
        "I {verb} {task} at {setting}. The project uses {tool}.",
        "{action} {task} for {setting} with {tool}.",
    ),
}

_VERBS = {
    "owner": ("led", "owned", "managed", "directed", "took responsibility for", "oversaw"),
    "builder": ("implemented", "delivered", "worked directly on", "carried out", "handled"),
    "support": ("assisted with", "helped with", "supported", "contributed to"),
    "denied": ("did not lead or work on", "never worked on", "had no involvement in"),
    "future": ("plan to lead", "would like to own", "hope to work on", "intend to oversee"),
}

_NOTES = (
    "I coordinated {n} review sessions.", "Our team covered {n} markets.",
    "We tracked {n} milestones.", "I documented {n} follow-up items.",
    "The group included {n} colleagues.", "The project ran for {n} weeks.",
    "I shared weekly summaries with {n} stakeholders.", "We completed {n} internal reviews.",
    "The work spanned {n} planning cycles.", "I prepared {n} handover documents.",
)

_GRADES = {
    "full": 3, "owner_elsewhere": 2, "builder": 2,
    "support": 1, "other_tool": 1, "builder_elsewhere": 1,
    "other_task": 0, "denied": 0, "future": 0, "mention": 0, "split": 0,
}


def _cases(split, family):
    """Reserve one task, one tool and one setting in each domain for final evaluation."""
    rng = Random(f"{VERSION}/cases/{family}")
    shared = list(product(range(5), range(5), range(7)))
    rng.shuffle(shared)
    if split == "train":
        return shared[:120]
    if split == "dev":
        return shared[120:129] + rng.sample(list(product(range(5), range(5), [7])), 9)
    cases = (shared[129:144] +
             rng.sample(list(product([5], range(5), range(8))), 10) +
             rng.sample(list(product(range(5), [5], range(8))), 10) +
             rng.sample(list(product(range(6), range(6), [8])), 10))
    rng.shuffle(cases)
    return cases


def _pool(rng):
    # Include every challenge. Vary the grade distribution and available positives.
    kinds = list(_GRADES)
    kinds += rng.choices(list(_GRADES), weights=(3, 2, 2, 2, 3, 1, 5, 2, 2, 2, 3), k=30-len(kinds))
    rng.shuffle(kinds)
    return kinds


def _render(rng, split, kind, goal, alternatives):
    task, tool, setting = goal
    other_task, other_tool, other_setting = alternatives

    def claim(role, activity, system, client):
        verb = rng.choice(_VERBS[role])
        return rng.choice(_CLAIMS[split]).format(
            action=verb.capitalize(), verb=verb, task=activity, tool=system, setting=client)

    if kind == "mention":
        main = rng.choice((
            f"A vendor was responsible for {task} with {tool} at {setting}.",
            f"The job posting mentioned {task} in {tool} for {setting}.",
            f"Attended a presentation on {task} using {tool} from {setting}.",
        ))
    elif kind == "split":
        main = claim("owner", other_task, tool, setting)
        extra = rng.choice((
            f"My colleague led {task} using {other_tool} at {other_setting}.",
            f"At {other_setting}, another team owned {task} in {other_tool}.",
        ))
        return " ".join(rng.sample([main, extra], 2))
    else:
        role = {"full": "owner", "owner_elsewhere": "owner", "builder_elsewhere": "builder",
                "other_tool": "owner", "other_task": "owner"}.get(kind, kind)
        main = claim(role, other_task if kind == "other_task" else task,
                     other_tool if kind == "other_tool" else tool,
                     other_setting if kind.endswith("_elsewhere") else setting)
    if rng.random() < .5:
        extra = claim(rng.choice(("owner", "builder", "support", "denied", "future")),
                      other_task, other_tool, other_setting)
    else:
        extra = rng.choice(_NOTES).format(n=rng.randint(2, 24))
    return " ".join(rng.sample([main, extra], 2))


def iter_groups(split):
    """Yield independent 30-way candidate pools. Never pass IDs or grades to models."""
    if split not in SPLIT_SIZES:
        raise ValueError("Expected train, dev or test.")
    used = set()
    for index, (family, (systems, activities)) in enumerate(_DOMAINS.items()):
        tools = systems.split("|")
        tasks = [t.split("/") for t in activities.split("|")]
        if split != "test":
            tools, tasks = tools[:5], tasks[:5]
        settings = _SETTINGS[:{"train": 7, "dev": 8, "test": 9}[split]]
        for number, (a, b, c) in enumerate(_cases(split, family)):
            key = f"{split}-{index:02}-{number:03}"
            rng = Random(f"{VERSION}/pool/{key}")
            task = rng.choice(tasks[a])
            brief = rng.choice(_BRIEFS[split]).format(task=task, tool=tools[b], setting=settings[c])
            rows = []
            for pos, kind in enumerate(_pool(rng)):
                for _ in range(100):
                    goal = (rng.choice(tasks[a]), tools[b], settings[c])
                    alternatives = (rng.choice(rng.choice(tasks[:a] + tasks[a+1:])),
                                    rng.choice(tools[:b] + tools[b+1:]),
                                    rng.choice(settings[:c] + settings[c+1:]))
                    text = _render(rng, split, kind, goal, alternatives)
                    if text not in used:
                        break
                else:
                    raise RuntimeError("Could not construct distinct passages.")
                used.add(text)
                rows.append({"id": f"{key}-{pos:02}", "text": text, "grade": _GRADES[kind]})
            yield {"id": key, "family": family, "brief": brief, "rows": rows}
