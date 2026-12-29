import unittest
from datetime import datetime, timezone
from scripts.update_match_squads import phase


class MatchdayPhaseTest(unittest.TestCase):
    LEAGUES = {'sued': {'games': [{'id': 'g', 'date': '2027-01-09T19:30', 'tickerIds': ['t']}]}}

    def at(self, hour, minute=0, previous=None):
        # Berlin is one hour ahead of UTC in January.
        return phase(self.LEAGUES, previous or {}, datetime(2027, 1, 9, hour, minute, tzinfo=timezone.utc))

    def test_one_run_covers_the_day_until_every_match_ended(self):
        self.assertEqual(self.at(12), 'false')
        self.assertEqual(self.at(14), 'wait')
        self.assertEqual(self.at(17, 20), 'live')
        self.assertEqual(self.at(20, 30, {'t': {'finished': False}}), 'live')
        self.assertEqual(self.at(20, 30, {'t': {'finished': True}}), 'false')
        self.assertEqual(self.at(22, 45), 'false')


if __name__ == '__main__':
    unittest.main()
