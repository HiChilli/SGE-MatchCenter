import unittest
from unittest.mock import patch
from lxml import html
from scripts.update_league import add_mvp, report_id


class PublishedReportTests(unittest.TestCase):
    def test_exact_host_uuid_and_number(self):
        uuid = '620ad730-62b1-4037-a777-732874ef9023'
        prefix = 'https://distributor.sams-score.de/scoresheet/pdf'
        self.assertEqual(report_id(f'{prefix}/{uuid}/4543', '4543'), uuid)
        self.assertEqual(report_id(f'{prefix}/{uuid}/4543.pdf', '4543'), uuid)
        self.assertIsNone(report_id(f'{prefix}/{uuid}/4543', '4043'))
        self.assertIsNone(report_id(f'https://example.com/scoresheet/pdf/{uuid}/4543', '4543'))


class MvpTests(unittest.TestCase):
    def test_two_highest_values_include_ties_and_exclude_lower_values(self):
        rows = [html.fragment_fromstring(
            f'<tr><td></td><td>{name}</td><td><a href="/teamDetails.xhtml?teamId=1">Team</a></td>'
            f'<td></td><td></td><td></td><td>{count}</td></tr>')
            for name, count in [('A', 5), ('B', 3), ('C', 3), ('D', 1)]]
        teams = {'1': {}}
        with patch('scripts.update_league.read_mvp_rows', return_value=rows):
            add_mvp('sued', 'https://www.volleyball-bundesliga.de/', teams, '2026-12-18T18:00:00Z', {})
        self.assertEqual(teams['1']['mvp'], ['A · 5 Auszeichnungen', 'B · 3 Auszeichnungen', 'C · 3 Auszeichnungen'])
        self.assertEqual(teams['1']['mvpChecked'], '2026-12-18T18:00:00Z')

    def test_failed_mvp_refresh_preserves_the_previous_check_date(self):
        old = {'1': {'mvp': ['A · 5 Auszeichnungen'], 'mvpChecked': '2026-12-16T18:00:00Z'}}
        teams = {'1': {}}
        with patch('scripts.update_league.read_mvp_rows', side_effect=OSError('HTTP 403')):
            add_mvp('sued', 'https://www.volleyball-bundesliga.de/', teams, '2026-12-18T18:00:00Z', old)
        self.assertEqual(teams, old)
