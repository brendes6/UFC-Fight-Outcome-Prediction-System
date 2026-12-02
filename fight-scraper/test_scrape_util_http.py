from datetime import date
from unittest.mock import Mock

import pytest

from scrape_util import get_text_helper, latest_completed_event_url


def test_selects_latest_completed_event_and_resolves_relative_link():
    html = '''<table>
      <tr><td><a href="/event-details/next">Next</a>
        <img alt="Next"><span class="b-statistics__date">December 5, 2026</span></td></tr>
      <tr><td><a href="/event-details/completed">Completed</a>
        <span class="b-statistics__date">November 21, 2026</span></td></tr>
    </table>'''
    assert latest_completed_event_url(html, date(2026, 12, 2)) == (
        'https://www.ufcstats.com/event-details/completed'
    )


def test_missing_events_fail_with_useful_error():
    with pytest.raises(ValueError, match='no completed event'):
        latest_completed_event_url('<html>Checking your browser</html>')


def test_relative_fight_link_is_resolved():
    response = Mock(text='fight page')
    session = Mock()
    session.get.return_value = response
    assert get_text_helper('/fight-details/abc', session) == 'fight page'
    session.get.assert_called_once_with('https://www.ufcstats.com/fight-details/abc', timeout=30)


def test_empty_url_fails_before_request():
    session = Mock()
    with pytest.raises(ValueError, match='empty UFCStats URL'):
        get_text_helper('', session)
    session.get.assert_not_called()
