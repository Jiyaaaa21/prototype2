"""
Plain-language wording for the Overview, Business Performance and Business Components pages.

Nothing here calculates or changes a number. It adds, next to every technical item, a sentence a business owner
can read without statistics: what each KPI tells you, what each label means, and how to read the evidence
strength. Sentences that quote a number are built from the figures the engines already produced.
"""
from __future__ import annotations

# Part of the cache fingerprint: change it whenever the wording tables or their fields change, so a cached page from
# before the change is rebuilt instead of being served without the new fields.
PLAIN_VERSION = "plain-1.2"

# What each KPI tells you. One entry per KPI key shown on any of the three pages (a test checks none is missing).
KPI_PLAIN: dict[str, str] = {
    "gmv": "The total value of everything customers ordered, before cancellations. It is a measure of how much business came in, not money earned.",
    "orders": "How many orders customers placed. It is the main thing that moves your sales up or down.",
    "aov": "The typical amount a customer spends in one order, not counting shipping.",
    "cancellation_rate": "Out of every 100 orders placed, how many were canceled. Lower is better.",
    "on_time_rate": "Out of every 100 delivered orders, how many arrived by the date promised to the customer. Higher is better.",
    "satisfaction": "How happy customers say they are, on a scale of 1 (very unhappy) to 5 (very happy). Only customers who left a review are counted.",
    "repeat_180": "Out of customers who bought once, how many came back and bought again within about six months. Higher means more loyal customers.",
    "sales_per_customer": "On average, how much each buying customer spent with you in total.",
    "orders_per_customer": "On average, how many orders each customer placed. A number close to 1 means most customers buy only once.",
    "delivery_mean": "How many days an order typically takes from purchase to the customer's door. A few very slow orders pull this average up.",
    "delivery_median": "The delivery time of the middle order: half arrive faster than this, half slower. Less affected by a few very slow orders.",
    "delivery_p90": "Nine out of ten orders arrive within this many days. It shows how slow your slower orders are.",
    "late_3d": "Out of every 100 delivered orders, how many arrived more than 3 days after the promised date. Lower is better.",
    "freight_ratio": "How much customers pay for shipping compared with what they pay for the items.",
    "top5_category_share": "How much of your sales come from just your five biggest product categories. A high share means you depend on a few product types.",
    "uncategorised_share": "How much of your sales are for products that have no category in the data, so they cannot be grouped.",
    "largest_seller_share": "How much of your sales come from your single biggest seller. A high share means you depend on one seller.",
    "top_seller_group_share": "How much of your sales come from your biggest sellers. A high share means a small group of sellers carries the business.",
    "seller_late_median": "For a typical seller, how many out of every 100 of their orders arrived more than 3 days late.",
    "top_payment_share": "How much of the money paid by customers goes through the most popular payment method.",
}

# What each label on the pages means. Labels are looked up by their exact text.
EXPLAIN: dict[str, str] = {
    # how strong the evidence is
    "Empirically validated": "Counted directly from your real orders, so it is a fact about the past, not an estimate.",
    "Model-based estimate": "Worked out with a statistical method from your real orders. It is a careful estimate, so treat it as a guide rather than an exact fact.",
    "Assumption-based simulation": "Not measured. It depends on a guess about how customers react, so use it to explore, not to predict.",
    "Insufficient evidence": "The data does not hold enough to say. The page tells you so instead of guessing.",
    # how much a factor matters
    "High": "Accounts for a large part of the movement. Worth your attention first.",
    "Medium": "Accounts for a moderate part of the movement.",
    "Low": "Accounts for only a small part of the movement.",
    "No measurable effect": "Your data cannot tell its effect apart from no effect at all, so do not count on it.",
    # what kind of finding it is
    "Deteriorating": "Getting worse than before, by more than normal ups and downs.",
    "Needs attention": "Worth a closer look, but not clearly getting worse.",
    "Improving": "Getting better than before, by more than normal ups and downs.",
    "Structural": "A lasting feature of how the business is built, not a recent change.",
    # how firm a recommendation is
    "Recommended": "The data supports doing this.",
    "Recommended with conditions": "The data supports this only if the stated condition holds. Check it first.",
    "Requires further testing": "Try this on a small scale first. The data cannot say how it would turn out.",
    "Inconclusive due to insufficient evidence": "The data is not enough to recommend for or against.",
    "Not recommended": "The data points against doing this.",
    # how a KPI was obtained
    "Directly measurable": "Taken straight from a field in your data.",
    "Calculated from available fields": "Worked out by combining fields that are in your data.",
    "Proxy-based": "Your data has no exact figure, so a close stand-in is used.",
    "Requires additional assumptions": "Can only be worked out by adding assumptions that the data does not support.",
    "Unavailable": "Your data does not contain what is needed to measure this.",
    # how two parts of the business are linked
    "Identity (true by definition)": "Always true, because one is built from the other (for example sales are orders times order value).",
    "Association in observed history": "The two moved together in the past. That does not prove one causes the other.",
    "Not testable with this data": "A link that makes sense, but your data cannot confirm or deny it.",
    "Assumption": "A link we assume, with no measurement behind it.",
    # health banner
    "Performing Well": "Nothing is falling by more than normal ups and downs.",
    "Needs Attention": "At least one important number has dropped by more than normal ups and downs. See the reasons below.",
    "At Risk": "Sales have fallen sharply. Look at the reasons below first.",
}

