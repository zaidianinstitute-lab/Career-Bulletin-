import os, json, hashlib, time, datetime, html, re
import requests
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import urllib3

urllib3.disable_warnings()

# ---------- SOURCES: (name, url, group) ----------
# URLs are first guesses. Check the daily health report and fix/replace any that show 0 links.
SOURCES = [
    ("SSC", "https://ssc.gov.in/", "Central"),
    ("UPSC", "https://upsc.gov.in/whats-new", "Central"),
    ("IBPS", "https://www.ibps.in/", "Central"),
    ("RRB", "https://www.rrbcdg.gov.in/", "Central"),
    ("Employment News", "https://www.employmentnews.gov.in/", "Central"),
    ("Kerala PSC", "https://www.keralapsc.gov.in/", "Kerala"),
    ("Kerala PSC Notifications", "https://www.keralapsc.gov.in/notifications", "Kerala"),
    ("Kerala Employment", "https://employment.kerala.gov.in/", "Kerala"),
]

KEYWORDS = [
    "notification", "recruitment", "vacanc", "exam", "result", "admit card",
    "answer key", "notice", "apply", "advt", "advertisement", "interview",
    "shortlist", "syllabus", "cutoff", "cut off", "rank list", "walk-in",
]

TG_TOKEN = os.environ.get("TG_TOKEN", "")
TG_CHAT = os.environ.get("TG_CHAT", "")          # e.g. @yourchannel
ADMIN_CHAT = os.environ.get("ADMIN_CHAT", "")    # your personal chat id (for health report)
BLOG_ID = os.environ.get("BLOGGER_BLOG_ID", "")
G_ID = os.environ.get("G_CLIENT_ID", "")
G_SECRET = os.environ.get("G_CLIENT_SECRET", "")
G_REFRESH = os.environ.get("G_REFRESH_TOKEN", "")

STATE_FILE = "state.json"
MAX_POSTS_PER_RUN = 8
HEADERS = {"User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36"}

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
        r = requests.get(url, headers=HEADERS, timeout=30)
    except requests.exceptions.SSLError:
        r = requests.get(url, headers=HEADERS, timeout=30, verify=False)
    r.raise_for_status()
    return r.text


def extract(name, url):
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
        items.append({"title": title[:200], "link": link})
    return items


def uid(link, title):
    return hashlib.sha1((link + "|" + title).encode()).hexdigest()[:16]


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


def main():
    state = load_state()
    seen = set(state["seen"])
    stats, new_items = {}, []

    for name, url, group in SOURCES:
        try:
            items = extract(name, url)
            stats[name] = f"OK {len(items)} links"
        except Exception as e:
            stats[name] = f"FAIL {type(e).__name__}"
            continue
        if name not in state["seeded"]:
            # first time: remember everything, don't flood the channel
            for it in items:
                seen.add(uid(it["link"], it["title"]))
            state["seeded"].append(name)
            continue
        for it in items:
            if uid(it["link"], it["title"]) not in seen:
                it.update(source=name, group=group)
                new_items.append(it)

    posted = 0
    for it in new_items[:MAX_POSTS_PER_RUN]:
        t, l = html.escape(it["title"]), it["link"]
        msg = (f"\U0001F514 <b>{t}</b>\n\n\U0001F4CC {it['group']} | {html.escape(it['source'])}\n"
               f"\U0001F517 <a href=\"{l}\">Official link</a>")
        ok = tg_send(TG_CHAT, msg)
        try:
            blogger_post(
                it["title"],
                f"<p><b>{t}</b></p><p>Category: {it['group']} ({html.escape(it['source'])})</p>"
                f"<p>Check the official notice here: <a href=\"{l}\" rel=\"nofollow\">{l}</a></p>"
                f"<p>Always verify details on the official website before applying.</p>",
            )
        except Exception as e:
            stats["Blogger"] = f"FAIL {type(e).__name__}"
        if ok:
            seen.add(uid(l, it["title"]))
            posted += 1
        time.sleep(4)

    # daily health report (after 8 AM IST, once per day)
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
    
