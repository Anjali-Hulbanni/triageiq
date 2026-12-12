"""Generate the synthetic, labelled TriageIQ sample inbox.

Run:  python data/generate_dataset.py
Writes data/sample_inbox.json and data/sample_inbox.csv.

Every email carries ground-truth labels so we can measure accuracy:
  label_category  : bug | refund | inquiry | spam
  label_urgency   : critical | high | medium | low
  thread_group    : emails with the same value belong to ONE ticket
  duplicate_of    : id of the email this one duplicates (or "")
"""
import csv
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

rng = random.Random(42)
BASE = datetime(2026, 12, 12, 0, 0, tzinfo=timezone.utc)
OUT = Path(__file__).parent

CUSTOMERS = [
    ("Priya Sharma", "priya.sharma@gmail.com"), ("Rahul Verma", "rahul.verma@yahoo.in"),
    ("Ananya Iyer", "ananya.iyer@outlook.com"), ("Vikram Patil", "vikram.patil@gmail.com"),
    ("Sneha Kulkarni", "sneha.k@rediffmail.com"), ("Arjun Nair", "arjun.nair@gmail.com"),
    ("Meera Joshi", "meera.joshi@hotmail.com"), ("Karthik Reddy", "karthik.r@gmail.com"),
    ("Fatima Shaikh", "fatima.shaikh@gmail.com"), ("Rohan Desai", "rohan.desai@icloud.com"),
    ("Divya Hegde", "divya.hegde@gmail.com"), ("Aditya Rao", "aditya.rao@zoho.com"),
    ("Pooja Menon", "pooja.menon@gmail.com"), ("Sameer Khan", "sameer.khan@outlook.com"),
    ("Neha Gupta", "neha.gupta@gmail.com"), ("Manoj Kumar", "manoj.kumar@yahoo.com"),
    ("Lakshmi Pillai", "lakshmi.p@gmail.com"), ("Siddharth Jain", "sid.jain@gmail.com"),
    ("Kavya Bhat", "kavya.bhat@gmail.com"), ("Imran Qureshi", "imran.q@gmail.com"),
    ("Tanvi Mehta", "tanvi.mehta@gmail.com"), ("Nikhil Angadi", "nikhil.angadi@gmail.com"),
    ("Swati Hiremath", "swati.hiremath@gmail.com"), ("Harish Gowda", "harish.gowda@gmail.com"),
]

def order_ref():
    n = rng.randint(10000, 99999)
    fmt = rng.choice(["ORD-{n}", "#{n}", "order no. {n}", "Order ID {n}", "ORD{n}"])
    return fmt.format(n=n)