OVERVIEW_INTRO = (
    "This page answers three questions: how is the business doing, what moves it, and what should you look at next. "
    "Each number compares the latest months with the months before, so you can see which way things are heading."
)
PERFORMANCE_INTRO = (
    "This page looks at two sides of the business: who buys and what sells (Sales & Customers), and how orders are "
    "handled, delivered and paid for (Orders & Operations). Everything is counted from your real orders."
)
COMPONENTS_INTRO = (
    "A business is more than one number. This page splits it into six parts and shows, for each, what is measured, "
    "what problems were found, and which other parts it affects."
)

PREDICTIVE_INTRO = (
    "This page looks ahead. A prediction is shown only after the method behind it has been tested on past months it had not "
    "seen, and the test results are shown next to the prediction so you can judge how far to trust it."
)

OPTIMIZATION_INTRO = (
    "This page helps you decide where to act. It starts from what actually happened, and any 'what if' on it uses an "
    "assumption that you choose and that is always shown next to the result. It does not make the decision for you."
)

GLOSSARY_COMMON = [
    {"term": "Percentage points (shown as points)", "meaning": "The gap between two percentages. If cancellations go from 2% to 3%, that is 1 point, not 1%."},
    {"term": "Previous months", "meaning": "The months just before the latest ones, used to see whether things are getting better or worse."},
]
GLOSSARY: dict[str, list[dict]] = {
    "overview": [
        {"term": "Total sales (GMV)", "meaning": "The value of all items ordered, before cancellations and without shipping. It is not profit."},
        {"term": "Net sales", "meaning": "Total sales after removing canceled and unavailable orders."},
        *GLOSSARY_COMMON,
        {"term": "Moves together, not proven cause", "meaning": "When two things rose and fell together in the past. It suggests a link, but it does not prove that one caused the other."},
        {"term": "Likely range (95% interval)", "meaning": "The range that the real figure probably falls in. A wide range means the data is not precise. If the range includes zero, the effect may not exist."},
    ],
    "performance": [
        {"term": "Repeat purchase", "meaning": "A customer who bought once and came back to buy again."},
        {"term": "Median", "meaning": "The middle value: half of orders are below it and half are above it."},
        {"term": "90th percentile", "meaning": "Nine out of ten orders are at or below this value. It shows how bad the slower orders are."},
        {"term": "Freight", "meaning": "The shipping charge paid by the customer."},
        *GLOSSARY_COMMON,
    ],
    "predictive": [
        {"term": "Test on past months (backtest)", "meaning": "To check a method, we pretend to stand at the end of each past month, use only what was known then to guess the next month, and compare with what really happened."},
        {"term": "Average miss", "meaning": "How far off the guesses were in those tests, as a share of the real number, averaged over all tests. Lower is better."},
        {"term": "Likely range", "meaning": "The span the real number fell in during the tests, leaving out the single best and worst miss. It is a guide, not a guarantee."},
        {"term": "Lean", "meaning": "Whether a method tends to guess too high or too low, and by how many orders on average."},
        {"term": "Late delivery", "meaning": "An order that arrived more than 3 days after the date promised to the customer."},
        {"term": "Risk group", "meaning": "Orders are sorted from lowest to highest risk of arriving late and split into four groups. The page shows how many in each group really were late, in months the model had never seen."},
        {"term": "Rated riskier", "meaning": "Take one order that was late and one that was on time at random. This is how often the model gave the late one the higher risk. 50% is no better than guessing; 100% would be perfect."},
        {"term": "Route table", "meaning": "The simple comparison: how often orders from each seller state to each customer state were late in the past."},
        {"term": "Same as last month", "meaning": "The simplest possible guess. A method is only worth using if it does better than this."},
    ],
    "optimization": [
        {"term": "Typical late rate", "meaning": "The share of all delivered orders that arrived late in the latest three months. Each route or seller is compared with it."},
        {"term": "Clearly above typical", "meaning": "A route or seller is listed only if even the low end of its likely range is above the typical late rate, so a few unlucky orders cannot put it on the list."},
        {"term": "Extra late orders", "meaning": "The late orders beyond what the typical late rate would give for the same number of orders. This is the most that fixing a route or seller could remove."},
        {"term": "Effect of a fix", "meaning": "How much of the extra late orders a fix would remove. Nothing in the data tells us this, so you choose it, and the result is a scenario, not a forecast."},
        {"term": "Late delivery", "meaning": "An order that arrived more than 3 days after the date promised to the customer."},
    ],
    "components": [
        {"term": "Component", "meaning": "One part of the business, such as customers, products or delivery."},
        {"term": "Influences / Influenced by", "meaning": "If this part changes, which other parts tend to change with it, and the other way around."},
        {"term": "Not measured", "meaning": "Things the data does not contain, such as costs. The page lists them so nothing looks complete when it is not."},
        *GLOSSARY_COMMON,
    ],
}

