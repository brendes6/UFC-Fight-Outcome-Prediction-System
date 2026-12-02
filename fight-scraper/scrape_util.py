"""HTTP and parsing helpers for the UFCStats scraper."""

from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup


UFCSTATS_BASE = "https://www.ufcstats.com/"
REQUEST_TIMEOUT = 30


def parse_height_cm(value):
    """Convert an UFCStats height to centimeters, tolerating missing values."""
    cleaned = str(value or "").replace("'", "").replace('"', "").strip()
    if cleaned in {"", "--", "nan", "N/A"}:
        return 0.0

    parts = cleaned.split()
    if len(parts) < 2:
        return 0.0
    try:
        total_inches = int(parts[0]) * 12 + int(parts[1])
    except (TypeError, ValueError):
        return 0.0
    return total_inches * 2.54


def normalize_fighter_tag(name):
    """Build the fighter tag used by the scraper and canonical data tables."""
    return "_".join(str(name or "").lower().replace("-", " ").split())


def latest_completed_event_url(html, as_of=None):
    """Return the first completed event, excluding the site's 'Next' event."""
    today = as_of or date.today()
    soup = BeautifulSoup(html, "html.parser")
    for link in soup.find_all("a", href=True):
        if "event-details/" not in link["href"]:
            continue
        row = link.find_parent("tr")
        if row is None or row.find("img", alt=lambda text: text and text.lower() == "next"):
            continue
        date_node = row.select_one(".b-statistics__date")
        if date_node is None:
            continue
        try:
            event_date = datetime.strptime(date_node.get_text(strip=True), "%B %d, %Y").date()
        except ValueError:
            continue
        if event_date <= today:
            return urljoin(UFCSTATS_BASE, link["href"])
    raise ValueError("UFCStats completed-events page contains no completed event")


def get_text_helper(url, session):
    if not isinstance(url, str) or not url.strip():
        raise ValueError("Cannot fetch an empty UFCStats URL")
    response = session.get(urljoin(UFCSTATS_BASE, url), timeout=REQUEST_TIMEOUT)
    response.raise_for_status()

    if "Checking your browser" not in response.text:
        return response.text

    try:
        from scrape_challenge import resolve
    except ImportError as exc:
        raise RuntimeError("UFCStats returned a browser check, but its handler is unavailable") from exc
    result = resolve(response.url, session, response)
    if "Checking your browser" in result:
        raise RuntimeError("UFCStats browser check did not return the requested page")
    return result