# ---------------------------------------------------------------- templates
BUG_CRITICAL = [
    ("Website is DOWN - cannot place any orders", "Your website has been down for the last 30 minutes. None of our customers can place orders, the checkout page just shows a 500 error. This is affecting all users. Please fix immediately!"),
    ("Payment failing for everyone", "Payments are failing for every customer at checkout. UPI and cards both give 'transaction declined'. We are losing sales right now, this is urgent."),
    ("Cannot login - entire team locked out", "Since this morning nobody on our team can log in. The login page keeps saying 'invalid session' even after password reset. Production is blocked, please treat as critical."),
    ("App crashes on launch after update", "After the latest update the Android app crashes immediately on launch for all of our users. We have hundreds of complaints. Please roll back or fix ASAP."),
    ("Data loss - all my saved invoices disappeared", "All my saved invoices from the last 3 months have disappeared from the dashboard. This is a serious data loss issue and I have a GST filing tomorrow. Urgent help needed."),
    ("Security issue: other users' data visible", "I can see another customer's name, address and phone number on my account page. This looks like a serious security breach. Please fix this immediately."),
]
BUG_MINOR = [
    ("Typo on the pricing page", "Small thing - the pricing page says 'monthy' instead of 'monthly'. Thought you should know."),
    ("Dark mode text hard to read", "In dark mode the grey text on the settings page is very hard to read. Could you look into it when you get a chance?"),
    ("Export to PDF cuts off last column", "When I export my report to PDF the last column gets cut off. Not urgent but a bit annoying. Using Chrome on Windows."),
    ("Search results not sorted correctly", "The search results are not sorted by date even when I choose 'newest first'. Minor bug but wanted to report it."),
    ("Profile photo upload error", "I get an error 'file too large' when uploading a 300 KB profile photo. Is there a bug with the upload limit?"),
    ("Notification badge does not clear", "The notification badge on the app still shows 3 even after I read all notifications. Small glitch."),
    ("Filter button not working on mobile", "On my phone the filter button on the product list does nothing when tapped. Works fine on desktop."),
]
REFUND_HIGH = [
    ("Charged twice for my order", "I was charged twice for {o}. Rs 2,499 has been debited two times from my account. Please refund the duplicate payment immediately."),
    ("Refund not received after 10 days", "I returned {o} 10 days ago and still have not received my refund. This is unacceptable, I want my money back now."),
    ("Wrong amount charged", "You charged me Rs 1,999 instead of Rs 999 for {o}. Please refund the extra amount urgently."),
]
REFUND_MEDIUM = [
    ("Refund request for damaged product", "The product in {o} arrived damaged - the screen is cracked. I would like a refund please. Photos attached."),
    ("Cancel and refund my order", "I would like to cancel {o} and get a refund. I ordered the wrong size by mistake."),
    ("Return and refund", "Hi, I want to return the shoes from {o} as they do not fit. Please process my refund."),
    ("Refund for cancelled subscription", "I cancelled my annual subscription but was still charged for renewal ({o}). Please refund this."),
    ("Item missing from package - refund please", "My package for {o} was missing one item (the charger). Please refund that item."),
]
INQUIRY = [
    ("Delivery time to Hubballi?", "Hi, how many days does delivery usually take to Hubballi, Karnataka? Do you offer express shipping?"),
    ("Do you have a student discount?", "Hello, I am a college student. Do you offer any student discount on the annual plan?"),
    ("How to change my registered email", "How can I change the email address linked to my account? I could not find the option in settings."),
    ("Bulk order pricing", "We are a small business in Belagavi looking to order 200 units. Do you offer bulk pricing?"),
    ("Is COD available?", "Is cash on delivery available for my pincode 580031?"),
    ("Question about warranty", "What is the warranty period for the wireless earbuds? Does it cover water damage?"),
    ("How to download invoice", "Where can I download the GST invoice for my purchase?"),
    ("Integration with Tally", "Does your software integrate with Tally ERP? We need it for accounting."),
    ("Business hours", "What are your customer support working hours? Are you available on Sundays?"),
    ("Upgrade plan question", "If I upgrade from Basic to Pro mid-month, will I be charged the full amount?"),
]
SPAM = [
    ("Congratulations! You WON an iPhone 16", "Dear winner, you have been selected to receive a FREE iPhone 16. Click the link to claim your prize now. Offer valid 24 hours only!!!"),
    ("Boost your website SEO ranking", "Hi, we can get your website to the first page of Google in 7 days. Guaranteed results. Reply for a free audit."),
    ("Urgent: verify your bank account", "Your bank account will be suspended. Click here to verify your KYC details and enter your OTP immediately."),
    ("Earn Rs 50,000 per week from home", "Work from home opportunity! Earn Rs 50,000 weekly with just 2 hours a day. No experience needed. Register now."),
    ("Exclusive crypto investment opportunity", "Invest in our new crypto token and get 300% returns in one month. Limited slots available. Act now!"),
    ("Cheap followers and likes", "Buy 10,000 Instagram followers for just Rs 499. Instant delivery, 100% safe."),
    ("Your parcel is on hold - pay customs fee", "Your parcel is held at customs. Pay a small fee of Rs 99 via this link to release it today."),
    ("Partnership proposal - guest posts", "We offer high DA guest posting on 500+ sites. Unsubscribe if not interested. Best rates guaranteed."),
]
EDGE = [  # tricky / Hinglish / mixed — hand-labelled
    ("refund kab milega??", "Bhai mera refund kab milega? {o} return kiya tha 2 hafte pehle, abhi tak paisa nahi aaya. Please jaldi karo.", "refund", "high"),
    ("app nahi chal raha", "Aapka app open hi nahi ho raha hai, login karte hi crash ho jata hai. Kal se try kar raha hoon.", "bug", "high"),
    ("", "Hi, what are the shipping charges for orders below Rs 500?", "inquiry", "low"),
    ("Great service... NOT", "Oh great, another week and still no update on my refund for {o}. Really loving the 'fast' service.", "refund", "high"),
    ("Bug in checkout and I want my money back", "Your checkout applied the coupon twice and then failed, but I was still charged for {o}. Fix your bug and refund me.", "refund", "high"),
    ("Fwd: order issue", "---------- Forwarded message ---------\nFrom: my wife\nPlease forward this. Order {o} shows delivered but we never received it. We want a refund.", "refund", "medium"),
    ("Legal notice regarding refund", "If my refund for {o} is not processed within 48 hours I will file a complaint in consumer court and initiate a chargeback with my bank.", "refund", "critical"),
    ("quick question", "hey is there an api for your product? need it for a college project", "inquiry", "low"),
    ("Thank you!", "Just wanted to say thanks for the quick help yesterday. Everything works now!", "inquiry", "low"),
    ("Re: Congratulations you won", "Is this real? How do I claim the prize you mentioned?", "spam", "low"),
]