_PCT = lambda v: f"{v * 100:+.0f}%"            # noqa: E731 - signed whole percent
_P = lambda v: f"{v * 100:.0f}%"                # noqa: E731


def _spans_zero(ci) -> bool:
    return ci[0] <= 0 <= ci[1]


def measure_plain(name: str, measure: dict) -> str | None:
    """One owner-readable sentence for a ranked factor's measurement, from the numbers the engine produced."""
    q, est, (lo, hi), n = measure["quantity"], measure["estimate"], measure["ci"], measure["n"]
    if q == "share of month-to-month variance in net GMV":
        if _spans_zero(measure["ci"]):
            return (f"Over {n} months, no clear link was found between {name.lower()} and the ups and downs in net sales. "
                    f"The measured figure ({_PCT(est)}) could easily be zero (likely range {_PCT(lo)} to {_PCT(hi)}).")
        if est >= 0.95:
            return (f"Over {n} months, nearly all of the ups and downs in net sales line up with {name.lower()}.")
        return (f"Over {n} months, about {_P(est)} of the ups and downs in net sales line up with {name.lower()}. "
                f"The real figure is probably between {_P(lo)} and {_P(min(hi, 1.0))}.")
    if q == "difference in 180-day repeat rate":
        gap = f"{est * 100:+.2f} percentage points (likely range {lo * 100:+.2f} to {hi * 100:+.2f})"
        if _spans_zero(measure["ci"]):
            return (f"Comparing {n:,} customers by {name.lower()}, the difference in how many came back within 180 days was {gap}. "
                    "That is too small to tell apart from no difference.")
        return f"Comparing {n:,} customers by {name.lower()}, the difference in how many came back within 180 days was {gap}, which is a real difference."
    if q == "standardised effect on review score":
        if _spans_zero(measure["ci"]):
            return (f"Across {n:,} orders, no clear link was found between {name.lower()} and review scores "
                    f"(link strength {est:+.2f}, likely range {lo:+.2f} to {hi:+.2f}).")
        way = "higher" if est > 0 else "lower"
        return (f"Across {n:,} orders, more {name.lower()} goes with {way} review scores. The link strength is {abs(est):.2f}, "
                f"where 0 is no link and 1 is a very strong one (likely range {lo:+.2f} to {hi:+.2f}).")
    return None


def guide(page: str) -> dict:
    """The page-level guide: a short intro, the words used on the page, and what each label means."""
    intro = {"overview": OVERVIEW_INTRO, "performance": PERFORMANCE_INTRO, "components": COMPONENTS_INTRO, "predictive": PREDICTIVE_INTRO, "optimization": OPTIMIZATION_INTRO}[page]
    return {"intro": intro, "glossary": GLOSSARY[page], "explain": EXPLAIN}
