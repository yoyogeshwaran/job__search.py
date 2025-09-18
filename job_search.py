#!/usr/bin/env python3
"""
Daily job search and email sender.
Requires: requests
Usage: python job_search.py
"""

import os
import requests
import smtplib
import html
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from datetime import datetime

# === Config (from env / GitHub Secrets) ===
SERPAPI_KEY = os.getenv("SERPAPI_KEY", "")
SMTP_HOST = os.getenv("SMTP_HOST")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
TO_EMAIL = os.getenv("TO_EMAIL")

KEYWORDS = [
    "entry level full stack java developer",
    "junior full stack java developer",
    "fresher full stack java developer",
    "entry level networking engineer",
    "junior network engineer",
    "fresher network engineer",
]
LOCATION = os.getenv("JOB_LOCATION", "")  # optional; e.g. "Bengaluru, India"

# Helper filters
ENTRY_TERMS = ["entry", "junior", "fresher", "graduate", "0-1", "0-2"]

def search_remotive(query):
    # Remotive is a useful remote/startup-friendly job source (public API)
    url = f"https://remotive.io/api/remote-jobs?search={requests.utils.quote(query)}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        data = r.json()
        jobs = data.get("jobs", [])
        results = []
        for j in jobs:
            title = j.get("title")
            company = j.get("company_name")
            url = j.get("url")
            description = j.get("description") or ""
            # basic entry-level filter
            if any(t in (title or "").lower() for t in ENTRY_TERMS) or any(t in (description or "").lower() for t in ENTRY_TERMS):
                results.append({
                    "source": "Remotive",
                    "title": title, "company": company,
                    "location": j.get("candidate_required_location", ""),
                    "url": url, "snippet": description[:400]
                })
        return results
    except Exception as e:
        print("Remotive error:", e)
        return []

def search_serpapi(query, location=""):
    if not SERPAPI_KEY:
        return []
    params = {
        "engine": "google_jobs",
        "q": query,
        "api_key": SERPAPI_KEY,
    }
    if location:
        params["location"] = location
    try:
        resp = requests.get("https://serpapi.com/search.json", params=params, timeout=20)
        resp.raise_for_status()
        js = resp.json()
        jobs = js.get("jobs_results") or js.get("jobs", [])
        results = []
        for j in jobs:
            title = j.get("title")
            company = j.get("company_name") or j.get("company_name_raw") or j.get("company")
            url = j.get("link") or j.get("apply_link") or j.get("url")
            snippet = j.get("description") or j.get("snippet", "")
            # entry-level check
            if any(t in (title or "").lower() for t in ENTRY_TERMS) or any(t in (snippet or "").lower() for t in ENTRY_TERMS):
                results.append({
                    "source": "Google Jobs (SerpApi)",
                    "title": title, "company": company,
                    "location": j.get("location", ""),
                    "url": url, "snippet": snippet[:400]
                })
        return results
    except Exception as e:
        print("SerpApi error:", e)
        return []

def dedupe(jobs):
    seen = set()
    out = []
    for j in jobs:
        key = (j.get("title"), j.get("company"), j.get("url"))
        if key in seen:
            continue
        seen.add(key)
        out.append(j)
    return out

def build_email_html(jobs):
    now = datetime.utcnow().strftime("%Y-%m-%d %H:%M UTC")
    html_parts = [f"<h2>Daily job results — {now}</h2>"]
    if not jobs:
        html_parts.append("<p>No matching jobs found today.</p>")
    else:
        html_parts.append(f"<p>Found {len(jobs)} matching openings.</p>")
        html_parts.append("<ul>")
        for j in jobs:
            title = html.escape(j.get("title",""))
            company = html.escape(j.get("company","") or "")
            loc = html.escape(j.get("location","") or "")
            url = j.get("url") or "#"
            snippet = html.escape(j.get("snippet",""))
            source = html.escape(j.get("source",""))
            html_parts.append(
                f"<li><strong><a href='{url}'>{title}</a></strong> — {company} ({loc})<br>"
                f"<em>{source}</em><br>{snippet}...</li><br>"
            )
        html_parts.append("</ul>")
    return "\n".join(html_parts)

def send_email(subject, html_body):
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = SMTP_USER
    msg["To"] = TO_EMAIL
    part = MIMEText(html_body, "html")
    msg.attach(part)

    s = smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=30)
    try:
        s.ehlo()
        if SMTP_PORT == 587:
            s.starttls()
            s.ehlo()
        s.login(SMTP_USER, SMTP_PASS)
        s.sendmail(SMTP_USER, [TO_EMAIL], msg.as_string())
        print("Email sent to", TO_EMAIL)
    finally:
        s.quit()

def main():
    all_jobs = []
    for k in KEYWORDS:
        all_jobs += search_remotive(k)
        all_jobs += search_serpapi(k, LOCATION)

    # Simple ranking: prefer sources and startup-y keywords in company/description
    prioritized = []
    for j in all_jobs:
        score = 0
        # startup hints
        snippet = (j.get("snippet") or "").lower()
        if any(x in snippet for x in ["startup", "seed", "series a", "series b", "angel"]):
            score += 10
        if j.get("source","").lower().startswith("remotive"):
            score += 5
        j["_score"] = score
        prioritized.append(j)
    prioritized.sort(key=lambda x: x["_score"], reverse=True)

    final = dedupe(prioritized)[:50]  # top 50
    body = build_email_html(final)
    subj = f"Job Alerts — {len(final)} matches — {datetime.utcnow().date()}"
    send_email(subj, body)

if __name__ == "__main__":
    main()
