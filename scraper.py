import os, json, hashlib, time, datetime, html, re
import xml.etree.ElementTree as ET
from urllib.parse import urljoin, quote_plus
import requests
from bs4 import BeautifulSoup
import urllib3

urllib3.disable_warnings()


def gnews(query):
    # Google News RSS works from any country (no geo-blocking). Only the last 2 days.
    return ("https://news.google.com/rss/search?q=" + quote_plus(query + " when:2d")
            + "&hl=en-IN&gl=IN&ceid=IN:en")


# ---------- SOURCES: (name, url, group) ----------
SOURCES = [
    # Official sites that work from GitHub's servers
    ("UPSC", "https://upsc.gov.in/whats-new", "Central"),
    ("IBPS", "https://www.ibps.in/", "Central"),
    ("Kerala PSC", "https://www.keralapsc.gov.in/", "Kerala"),
    ("Kerala PSC Notifications", "https://www.keralapsc.gov.in/notifications", "Kerala"),
    # News-feed fallbacks for sites that block foreign servers
    ("SSC News", gnews("SSC recruitment notification exam"), "Central"),
    ("RRB News", gnews("RRB railway recruitment notification"), "Central"),
    ("Employment News", gnews('"Employment News" government jobs vacancy'), "Central"),
    ("Kerala Jobs News", gnews("Kerala government jobs vacancy notification"), "Kerala"),
]

KEYWORDS = [
    "notification", "recruitment", "vacanc", "exam", "result", "admit card",
    "answer key", "notice", "apply", "advt", "advertisement", "interview",
    "shortlist", "syllabus", "cutoff", "cut off", "rank list", "walk-in",
    "hall ticket", "posts", "jobs",
]

TG_TOKEN = os.environ.get("TG_TOKEN", "")
TG_CHAT = os.environ.get("TG_CHAT", "")
ADMIN_CHAT = os.environ.get("ADMIN_CHAT", "")
BLOG_ID = os.environ.get("BLOGGER_BLOG_ID", "")
G_ID = os.environ.get("G_CLIENT_ID", "")
G_SECRET = os.environ.get("G_CLIENT_SECRET", "")
G_REFRESH = os.environ.get("G_REFRESH_TOKEN", "")

STATE_FILE = "state.json"
MAX_POSTS_PER_RUN = 8
NEWS_MAX_PER_SOURCE_PER_RUN = 2   # keeps the channel from being flooded by news items
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}
TIMEOUT = (10, 25)

IST = datetime.timezone(datetime.timedelta(hours=5, minutes=30))


def load_state():
    try:
        with open(STATE_FILE) as f:
            return json.load(f)
    except Exception:
        return {"seen": [], "seeded": [], "last_health": ""}


def save_state(s):
    s["seen"] = s["seen"][-5000:]
    with open(STATE_FILE, "w") as f:
        json.dump(s, f, indent=1)


def fetch(url):
    try:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT)
    except requests.exceptions.SSLError:
        r = requests.get(url, headers=HEADERS, timeout=TIMEOUT, verify=False)
    r.raise_for_status()
    return r.text


def uid(link, title):
    return hashlib.sha1((link + "|" + title).encode()).hexdigest()[:16]


def news_uid(title):
    norm = re.sub(r"[^a-z0-9]", "", title.lower())[:50]
    return hashlib.sha1(("news|" + norm).encode()).hexdigest()[:16]


def extract_html(url):
    soup = BeautifulSoup(fetch(url), "html.parser")
    items, seen_links = [], set()
    for a in soup.find_all("a", href=True):
        title = re.sub(r"\s+", " ", a.get_text(" ", strip=True))
        href = a["href"].strip()
        if len(title) < 15 or href.startswith(("#", "javascript", "mailto")):
            continue
        if not any(k in title.lower() for k in KEYWORDS):
            continue
        link = urljoin(url, href)
        if link in seen_links:
            continue
        seen_links.add(link)
        items.append({"title": title[:200], "link": link, "id": uid(link, title[:200]), "news": False})
    return items


def extract_rss(url):
    root = ET.fromstring(fetch(url))
    items, seen_ids = [], set()
    for item in root.iter("item"):
        raw = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        if not raw or not link:
            continue
        title, outlet = raw, ""
        if " - " in raw:
            title, outlet = raw.rsplit(" - ", 1)
        title = re.sub(r"\s+", " ", title).strip()
        if len(title) < 15 or not any(k in title.lower() for k in KEYWORDS):
            continue
        nid = news_uid(title)
        if nid in seen_ids:
            continue
        seen_ids.add(nid)
        items.append({"title": title[:200], "link": link, "id": nid, "news": True, "outlet": outlet})
        if len(items) >= 15:
            break
    return items


