from scrape_util import normalize_fighter_tag, parse_height_cm


def test_parse_height_cm_converts_feet_and_inches():
    assert parse_height_cm("5' 10\"") == 177.8


def test_parse_height_cm_accepts_missing_profile_measurement():
    assert parse_height_cm("--") == 0.0


def test_parse_height_cm_accepts_malformed_measurement_without_raising():
    assert parse_height_cm("unknown") == 0.0


def test_normalize_fighter_tag_preserves_jr_suffix():
    assert normalize_fighter_tag("Raul Rosas Jr.") == "raul_rosas_jr."
from datetime import date

from bs4 import BeautifulSoup

from scrape_util import fighter_history_stats, fighter_profile_stats


def test_fighter_history_uses_cells_and_handles_decisions_and_case():
    def row(result, when, method, rounds):
        return ('<tr class="b-fight-details__table-row">'
                f'<td>{result}</td>' + '<td></td>' * 5
                + f'<td><p>Event</p><p>{when}</p></td><td><p>{method}</p></td>'
                + f'<td>{rounds}</td><td>5:00</td></tr>')
    html = '<table>' + row('Win', 'Nov. 21, 2026', 'U-DEC', 3) + row(
        'Win', 'Jan. 1, 2026', 'KO/TKO', 2) + row(
        'Loss', 'Jan. 1, 2025', 'SUB', 1) + row(
        'Win', 'Jan. 1, 2027', 'SUB', 1) + '</table>'
    stats = fighter_history_stats(BeautifulSoup(html, 'html.parser'), date(2026, 11, 21))
    assert (stats['wins'], stats['losses'], stats['rounds']) == (2, 1, 6)
    assert (stats['unanimous'], stats['ko'], stats['sub']) == (1, 1, 0)
    assert (stats['win_streak'], stats['longest_win_streak']) == (2, 2)


def test_profile_reads_named_fields_even_if_order_changes():
    values = {'Sub. Avg.': '0.3', 'TD Acc.': '50%', 'TD Avg.': '2.0',
              'Str. Acc.': '100%', 'SLpM': '4.2', 'DOB': 'Oct 14, 1992',
              'STANCE': 'Orthodox', 'Reach': '--', 'Weight': '205 lbs.', 'Height': "6' 3\""}
    html = ''.join(f'<li class="b-list__box-list-item_type_block"><i>{k}:</i> {v}</li>'
                   for k, v in values.items())
    profile = fighter_profile_stats(BeautifulSoup(html, 'html.parser'), date(2026, 11, 21))
    assert profile['strike_acc'] == 1.0
    assert profile['td'] == '2.0'
    assert profile['sub'] == '0.3'
    assert profile['reach'] == profile['height']
    assert profile['age'] == 34
