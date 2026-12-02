import json
import re
from datetime import date, timedelta
from urllib.parse import urlencode, urljoin

from bs4 import BeautifulSoup

from config import Config
from sources.congress_meetings import _api_get
from sources.fetching import fetch_page_html

CONGRESS_BROWSE_URL = "https://www.congress.gov/bills-with-chamber-action/browse-by-date"


def _congress_for_date(day):
    # A new Congress begins January 3 of each odd-numbered year.
    year = day.year - (day.year % 2 == 1 and day < date(day.year, 1, 3))
    return (year - 1789) // 2 + 1


def _introduced_url(day):
    query = {
        "congress": "all",
        "source": "legislation",
        "search": (
            f'chamberActionDateTotal:"{day.isoformat()}|{_congress_for_date(day)}|introduced" '
            'AND billIsReserved:"N"'
        ),
    }
    return "https://www.congress.gov/search?" + urlencode({
        "q": json.dumps(query, separators=(",", ":")),
        "pageSort": "documentNumber:asc",
    })


def _daily_articles(day):
    url = _introduced_url(day)
    visited = set()
    results = []
    while url:
        if url in visited:
            raise ValueError("Congress.gov pagination repeated a page")
        visited.add(url)
        html = fetch_page_html(
            url,
            wait_for_selector="li.expanded, .search-results, #search-results, .search-results-wrapper",
            timeout_seconds=100,
        )
        soup = BeautifulSoup(html, "html.parser")
        items = soup.select("li.expanded")
        if not items:
            # Empty dates are normal; challenge/error pages must not look like success.
            if re.search(r"\b(?:0 results|no results|no search results|no results found)\b", soup.get_text(" ", strip=True), re.I):
                break
            raise ValueError(f"Congress.gov search for {day} did not include expected result rows")

        for item in items:
            title = item.select_one("span.result-title")
            link = item.select_one("span.result-heading a[href*='/bill/']")
            if not title or not link:
                raise ValueError(f"Congress.gov search for {day} included an incomplete bill row")
            results.append({
                "title": title.get_text(" ", strip=True),
                "url": urljoin(url, link["href"]).split("?", 1)[0],
                "date": day.isoformat(),
            })

        next_link = soup.select_one("a[rel='next'][href], a.next[href], li.next a[href]")
        if not next_link:
            next_link = next((
                a for a in soup.select("a[href]")
                if a.get_text(" ", strip=True).lower() in {"next", "next page", "next ›", "next »"}
            ), None)
        url = urljoin(url, next_link["href"]) if next_link else None
    return results


BILL_PATHS = {
    "HR": "house-bill", "S": "senate-bill",
    "HRES": "house-resolution", "SRES": "senate-resolution",
    "HJRES": "house-joint-resolution", "SJRES": "senate-joint-resolution",
    "HCONRES": "house-concurrent-resolution", "SCONRES": "senate-concurrent-resolution",
}


def fetch_congress_articles_from_api(start_date, end_date):
    """Retrieve introductions from both chambers, ordered by introduction date."""
    articles = {}
    for congress in range(_congress_for_date(end_date), _congress_for_date(start_date) - 1, -1):
        offset = 0
        while True:
            payload = _api_get(f"bill/{congress}", {
                "limit": 250, "offset": offset, "sort": "introducedDate desc",
            })
            bills = payload["bills"]
            crossed_start = False
            for bill in bills:
                introduced = bill.get("introducedDate")
                # Reserved numbers have no introduction and must be excluded.
                if not introduced:
                    continue
                introduced_day = date.fromisoformat(introduced)
                if introduced_day < start_date:
                    crossed_start = True
                    continue
                if introduced_day > end_date:
                    continue
                bill_path = BILL_PATHS[bill["type"].upper()]
                # Congress.gov accepts the numeric Congress with its ordinal suffix.
                suffix = "th" if 10 <= congress % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(congress % 10, "th")
                url = f"https://www.congress.gov/bill/{congress}{suffix}-congress/{bill_path}/{bill['number']}"
                articles[url] = {
                    "title": bill["title"].strip(), "url": url, "date": introduced,
                }
            if crossed_start or not bills or not payload.get("pagination", {}).get("next"):
                break
            offset += len(bills)
    return {
        "url": CONGRESS_BROWSE_URL,
        "articles": sorted(articles.values(), key=lambda item: item["date"], reverse=True),
    }


def fetch_congress_articles(start_date=None, end_date=None):
    """Fetch each day's Introduced → Total search, including both chambers.

    Daily News supplies an earliest date; its range ends today. The API uses
    introduction dates, matching the daily Introduced Total searches.
    """
    end_date = end_date or date.today()
    start_date = start_date or end_date
    if start_date > end_date:
        return {"url": CONGRESS_BROWSE_URL, "articles": []}
    if Config.CONGRESS_API_KEY:
        return fetch_congress_articles_from_api(start_date, end_date)
    results = []
    seen = set()
    day = end_date
    while day >= start_date:
        for article in _daily_articles(day):
            if article["url"] not in seen:
                seen.add(article["url"])
                results.append(article)
        day -= timedelta(days=1)
    return {"url": CONGRESS_BROWSE_URL, "articles": results}
