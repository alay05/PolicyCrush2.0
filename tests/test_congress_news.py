import json
import unittest
from datetime import date
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from sources.news.congress import (
    CONGRESS_BROWSE_URL, _congress_for_date, _introduced_url, fetch_congress_articles,
)


def row(number, bill_type="house-bill"):
    return f'''<li class="expanded">
      <span class="result-heading"><a href="/bill/119th-congress/{bill_type}/{number}">Bill</a></span>
      <span class="result-title">Title {number}</span>
      <span class="result-item">Latest Action: Senate - 12/01/2026 Later action</span>
    </li>'''


@patch("sources.news.congress.Config.CONGRESS_API_KEY", "")
class CongressNewsTests(unittest.TestCase):
    def test_query_matches_introduced_total(self):
        params = parse_qs(urlparse(_introduced_url(date(2026, 11, 30))).query)
        self.assertEqual(json.loads(params["q"][0]), {
            "congress": "all", "source": "legislation",
            "search": 'chamberActionDateTotal:"2026-11-30|119|introduced" AND billIsReserved:"N"',
        })
        self.assertEqual(params["pageSort"], ["documentNumber:asc"])

    @patch("sources.news.congress.fetch_page_html")
    def test_range_pagination_empty_days_and_introduction_date(self, fetch):
        fetch.side_effect = [
            row(1) + '<a href="?page=2" class="next">Next</a>',
            row(1) + row(2, "senate-resolution"),
            '<div class="search-results">No results found.</div>',
            '<div class="search-results">0 results</div>',
            row(3),
        ]
        result = fetch_congress_articles(date(2026, 11, 27), date(2026, 11, 30))
        self.assertEqual(result["url"], CONGRESS_BROWSE_URL)
        self.assertEqual([a["title"] for a in result["articles"]], ["Title 1", "Title 2", "Title 3"])
        self.assertEqual([a["date"] for a in result["articles"]], ["2026-11-30", "2026-11-30", "2026-11-27"])
        self.assertIn("senate-resolution/2", result["articles"][1]["url"])
        urls = [call.args[0] for call in fetch.call_args_list]
        self.assertEqual(len(urls), 5)
        for day, index in [(30, 0), (29, 2), (28, 3), (27, 4)]:
            self.assertEqual(urls[index], _introduced_url(date(2026, 11, day)))

    @patch("sources.news.congress.fetch_page_html", return_value="<title>Access denied</title>")
    def test_blocked_page_is_not_an_empty_day(self, fetch):
        with self.assertRaisesRegex(ValueError, "expected result rows"):
            fetch_congress_articles(date(2026, 11, 30), date(2026, 11, 30))

    def test_congress_changes_on_january_third(self):
        self.assertEqual(_congress_for_date(date(2025, 1, 2)), 118)
        self.assertEqual(_congress_for_date(date(2025, 1, 3)), 119)
        self.assertEqual(_congress_for_date(date(2026, 12, 31)), 119)
        self.assertEqual(_congress_for_date(date(2027, 1, 3)), 120)

    @patch("sources.news.congress.fetch_page_html")
    def test_future_range_is_empty(self, fetch):
        self.assertEqual(fetch_congress_articles(date(2026, 12, 2), date(2026, 12, 1))["articles"], [])
        fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()


@patch("sources.news.congress.Config.CONGRESS_API_KEY", "test-key")
class CongressApiNewsTests(unittest.TestCase):
    @patch("sources.news.congress.fetch_page_html")
    @patch("sources.news.congress._api_get")
    def test_api_paginates_and_filters_introductions_not_latest_actions(self, api, browser):
        def bill(number, introduced, kind="HR"):
            return {"number": number, "type": kind, "title": f"Bill {number}",
                    "introducedDate": introduced,
                    "latestAction": {"actionDate": "2026-12-01"}}
        api.side_effect = [
            {"bills": [bill("1", "2026-12-02"), bill("2", "2026-11-30")],
             "pagination": {"next": "next-page"}},
            {"bills": [bill("3", "2026-11-27", "SRES"), bill("4", "2026-11-26"), bill("5", None)],
             "pagination": {"next": "older-page"}},
        ]
        result = fetch_congress_articles(date(2026, 11, 27), date(2026, 12, 1))
        self.assertEqual([a["date"] for a in result["articles"]], ["2026-11-30", "2026-11-27"])
        self.assertTrue(result["articles"][1]["url"].endswith("/senate-resolution/3"))
        self.assertEqual(api.call_count, 2)
        self.assertEqual(api.call_args.args[1]["offset"], 2)
        self.assertEqual(api.call_args.args[1]["sort"], "introducedDate desc")
        browser.assert_not_called()

    @patch("sources.news.congress._api_get", return_value={"bills": [], "pagination": {}})
    def test_empty_dates_and_cross_congress_range(self, api):
        result = fetch_congress_articles(date(2025, 1, 2), date(2025, 1, 3))
        self.assertEqual(result["articles"], [])
        self.assertEqual([call.args[0] for call in api.call_args_list], ["bill/119", "bill/118"])