def extract(url):
    return extract_rss(url) if "news.google.com/rss" in url else extract_html(url)


def tg_send(chat, text):
    if not (TG_TOKEN and chat):
        return False
    r = requests.post(
        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
        data={"chat_id": chat, "text": text, "parse_mode": "HTML"},
        timeout=30,
    )
    if r.status_code == 429:
        time.sleep(r.json().get("parameters", {}).get("retry_after", 10) + 1)
        return False
    return r.ok


def blogger_post(title, content_html):
    if not (BLOG_ID and G_ID and G_SECRET and G_REFRESH):
        return False
    t = requests.post(
        "https://oauth2.googleapis.com/token",
        data={"client_id": G_ID, "client_secret": G_SECRET,
              "refresh_token": G_REFRESH, "grant_type": "refresh_token"},
        timeout=30,
    )
    t.raise_for_status()
    token = t.json()["access_token"]
    r = requests.post(
        f"https://www.googleapis.com/blogger/v3/blogs/{BLOG_ID}/posts/",
        headers={"Authorization": f"Bearer {token}"},
        json={"kind": "blogger#post", "title": title, "content": content_html},
        timeout=30,
    )
    r.raise_for_status()
    return True


EXPLAIN = [
    (("admit card", "hall ticket"),
     "Admit card released. Download it from the official website before the exam.",
     "അഡ്മിറ്റ് കാർഡ് പ്രസിദ്ധീകരിച്ചു. പരീക്ഷയ്ക്ക് മുമ്പ് ഔദ്യോഗിക വെബ്സൈറ്റിൽ നിന്ന് ഡൗൺലോഡ് ചെയ്യുക."),
    (("answer key",),
     "Answer key published. Check your answers on the official website.",
     "ഉത്തരസൂചിക (ആൻസർ കീ) പ്രസിദ്ധീകരിച്ചു. ഔദ്യോഗിക വെബ്സൈറ്റിൽ പരിശോധിക്കുക."),
    (("date change", "postpone", "reschedul", "revised", "date extended", "extension"),
     "A change in exam/schedule dates was announced. Check the new date in the official notice.",
     "പരീക്ഷ/തീയതിയിൽ മാറ്റം പ്രഖ്യാപിച്ചു. പുതിയ തീയതി ഔദ്യോഗിക അറിയിപ്പിൽ പരിശോധിക്കുക."),
    (("interview",),
     "Interview schedule announced. Check the date and venue in the official notice.",
     "ഇന്റർവ്യൂ ഷെഡ്യൂൾ പ്രഖ്യാപിച്ചു. തീയതിയും സ്ഥലവും ഔദ്യോഗിക അറിയിപ്പിൽ പരിശോധിക്കുക."),
    (("result", "rank list", "shortlist", "cutoff", "cut off", "merit list"),
     "Result / list published. Check your status on the official website.",
     "ഫലം/ലിസ്റ്റ് പ്രസിദ്ധീകരിച്ചു. ഔദ്യോഗിക വെബ്സൈറ്റിൽ നിങ്ങളുടെ നില പരിശോധിക്കുക."),
    (("syllabus",),
     "Syllabus update published. Read the details in the official notice.",
     "സിലബസ് സംബന്ധിച്ച അറിയിപ്പ് പ്രസിദ്ധീകരിച്ചു. വിശദാംശങ്ങൾ ഔദ്യോഗിക അറിയിപ്പിൽ വായിക്കുക."),
    (("recruitment", "vacanc", "posts", "apply", "notification", "advt", "advertisement", "walk-in", "jobs"),
     "New recruitment notification. Read the eligibility and last date, then apply on the official website.",
     "പുതിയ നിയമന വിജ്ഞാപനം. യോഗ്യതയും അവസാന തീയതിയും വായിച്ച ശേഷം ഔദ്യോഗിക വെബ്സൈറ്റിൽ അപേക്ഷിക്കുക."),
    (("exam",),
     "Exam update. Check the details in the official notice.",
     "പരീക്ഷ സംബന്ധിച്ച അറിയിപ്പ്. വിശദാംശങ്ങൾ ഔദ്യോഗിക അറിയിപ്പിൽ പരിശോധിക്കുക."),
]
DEFAULT_EXPLAIN = (
    "New update. Open the link for details.",
    "പുതിയ അറിയിപ്പ്. വിശദാംശങ്ങൾക്ക് ലിങ്ക് തുറക്കുക.",
)