# hand-written follow-up threads: (customer index, category, [ (subject, body, urgency, hours_after_first) ... ])
THREADS = [
    (0, "refund", [
        ("Charged twice for ORD-45821", "Hi, I was charged twice for ORD-45821 (Rs 2,499 x 2). Please refund the duplicate payment.", "high", 0),
        ("Still no refund", "It has been a day and no response about my double charge on order 45821. Please update.", "high", 20),
        ("URGENT - 3rd email about ORD-45821", "This is my THIRD email. Still no refund for ORD-45821. I will raise a chargeback with my bank if this is not fixed today!!!", "critical", 30),
    ]),
    (3, "bug", [
        ("Dashboard not loading", "The analytics dashboard has been stuck on the loading spinner since morning. Account ACC-7781.", "medium", 0),
        ("Re: Dashboard not loading", "Following up - dashboard is still not loading for ACC-7781. Our weekly review meeting is in 2 hours.", "high", 6),
    ]),
    (6, "refund", [
        ("Return request #77213", "I want to return the kurta from order #77213, the colour is different from the photo. Please refund.", "medium", 0),
        ("Any update on return 77213?", "Hello, any update on my return and refund for order 77213? The pickup has been done.", "medium", 26),
    ]),
    (9, "bug", [
        ("OTP not received", "I am not receiving the OTP on my mobile number while logging in. Tried 5 times.", "high", 0),
        ("Still can't log in - OTP issue", "Still no OTP. I cannot access my account at all. Please help urgently.", "high", 3),
        ("Account locked now!", "Now my account is locked because of too many attempts. This is very frustrating, I need access today.", "critical", 8),
    ]),
    (12, "inquiry", [
        ("Bulk discount for school", "We are a school in Dharwad and want 50 tablets. Is there an education discount?", "low", 0),
        ("Re: Bulk discount for school", "Just checking if you saw my earlier email about the 50-tablet order for our school.", "medium", 30),
    ]),
    (15, "refund", [
        ("Order ORD-55102 cancelled but money deducted", "My order ORD-55102 was cancelled by you but Rs 3,200 was deducted. Please refund.", "high", 0),
        ("Where is my money ORD-55102", "4 days and still no refund for cancelled ORD-55102. Very disappointed.", "high", 22),
    ]),
    (18, "bug", [
        ("Invoice PDF shows wrong GST", "The invoice PDF for ORD-61234 shows 28% GST instead of 18%.", "medium", 0),
        ("Re: Invoice PDF shows wrong GST", "Any update? I need the corrected invoice for ORD-61234 for my company reimbursement.", "medium", 18),
    ]),
    (21, "refund", [
        ("Refund for late delivery", "My order #90011 arrived 10 days late and the gift was useless. I want a refund.", "medium", 0),
        ("Second request: refund #90011", "Second request for refund on #90011. Please respond.", "high", 24),
        ("Final reminder before complaint", "Final reminder. Refund for #90011 or I will post a review and complain on consumer forum.", "critical", 34),
    ]),
]

