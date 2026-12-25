import copy
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

from scripts import update_league as collector


class LeagueRefreshTest(unittest.TestCase):
    old_stamp = '2026-12-19T10:00:00+00:00'
    stamp = '2026-12-22T07:30:00+00:00'
    recovery = '2026-12-22T10:30:00+00:00'
    ticker_id = '5c5ae53d-66a1-405d-8948-9e334a8535f2'

    def setUp(self):
        self.previous = {
            'sued': {'fetched': self.old_stamp, 'season': '2026/27', 'teams': {'home': {}, 'away': {}},
                     'games': [dict(id='100', date='2026-12-22T08:30', tickerIds=[self.ticker_id],
                                    home='home', away='away', result=None)]},
        }
        for name, value in [('DIVISIONS', {'sued': None}), ('add_points', None),
                            ('add_archive', None), ('refresh_careers', None)]:
            patcher = patch.object(collector, name) if value is None else patch.object(collector, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_outage_and_repeated_outage_keep_data_and_timestamp(self):
        for status_code in (403, 429):
            with self.subTest(status=status_code):
                error = HTTPError('https://www.volleyball-bundesliga.de/', status_code, 'Unavailable', {}, None)
                with patch.object(collector, 'collect', side_effect=error):
                    leagues, status = collector.update_snapshot(self.previous, self.stamp)
                    repeated, _ = collector.update_snapshot(leagues, self.recovery)
                self.assertEqual(status, {'sued': f'HTTP {status_code}'})
                self.assertEqual(repeated, leagues)
                saved = copy.deepcopy(leagues)
                self.assertEqual(saved['sued'].pop('sourceOutage'), {'reason': f'HTTP {status_code}', 'since': self.stamp})
                self.assertEqual(saved, self.previous)

    def test_ticker_confirmation_does_not_change_the_league_timestamp(self):
        feed = {'matchDays': [], 'matchStates': {self.ticker_id: {
            'matchUuid': self.ticker_id, 'started': True, 'eventHistory': [{'timestamp': 1797924600000}],
        }}}
        with patch.object(collector, 'collect', side_effect=TimeoutError()):
            leagues, _ = collector.update_snapshot(self.previous, self.stamp, lambda: feed)
        actual = leagues['sued']
        self.assertEqual(actual['fetched'], self.old_stamp)
        self.assertEqual(actual['games'][0]['liveStatus'], 'SAMS meldete Spielbeginn')
        self.assertEqual(actual['games'][0]['liveChecked'], '2026-12-22T07:30:00+00:00')

    def test_recovery_and_program_errors_are_distinct(self):
        healthy = {**self.previous['sued'], 'fetched': self.recovery}
        previously_blocked = copy.deepcopy(self.previous)
        previously_blocked['sued']['sourceOutage'] = {'since': self.stamp, 'reason': 'HTTP 403'}
        with patch.object(collector, 'collect', return_value=healthy):
            leagues, unavailable = collector.update_snapshot(previously_blocked, self.recovery)
        self.assertEqual(unavailable, {})
        self.assertNotIn('sourceOutage', leagues['sued'])
        with patch.object(collector, 'collect', side_effect=ValueError('bad table')):
            with self.assertRaisesRegex(ValueError, 'bad table'):
                collector.update_snapshot(self.previous, self.stamp)
        with patch.object(collector, 'collect', side_effect=TimeoutError()):
            with self.assertRaisesRegex(RuntimeError, 'no saved league snapshot'):
                collector.update_snapshot({}, self.stamp)
