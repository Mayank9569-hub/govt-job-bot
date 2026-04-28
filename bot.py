import os
import json
import time
import hashlib
import logging
import requests
import schedule
from bs4 import BeautifulSoup
from datetime import datetime

# ── Configuration ──────────────────────────────────────────────
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")        # Your Telegram bot token
CHAT_ID   = os.environ.get("CHAT_ID", "")          # Your Telegram chat/user ID
DATA_FILE = "seen_jobs.json"                        # Stores jobs already sent
CHECK_INTERVAL_MINUTES = 60                         # How often to check

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s"
)
log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/122.0.0.0 Safari/537.36"
    )
}

# ── Persistent storage ─────────────────────────────────────────
def load_seen():
    if os.path.exists(DATA_FILE):
        with open(DATA_FILE, "r") as f:
            return set(json.load(f))
    return set()

def save_seen(seen: set):
    with open(DATA_FILE, "w") as f:
        json.dump(list(seen), f)

def job_id(title: str, link: str) -> str:
    return hashlib.md5(f"{title}{link}".encode()).hexdigest()

# ── Scrapers ───────────────────────────────────────────────────

def scrape_freejobalert():
    """Scrape latest jobs from FreeJobAlert.com"""
    jobs = []
    try:
        url = "https://www.freejobalert.com/latest-notifications/"
        r = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")

        # Each row in the notifications table
        for row in soup.select("table.tablesorter tbody tr")[:30]:
            cols = row.find_all("td")
            if len(cols) < 2:
                continue
            a = cols[0].find("a")
            if not a:
                continue
            title = a.get_text(strip=True)
            link  = a.get("href", "https://www.freejobalert.com")
            date  = cols[1].get_text(strip=True) if len(cols) > 1 else ""
            jobs.append({
                "title":  title,
                "link":   link,
                "date":   date,
                "source": "FreeJobAlert"
            })
    except Exception as e:
        log.warning(f"FreeJobAlert scrape failed: {e}")
    return jobs


def scrape_indgovtjobs():
    """Scrape latest jobs from IndGovtJobs.in"""
    jobs = []
    try:
        url = "https://www.indgovtjobs.in/"
        r = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")

        for a in soup.select("div.post-title a, h2.post-title a, .post a")[:20]:
            title = a.get_text(strip=True)
            link  = a.get("href", "")
            if title and link and "recruitment" in link.lower() or "vacancy" in title.lower() or "job" in title.lower():
                jobs.append({
                    "title":  title,
                    "link":   link,
                    "date":   datetime.today().strftime("%d %b %Y"),
                    "source": "IndGovtJobs"
                })
    except Exception as e:
        log.warning(f"IndGovtJobs scrape failed: {e}")
    return jobs


def scrape_sarkariresult():
    """Scrape latest jobs from SarkariResult.com"""
    jobs = []
    try:
        url = "https://www.sarkariresult.com/"
        r = requests.get(url, headers=HEADERS, timeout=15)
        soup = BeautifulSoup(r.text, "html.parser")

        for row in soup.select("table tr")[:25]:
            a = row.find("a")
            if not a:
                continue
            title = a.get_text(strip=True)
            link  = a.get("href", "")
            if not link.startswith("http"):
                link = "https://www.sarkariresult.com" + link
            tds = row.find_all("td")
            date = tds[-1].get_text(strip=True) if tds else ""
            if title:
                jobs.append({
                    "title":  title,
                    "link":   link,
                    "date":   date,
                    "source": "SarkariResult"
                })
    except Exception as e:
        log.warning(f"SarkariResult scrape failed: {e}")
    return jobs


# ── Telegram sender ────────────────────────────────────────────

def send_telegram(text: str):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id":    CHAT_ID,
        "text":       text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True
    }
    try:
        r = requests.post(url, json=payload, timeout=10)
        if not r.ok:
            log.warning(f"Telegram error: {r.text}")
    except Exception as e:
        log.warning(f"Telegram send failed: {e}")


def format_message(job: dict) -> str:
    return (
        f"🆕 <b>New Govt Job Alert!</b>\n\n"
        f"📋 <b>{job['title']}</b>\n"
        f"📅 Date: {job.get('date', 'N/A')}\n"
        f"🌐 Source: {job['source']}\n"
        f"🔗 <a href='{job['link']}'>View Details</a>"
    )


# ── Main check loop ────────────────────────────────────────────

def check_jobs():
    log.info("🔍 Checking for new government job vacancies...")
    seen = load_seen()
    all_jobs = []

    all_jobs += scrape_freejobalert()
    all_jobs += scrape_indgovtjobs()
    all_jobs += scrape_sarkariresult()

    new_count = 0
    for job in all_jobs:
        jid = job_id(job["title"], job["link"])
        if jid not in seen:
            seen.add(jid)
            msg = format_message(job)
            send_telegram(msg)
            new_count += 1
            time.sleep(1)   # avoid flooding Telegram

    save_seen(seen)
    log.info(f"✅ Done. {new_count} new job(s) sent out of {len(all_jobs)} checked.")

    if new_count == 0:
        log.info("No new vacancies found this round.")


def send_startup_message():
    msg = (
        "🤖 <b>Govt Job Alert Bot is now LIVE!</b>\n\n"
        "I will check for new government job vacancies every hour from:\n"
        "• FreeJobAlert\n"
        "• IndGovtJobs\n"
        "• SarkariResult\n\n"
        "You will get instant notifications here as soon as new vacancies are posted! 🎯"
    )
    send_telegram(msg)


# ── Entry point ────────────────────────────────────────────────

if __name__ == "__main__":
    if not BOT_TOKEN or not CHAT_ID:
        print("❌ ERROR: Please set BOT_TOKEN and CHAT_ID environment variables.")
        exit(1)

    log.info("🚀 Bot starting up...")
    send_startup_message()
    check_jobs()   # Run immediately on start

    schedule.every(CHECK_INTERVAL_MINUTES).minutes.do(check_jobs)
    log.info(f"⏰ Scheduled to check every {CHECK_INTERVAL_MINUTES} minutes.")

    while True:
        schedule.run_pending()
        time.sleep(30)
