"""HTTP and parsing helpers for the UFCStats scraper."""

from datetime import date, datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup
from dateutil.parser import parse as parse_date


UFCSTATS_BASE = "https://www.ufcstats.com/"
REQUEST_TIMEOUT = 30


def fighter_profile_stats(soup, as_of):
    """Read profile measurements and averages by label, not page position."""
    values = {}
    for item in soup.select('li.b-list__box-list-item_type_block'):
        label = item.find('i')
        if label:
            key = label.get_text(strip=True).rstrip(':').lower()
            values[key] = item.get_text(' ', strip=True)[len(label.get_text(strip=True)):].strip()
    required = ('height', 'weight', 'reach', 'stance', 'dob', 'slpm', 'str. acc.', 'td avg.', 'td acc.', 'sub. avg.')
    missing = [key for key in required if key not in values]
    if missing:
        raise ValueError(f"Missing UFCStats profile fields: {', '.join(missing)}")
    height = parse_height_cm(values['height'])
    reach = values['reach'].replace('"', '').strip()
    dob = values['dob']
    born = datetime.strptime(dob, '%b %d, %Y').date() if dob != '--' else None
    return {
        'height': height, 'reach': height if reach == '--' else float(reach) * 2.54,
        'weight': values['weight'].replace(' lbs.', ''), 'stance': values['stance'],
        'age': as_of.year - born.year - ((as_of.month, as_of.day) < (born.month, born.day)) if born else 30,
        'strikes': values['slpm'], 'strike_acc': float(values['str. acc.'].rstrip('%')) / 100,
        'td': values['td avg.'], 'td_acc': float(values['td acc.'].rstrip('%')) / 100,
        'sub': values['sub. avg.'],
    }


def fighter_history_stats(soup, as_of, current_title_bout=False):
    """Summarize dated UFCStats history rows through the event date."""
    results = []
    counts = {"rounds": 0, "title_bouts": 0, "wins": 0, "losses": 0,
              "draws": 0, "ko": 0, "sub": 0, "maj": 0, "split": 0, "unanimous": 0}
    for row in soup.select("tr.b-fight-details__table-row"):
        cells = row.find_all("td", recursive=False)
        if not cells:
            continue
        if len(cells) < 10:
            raise ValueError("Unexpected UFCStats fighter history row")
        result = cells[0].get_text(" ", strip=True).lower()
        if result == "next":
            continue
        event_parts = cells[6].find_all("p")
        if len(event_parts) < 2:
            raise ValueError("Missing UFCStats fighter history date")
        try:
            event_date = parse_date(event_parts[-1].get_text(" ", strip=True)).date()
            rounds = int(cells[8].get_text(strip=True))
        except (ValueError, TypeError) as exc:
            raise ValueError("Invalid UFCStats fighter history date or round") from exc
        if event_date > as_of:
            continue
        results.append(result)
        counts["rounds"] += rounds
        if row.find("img", src=lambda src: src and "belt.png" in src):
            counts["title_bouts"] += 1
        if result == "win":
            counts["wins"] += 1
            method = cells[7].find("p")
            method = method.get_text(" ", strip=True).upper() if method else ""
            key = {"KO/TKO": "ko", "SUB": "sub", "M-DEC": "maj",
                   "S-DEC": "split", "U-DEC": "unanimous"}.get(method)
            if key:
                counts[key] += 1
        elif result == "loss":
            counts["losses"] += 1
        elif result == "draw":
            counts["draws"] += 1
    if current_title_bout:
        counts["title_bouts"] = max(0, counts["title_bouts"] - 1)
    counts["win_streak"] = counts["lose_streak"] = counts["longest_win_streak"] = 0
    run = 0
    for result in results:
        run = run + 1 if result == "win" else 0
        counts["longest_win_streak"] = max(counts["longest_win_streak"], run)
    if results and results[0] in {"win", "loss"}:
        key = "win_streak" if results[0] == "win" else "lose_streak"
        for result in results:
            if result != results[0]:
                break
            counts[key] += 1
    return counts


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
