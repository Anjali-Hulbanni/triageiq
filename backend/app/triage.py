"""TriageIQ engine: pure functions, no web or database code.

classify()       -> category + confidence + reason tags (rules + TF-IDF/LogReg hybrid)
score_urgency()  -> critical/high/medium/low + sentiment + reasons
extract()        -> order/account id, summary, requested action
thread_score()   -> how strongly a new email belongs to an existing ticket
sla_status()     -> on_track / at_risk / breached
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from functools import lru_cache

from sklearn.feature_extraction.text import HashingVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

CATEGORIES = ["bug", "refund", "inquiry", "spam"]
URGENCIES = ["low", "medium", "high", "critical"]  # index = severity
DATA_DIR = Path(__file__).resolve().parent.parent / "data"

# ------------------------------------------------------------------ cleaning
_QUOTE_RE = re.compile(r"^(>|On .+wrote:|-{5,}\s*Original Message|Sent from my)", re.I)


def clean_body(body: str) -> str:
    """Drop quoted replies and phone signatures; keep forwarded content."""
    lines = []
    for line in (body or "").splitlines():
        if _QUOTE_RE.match(line.strip()):
            if line.strip().startswith(">"):
                continue
            break
        lines.append(line)
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def normalize_subject(subject: str) -> str:
    s = (subject or "").lower()
    s = re.sub(r"^((re|fwd?|fw)\s*:\s*)+", "", s.strip())
    return re.sub(r"[^a-z0-9 ]", "", s).strip()


# ------------------------------------------------------------- rule lexicon
KEYWORDS = {
    "bug": ["error", "bug", "crash", "crashes", "not working", "doesn't work", "does nothing", "broken", "down", "500",
            "503", "cannot login", "can't log in", "cannot log in", "can't login", "login", "otp", "not loading", "loading",
            "glitch", "freezes", "fails", "failing", "stuck", "issue", "data loss", "disappeared", "security", "upload",
            "nahi ho raha", "nahi chal raha", "crash ho", "locked", "expired", "misaligned", "typo", "wrong gst"],
    "refund": ["refund", "money back", "charged twice", "double charge", "debited", "deducted", "return", "chargeback",
               "reverse the charge", "paisa", "paise", "refund chahiye", "wapas", "charged", "cancel", "reimburse",
               "wrong amount", "damaged", "missing"],
    "inquiry": ["how", "do you", "is there", "can you", "what is", "what are", "where", "when", "question", "discount",
                "delivery", "shipping", "available", "warranty", "pricing", "price", "hours", "contact", "thanks", "thank you"],
    "spam": ["won", "winner", "prize", "click here", "click the link", "claim", "lottery", "guaranteed", "seo",
             "followers", "crypto", "investment", "returns", "earn", "work from home", "limited slots", "act now",
             "act fast", "unsubscribe", "otp immediately", "verify your", "kyc details", "customs fee", "leads", "lakh",
             "bank details", "double your money", "guest post"],
}
SPAM_DOMAINS = (".xyz", ".top", ".biz", ".click", ".loan")


def _rule_scores(text: str, sender: str) -> tuple[dict[str, float], dict[str, list[str]]]:
    t = text.lower()
    scores, hits = {}, {}
    for cat, words in KEYWORDS.items():
        found = [w for w in words if re.search(r"(?<![a-z])" + re.escape(w) + r"(?![a-z])", t)]
        hits[cat] = found
        scores[cat] = float(len(found))
    if sender.lower().endswith(SPAM_DOMAINS):
        scores["spam"] += 3
        hits["spam"].append("suspicious sender domain")
    if "?" in text and not scores["refund"] and not scores["bug"]:
        scores["inquiry"] += 1
        hits["inquiry"].append("asks a question")
    if scores["refund"] and scores["bug"]:
        # "fix your bug and refund me" -> the money ask is what the customer wants
        scores["refund"] += 0.5
    return scores, hits


# -------------------------------------------------------------- classifier
@dataclass
class Classification:
    category: str
    confidence: float
    reasons: list[str] = field(default_factory=list)


class TriageModel:
    """Hybrid classifier: keyword rules + TF-IDF logistic regression."""

    def __init__(self):
        self.pipe = None
        self.accuracy: dict = {}

    def fit(self, emails: list[dict]):
        texts = [f"{e.get('subject','')} {clean_body(e.get('body',''))}" for e in emails]
        labels = [e["label_category"] for e in emails]
        self.pipe = make_pipeline(
            TfidfVectorizer(ngram_range=(1, 2), sublinear_tf=True, min_df=1),
            LogisticRegression(max_iter=2000, C=4.0, class_weight="balanced"),
        )
        self.pipe.fit(texts, labels)
        return self

    def classify(self, subject: str, body: str, sender: str = "") -> Classification:
        text = f"{subject} {clean_body(body)}"
        rule, hits = _rule_scores(text, sender)
        total = sum(rule.values())
        rule_p = {c: (rule[c] / total if total else 0.25) for c in CATEGORIES}
        if self.pipe is not None:
            probs = dict(zip(self.pipe.classes_, self.pipe.predict_proba([text])[0]))
            ml_p = {c: float(probs.get(c, 0)) for c in CATEGORIES}
            weight_rule = 0.5 if total else 0.0
        else:
            ml_p, weight_rule = rule_p, 1.0
        final = {c: weight_rule * rule_p[c] + (1 - weight_rule) * ml_p[c] for c in CATEGORIES}
        cat = max(final, key=final.get)
        reasons = [f'matched "{w}"' for w in hits[cat][:3]]
        if self.pipe is not None:
            reasons.append(f"model {round(ml_p[cat] * 100)}% {cat}")
        if not reasons:
            reasons.append("no strong keywords; best guess")
        return Classification(cat, round(final[cat], 2), reasons)


# ----------------------------------------------------------------- urgency
_vader = SentimentIntensityAnalyzer()
CRITICAL_PATTERNS = [
    r"\bdown\b", r"all (of our |our )?(users|customers)", r"every(one| customer)", r"nobody (on our team )?can",
    r"none of (our|my) customers", r"cannot place any", r"data loss", r"security (issue|breach)", r"another customer's",
    r"(error|status|code)\s*50[0-9]\b", r"\b50[0-9]\s*(error|service unavailable|internal)", r"consumer (court|forum)", r"chargeback", r"legal (notice|action)", r"production (is )?blocked",
    r"whole office", r"entire team", r"account (is )?locked",
]
HIGH_PATTERNS = [
    r"urgent", r"asap", r"immediately", r"right now", r"today", r"charged twice", r"double charge", r"debited",
    r"deducted", r"\bstill\b", r"again", r"cannot (log ?in|access)", r"can't (log ?in|access)", r"jaldi", r"abhi tak",
    r"(second|third|3rd|final) (request|email|reminder)", r"unacceptable", r"frustrat", r"disappointed", r"locked",
    r"not (receiving|received)", r"crash", r"(cannot|can't) get into", r"tried \w+ times", r"without consent", r"wrong amount", r"charged [^.]*instead of",
]
LOW_PATTERNS = [r"minor", r"small (thing|glitch)", r"not urgent", r"when you get a chance", r"typo", r"thanks", r"thank you"]


@dataclass
class Urgency:
    level: str
    sentiment: str
    sentiment_score: float
    reasons: list[str] = field(default_factory=list)


def score_urgency(subject: str, body: str, category: str) -> Urgency:
    text = f"{subject} {clean_body(body)}"
    low = text.lower()
    compound = _vader.polarity_scores(text)["compound"]
    sentiment = "negative" if compound <= -0.25 else "positive" if compound >= 0.4 else "neutral"
    reasons = []
    if category == "spam":
        return Urgency("low", sentiment, compound, ["spam is never urgent"])

    base = {"bug": 1, "refund": 1, "inquiry": 0}[category]
    points = 0
    crit = [p for p in CRITICAL_PATTERNS if re.search(p, low)]
    high = [p for p in HIGH_PATTERNS if re.search(p, low)]
    lows = [p for p in LOW_PATTERNS if re.search(p, low)]
    if crit:
        reasons.append("critical signal: " + _clean_pat(crit[0]))
    if high:
        points += min(len(high), 2)
        reasons.append("urgency words: " + ", ".join(_clean_pat(p) for p in high[:2]))
    if text.count("!") >= 2:
        points += 1
        reasons.append("multiple exclamation marks")
    caps = re.findall(r"\b[A-Z]{4,}\b", text)
    if len(caps) >= 2:
        points += 1
        reasons.append("shouting (ALL CAPS)")
    if compound <= -0.5:
        points += 1
        reasons.append("strongly negative tone")
    if lows and not crit:
        points -= 2
        reasons.append("customer says it's minor")
    if crit:
        level_idx = 3
    else:
        # points -> steps above the category's base level: <=-1 -> -1, 0 -> 0, 1+ -> +1
        # Without a critical signal (outage, legal, data loss, security) a ticket tops out at "high";
        # only critical signals, follow-ups and SLA escalation can make it critical.
        step = -1 if points < 0 else 0 if points == 0 else 1
        level_idx = max(0, min(2, base + step))
    if not reasons:
        reasons.append(f"default for {category}")
    return Urgency(URGENCIES[level_idx], sentiment, round(compound, 2), reasons)


def _clean_pat(p: str) -> str:
    """Turn a regex into a readable phrase for the 'why' panel, e.g. r"tried \\w+ times" -> "tried … times"."""
    p = re.sub(r"\\w\+|\[\^\.\]\*|\.\*", " … ", p).replace("[0-9]", "x")
    p = re.sub(r"\\s\*|\\s\+|\s\?", " ", p)
    p = re.sub(r"\(([^|()]*)\|[^()]*\)\??", r"\1", p)  # (a|b) -> a
    p = re.sub(r"\\b|\\|[()?^$]", "", p)
    return re.sub(r"\s+", " ", p).strip()


def bump(level: str, steps: int = 1) -> str:
    return URGENCIES[min(3, URGENCIES.index(level) + steps)]


# -------------------------------------------------------------- extraction
ORDER_PATTERNS = [
    r"\bORD[-\s#:]?(\d{4,})", r"\border\s*(?:no\.?|number|id|#)?\s*[:#]?\s*#?(\d{5,})", r"#(\d{5,})",
]
ACCOUNT_RE = re.compile(r"\bACC[-\s#:]?(\w{3,})", re.I)
ACTIONS = [
    ("Refund duplicate charge", r"charged twice|double charge|duplicate payment|two times"),
    ("Refund", r"refund|money back|return (my|the) money|paisa|paise|wapas|reverse the charge|reimburse"),
    ("Return / replacement", r"return|replace|pick it up"),
    ("Cancel order", r"\bcancel"),
    ("Restore account access", r"log ?in|otp|password|locked|access"),
    ("Fix bug", r"fix|not working|crash|error|down|broken|not loading|fails|freezes|glitch"),
    ("Provide information", r"\?|how|what|where|do you|is there"),
]


@dataclass
class Extraction:
    order_id: str | None
    account_id: str | None
    summary: str
    requested_action: str


def extract(subject: str, body: str, category: str) -> Extraction:
    text = f"{subject} {clean_body(body)}"
    order_id = None
    for p in ORDER_PATTERNS:
        m = re.search(p, text, re.I)
        if m:
            order_id = f"ORD-{m.group(1)}"
            break
    acc = ACCOUNT_RE.search(text)
    account_id = f"ACC-{acc.group(1)}" if acc else None
    cleaned = clean_body(body)
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    summary = next((s for s in sentences if len(s.split()) >= 4 and not re.match(r"^(hi|hello|dear|hey)\b", s, re.I)), cleaned)
    summary = summary if len(summary) <= 140 else summary[:137].rsplit(" ", 1)[0] + "…"
    action = "Mark as spam" if category == "spam" else "Review"
    if category != "spam":
        low = text.lower()
        for name, pat in ACTIONS:
            if re.search(pat, low):
                action = name
                break
    return Extraction(order_id, account_id, summary or subject, action)


# --------------------------------------------------------------- threading
# Hashing vectorizer: no fitting needed, so each text is vectorised once and cached.
_sim_vec = HashingVectorizer(ngram_range=(1, 2), stop_words="english", alternate_sign=False, norm="l2",
                             n_features=2 ** 18)


@lru_cache(maxsize=20000)
def _vec(text: str) -> dict[int, float]:
    row = _sim_vec.transform([text.lower()])
    return dict(zip(row.indices.tolist(), row.data.tolist()))


def text_similarity(a: str, b: str) -> float:
    """Cosine similarity of two texts (vectors are L2-normalised, so cosine = dot product)."""
    va, vb = _vec(a), _vec(b)
    if len(va) > len(vb):
        va, vb = vb, va
    return float(sum(w * vb.get(i, 0.0) for i, w in va.items()))


def _person(email_addr: str) -> str:
    local = (email_addr or "").lower().split("@")[0]
    return re.sub(r"[._\-]?(work|office|official|\d+)$", "", local)


def thread_score(new: dict, ticket: dict) -> tuple[float, float, list[str]]:
    """Return (score, max body similarity, reasons). score >= 0.6 -> same issue.

    new    : {from_email, subject, body, order_id, category}
    ticket : {sender_emails[], subjects[], bodies[], order_id, category}
    """
    score, reasons = 0.0, []
    sender = (new["from_email"] or "").lower()
    if sender in [s.lower() for s in ticket["sender_emails"]]:
        score += 0.4
        reasons.append("same sender")
    elif _person(sender) in {_person(s) for s in ticket["sender_emails"]}:
        score += 0.3
        reasons.append("same person, different address")
    if new.get("order_id") and ticket.get("order_id"):
        if new["order_id"] == ticket["order_id"]:
            score += 0.4
            reasons.append(f"same order {new['order_id']}")
        else:
            score -= 0.6
            reasons.append("different order IDs")
    ns = normalize_subject(new["subject"])
    if ns and len(ns) > 6 and ns in {normalize_subject(s) for s in ticket["subjects"]}:
        score += 0.2
        reasons.append("same subject")
    body = clean_body(new["body"])
    sim = max((text_similarity(body, clean_body(b)) for b in ticket["bodies"]), default=0.0)
    if sim >= 0.5:
        score += 0.3
        reasons.append(f"similar text ({sim:.2f})")
    elif sim >= 0.2:
        score += 0.15
        reasons.append(f"related text ({sim:.2f})")
    if new.get("category") != ticket.get("category") and not new.get("order_id"):
        score -= 0.15
    elif (reasons and reasons[0].startswith("same sender") and ticket.get("open", True)
          and (sim >= 0.1 or (new.get("action") and new.get("action") == ticket.get("action")
                              and new["action"] not in GENERIC_ACTIONS))
          and re.search(FOLLOW_UP_CUES, f"{new['subject']} {body}", re.I)
          and abs(new.get("ts", 0) - ticket.get("last_ts", 0)) <= RECENT_WINDOW_H * 3600):
        score += 0.2
        reasons.append("follow-up wording on a recent open issue")
    return round(score, 2), sim, reasons


THREAD_THRESHOLD = 0.6
RECENT_WINDOW_H = 72
GENERIC_ACTIONS = {"Review", "Provide information", "Mark as spam"}
FOLLOW_UP_CUES = r"\b(still|again|any update|following up|follow up|earlier (mail|email)|now my|reminder|abhi tak)\b|^re:"
DUPLICATE_SIMILARITY = 0.9


# --------------------------------------------------------------------- SLA
DEFAULT_SLA_HOURS = {
    "bug": {"critical": 4, "high": 8, "medium": 24, "low": 48},
    "refund": {"critical": 12, "high": 24, "medium": 24, "low": 48},
    "inquiry": {"critical": 12, "high": 24, "medium": 48, "low": 48},
    "spam": {"critical": None, "high": None, "medium": None, "low": None},
}
AT_RISK_FRACTION = 0.75


def sla_status(start_ts: float, due_ts: float | None, now_ts: float) -> tuple[str, float]:
    """Return (status, fraction of SLA time used)."""
    if due_ts is None:
        return "none", 0.0
    total = max(due_ts - start_ts, 1)
    used = (now_ts - start_ts) / total
    if used >= 1:
        return "breached", used
    if used >= AT_RISK_FRACTION:
        return "at_risk", used
    return "on_track", used


# ------------------------------------------------------------------ drafts
FORBIDDEN_PROMISES = [
    r"refund (has been|was) (processed|issued|credited)", r"we (will|shall) refund", r"(has|have) (been )?shipped",
    r"will be delivered (by|on)", r"guarantee", r"compensat",
]


def draft_reply(ticket: dict, sla_hours: float | None) -> tuple[str, list[str]]:
    """Template reply grounded only in extracted facts. Returns (draft, guardrail flags)."""
    name = (ticket.get("customer_name") or "there").split(" ")[0]
    ref = ticket.get("order_id") or ticket.get("account_id")
    ref_txt = f" regarding {ref}" if ref else ""
    window = f"within {int(sla_hours)} hours" if sla_hours else "as soon as possible"
    follow = ticket.get("email_count", 1) > 1
    sorry = "We're sorry you've had to follow up. " if follow else ""
    cat = ticket["category"]
    if cat == "refund":
        body = (f"{sorry}Thank you for contacting us{ref_txt}. We have received your request ({ticket['summary']}) and "
                f"our billing team is reviewing it now. We will update you on the status {window}.")
    elif cat == "bug":
        body = (f"{sorry}Thank you for reporting this{ref_txt}. Our technical team is investigating the issue: "
                f"\"{ticket['summary']}\". We will share an update {window}. If you can, please reply with screenshots "
                f"and the device/browser you are using.")
    elif cat == "inquiry":
        body = (f"Thanks for reaching out! Regarding your question (\"{ticket['summary']}\"), a member of our team "
                f"will get back to you with the details {window}.")
    else:
        return "No reply - marked as spam.", []
    draft = f"Hi {name},\n\n{body}\n\nBest regards,\nSupport Team"
    flags = [p for p in FORBIDDEN_PROMISES if re.search(p, draft, re.I)]
    return draft, flags


def check_guardrails(text: str) -> list[str]:
    return [_clean_pat(p) for p in FORBIDDEN_PROMISES if re.search(p, text or "", re.I)]


# --------------------------------------------------------------- training
def load_training_data() -> list[dict]:
    return json.loads((DATA_DIR / "sample_inbox.json").read_text(encoding="utf-8"))


def evaluate(model: TriageModel, emails: list[dict]) -> dict:
    correct_c = correct_u = near_u = 0
    for e in emails:
        c = model.classify(e["subject"], e["body"], e.get("from_email", ""))
        u = score_urgency(e["subject"], e["body"], c.category)
        correct_c += c.category == e["label_category"]
        correct_u += u.level == e["label_urgency"]
        near_u += abs(URGENCIES.index(u.level) - URGENCIES.index(e["label_urgency"])) <= 1
    n = len(emails) or 1
    return {"n": len(emails), "category_accuracy": round(correct_c / n, 3),
            "urgency_exact": round(correct_u / n, 3), "urgency_within_one": round(near_u / n, 3)}


def build_model() -> TriageModel:
    """Train on the sample inbox; report accuracy on the unseen hand-written holdout set."""
    train = load_training_data()
    model = TriageModel().fit(train)
    holdout = json.loads((DATA_DIR / "holdout_judge.json").read_text(encoding="utf-8"))
    rules_only = TriageModel()
    model.accuracy = {"holdout": evaluate(model, holdout), "holdout_rules_only": evaluate(rules_only, holdout),
                      "train_size": len(train)}
    return model