def explain(title):
    low = title.lower()
    for keys, en, ml in EXPLAIN:
        if any(k in low for k in keys):
            return en, ml
    return DEFAULT_EXPLAIN


def ml_title(title):
    # Free, unofficial translation endpoint. If it ever fails, posts still go out without it.
    try:
        r = requests.get(
            "https://translate.googleapis.com/translate_a/single",
            params={"client": "gtx", "sl": "en", "tl": "ml", "dt": "t", "q": title},
            headers=HEADERS, timeout=15,
        )
        r.raise_for_status()
        return "".join(seg[0] for seg in r.json()[0] if seg and seg[0]).strip()
    except Exception:
        return ""


def main():
    state = load_state()
    seen = set(state["seen"])
    stats, new_items = {}, []

    for name, url, group in SOURCES:
        try:
            items = extract(url)
            stats[name] = f"OK {len(items)} links"
        except Exception as e:
            stats[name] = f"FAIL {type(e).__name__}"
            continue
        if name not in state["seeded"]:
            for it in items:
                seen.add(it["id"])
            state["seeded"].append(name)
            continue
        fresh = [it for it in items if it["id"] not in seen]
        if fresh and fresh[0]["news"]:
            fresh = fresh[:NEWS_MAX_PER_SOURCE_PER_RUN]
        for it in fresh:
            it.update(source=name, group=group)
            new_items.append(it)

    posted = 0
    for it in new_items[:MAX_POSTS_PER_RUN]:
        t, l = html.escape(it["title"]), it["link"]
        en, ml = explain(it["title"])
        mlt = ml_title(it["title"])
        mlt_line = f"<i>{html.escape(mlt)}</i>\n" if mlt else ""
        expl = (f"📖 <b>English:</b> {en}\n"
                f"📖 <b>മലയാളം:</b> {ml}")
        blog_expl = (f"<p><b>English:</b> {en}</p><p><b>മലയാളം:</b> {ml}</p>"
                     + (f"<p>{html.escape(mlt)}</p>" if mlt else ""))
        if it["news"]:
            outlet = f" ({html.escape(it['outlet'])})" if it.get("outlet") else ""
            msg = (f"📰 <b>{t}</b>\n{mlt_line}\n{expl}\n\n"
                   f"📌 {it['group']} | {html.escape(it['source'])}{outlet}\n"
                   f"🔗 <a href=\"{l}\">Read more</a>")
            blog_body = (f"<p><b>{t}</b></p>{blog_expl}<p>Category: {it['group']}</p>"
                         f"<p>Read the full report here: <a href=\"{l}\" rel=\"nofollow\">source link</a></p>"
                         f"<p>Always verify details on the official website before applying.</p>")
        else:
            msg = (f"🔔 <b>{t}</b>\n{mlt_line}\n{expl}\n\n"
                   f"📌 {it['group']} | {html.escape(it['source'])}\n"
                   f"🔗 <a href=\"{l}\">Official link</a>")
            blog_body = (f"<p><b>{t}</b></p>{blog_expl}<p>Category: {it['group']} ({html.escape(it['source'])})</p>"
                         f"<p>Check the official notice here: <a href=\"{l}\" rel=\"nofollow\">{l}</a></p>"
                         f"<p>Always verify details on the official website before applying.</p>")
        ok = tg_send(TG_CHAT, msg)
        try:
            blogger_post(it["title"], blog_body)
        except Exception as e:
            stats["Blogger"] = f"FAIL {type(e).__name__}"
        if ok:
            seen.add(it["id"])
            posted += 1
        time.sleep(4)

    now = datetime.datetime.now(IST)
    today = now.strftime("%Y-%m-%d")
    if state.get("last_health") != today and now.hour >= 8:
        lines = [f"{k}: {v}" for k, v in stats.items()]
        report = (f"\u2705 Health report {today}\nPosted this run: {posted}\nPending: "
                  f"{max(0, len(new_items) - posted)}\n\n" + "\n".join(lines))
        if tg_send(ADMIN_CHAT, report):
            state["last_health"] = today

    state["seen"] = list(seen)
    save_state(state)
    print(stats, "posted", posted)


if __name__ == "__main__":
    main()
    