def build():
    emails = []
    counter = [0]

    def add(cust, subject, body, cat, urg, t, thread=None, dup_of=""):
        counter[0] += 1
        eid = f"E{counter[0]:03d}"
        name, addr = cust
        emails.append({
            "id": eid, "from_name": name, "from_email": addr, "subject": subject, "body": body,
            "received_at": (BASE + timedelta(minutes=t)).isoformat(),
            "label_category": cat, "label_urgency": urg,
            "thread_group": thread or eid, "duplicate_of": dup_of,
        })
        return eid

    def t_rand():
        return rng.randint(0, 36 * 60)

    def cust_rand():
        return rng.choice(CUSTOMERS)

    for s, b in BUG_CRITICAL:
        add(cust_rand(), s, b, "bug", "critical", t_rand())
    for s, b in BUG_MINOR * 2:
        add(cust_rand(), s, b, "bug", "low", t_rand())
    for s, b in REFUND_HIGH * 2:
        add(cust_rand(), s, b.format(o=order_ref()), "refund", "high", t_rand())
    for s, b in REFUND_MEDIUM * 2:
        add(cust_rand(), s, b.format(o=order_ref()), "refund", "medium", t_rand())
    for s, b in INQUIRY * 2:
        add(cust_rand(), s, b, "inquiry", "low", t_rand())
    for s, b in SPAM:
        add(("Promo Team", f"offers{rng.randint(10,99)}@{rng.choice(['bestdeals.xyz','win-now.top','seo-pro.biz'])}"), s, b, "spam", "low", t_rand())
    for s, b, cat, urg in EDGE:
        add(cust_rand(), s, b.format(o=order_ref()), cat, urg, t_rand())

    # threads
    for ti, (ci, cat, msgs) in enumerate(THREADS):
        start = rng.randint(0, 6 * 60)
        group = f"T{ti + 1:02d}"
        for s, b, urg, h in msgs:
            add(CUSTOMERS[ci], s, b, cat, urg, start + h * 60, thread=group)

    # duplicates: same complaint resent, sometimes from a second address with the same order id
    dup_sources = [e for e in emails if e["label_category"] in ("refund", "bug") and e["thread_group"] == e["id"]]
    for src in rng.sample(dup_sources, 6):
        t = datetime.fromisoformat(src["received_at"]) + timedelta(minutes=rng.randint(5, 90))
        name, addr = src["from_name"], src["from_email"]
        if rng.random() < 0.4:  # second address, same person
            addr = addr.split("@")[0] + ".work@gmail.com"
        counter[0] += 1
        eid = f"E{counter[0]:03d}"
        emails.append({**src, "id": eid, "from_email": addr, "subject": "Fwd: " + src["subject"] if rng.random() < 0.5 else src["subject"],
                       "received_at": t.isoformat(), "thread_group": src["thread_group"], "duplicate_of": src["id"]})

    emails.sort(key=lambda e: e["received_at"])
    return emails

if __name__ == "__main__":
    data = build()
    (OUT / "sample_inbox.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    with open(OUT / "sample_inbox.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0].keys()))
        w.writeheader()
        w.writerows(data)
    from collections import Counter
    print(len(data), "emails", Counter(e["label_category"] for e in data), "threads:", sum(1 for g, c in Counter(e["thread_group"] for e in data).items() if c > 1))
