#!/usr/bin/env python3
"""Tests for everylibrary_places. Run from this directory:

    python3 test_everylibrary_places.py

Stdlib only; search() and the Keychain are stubbed, so no network and no quota.
The cases that matter: an ERROR must not be remembered as "no match" (or one
bad minute would pin a library to its coordinates for good), a wrong postcode
must not match, and every failure must leave the coordinate pin.
"""
import sys
import tempfile
import unittest
import unittest.mock as mock
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import everylibrary_places as ep

ROW = {'name': 'Wandsworth Town Library', 'address': '11 Garratt Lane, Wandsworth',
       'postcode': 'SW18 4AQ', 'lat': '51.456438', 'lon': '-0.192472'}
GOOD = {'id': 'PLACE1', 'displayName': {'text': 'Wandsworth Town Library'},
        'formattedAddress': '11 Garratt Ln, London SW18 4AQ'}


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.mkdtemp()
        p = mock.patch.object(ep, 'PLACES', Path(d) / 'google_places.json')
        p.start()
        self.addCleanup(p.stop)
        k = mock.patch.object(ep, 'api_key', return_value='k')
        k.start()
        self.addCleanup(k.stop)


class Matching(unittest.TestCase):
    def test_postcode_spacing_and_case_ignored(self):
        p = dict(GOOD, formattedAddress='11 Garratt Ln, London sw184aq')
        self.assertTrue(ep.matches(ROW, p))

    def test_other_postcode_rejected(self):
        p = dict(GOOD, formattedAddress='11 Garratt Ln, London SW18 4AR')
        self.assertFalse(ep.matches(ROW, p))

    def test_street_result_rejected(self):
        p = {'id': 'X', 'displayName': {'text': 'Garratt Lane'},
             'formattedAddress': 'Garratt Ln, London SW18 4AQ'}
        row = dict(ROW, name='Dovecot')
        self.assertFalse(ep.matches(row, p))

    def test_shared_distinctive_word_accepted(self):
        p = {'id': 'X', 'displayName': {'text': 'Seacroft Community Hub'},
             'formattedAddress': '1 Seacroft Ave, Leeds LS14 6JD'}
        self.assertTrue(ep.matches(dict(ROW, name='Seacroft Library', postcode='LS14 6JD'), p))

    def test_missing_postcode_never_matches(self):
        self.assertFalse(ep.matches(dict(ROW, postcode=''), GOOD))


class Lookup(Base):
    def test_match_gives_place_link_and_is_cached(self):
        with mock.patch.object(ep, 'search', return_value=[GOOD]) as s:
            url = ep.map_url(ROW, 'id1')
            ep.map_url(ROW, 'id1')
        self.assertEqual(s.call_count, 1)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q['query_place_id'], ['PLACE1'])
        self.assertIn('SW18 4AQ', q['query'][0])

    def test_no_match_gives_pin_and_is_remembered(self):
        with mock.patch.object(ep, 'search', return_value=[]) as s:
            self.assertEqual(ep.map_url(ROW, 'id1'), 'https://www.google.com/maps?q=51.456438,-0.192472')
            ep.map_url(ROW, 'id1')
        self.assertEqual(s.call_count, 1)

    def test_error_gives_pin_and_is_not_remembered(self):
        with mock.patch.object(ep, 'search', side_effect=OSError('429')):
            self.assertIn('maps?q=51.456438', ep.map_url(ROW, 'id1'))
        with mock.patch.object(ep, 'search', return_value=[GOOD]) as s:
            self.assertIn('query_place_id=PLACE1', ep.map_url(ROW, 'id1'))
        self.assertEqual(s.call_count, 1)

    def test_no_key_gives_pin(self):
        with mock.patch.object(ep, 'api_key', return_value=''), \
                mock.patch.object(ep, 'search') as s:
            self.assertIn('maps?q=', ep.map_url(ROW, 'id1'))
        s.assert_not_called()

    def test_no_coordinates_and_no_match_gives_nothing(self):
        with mock.patch.object(ep, 'search', return_value=[]):
            self.assertEqual(ep.map_url(dict(ROW, lat='', lon=''), 'id1'), '')


if __name__ == '__main__':
    unittest.main()
