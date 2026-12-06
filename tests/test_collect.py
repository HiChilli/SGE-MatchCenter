import unittest
from scripts.update_league import report_id


class PublishedReportTests(unittest.TestCase):
    def test_exact_host_uuid_and_number(self):
        uuid = '620ad730-62b1-4037-a777-732874ef9023'
        prefix = 'https://distributor.sams-score.de/scoresheet/pdf'
        self.assertEqual(report_id(f'{prefix}/{uuid}/4543', '4543'), uuid)
        self.assertEqual(report_id(f'{prefix}/{uuid}/4543.pdf', '4543'), uuid)
        self.assertIsNone(report_id(f'{prefix}/{uuid}/4543', '4043'))
        self.assertIsNone(report_id(f'https://example.com/scoresheet/pdf/{uuid}/4543', '4543'))
