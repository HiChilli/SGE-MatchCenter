import unittest

from scripts.youtube_streams import CHANNEL, update_streams


class YouTubeStreamTests(unittest.TestCase):
    def test_strict_fixture_matching_and_live_counts(self):
        league = {
            'teams': {'a': {'name': 'SG Erfurt electronic'}, 'b': {'name': 'Sparda BSP Stuttgart'}},
            'games': [
                {'id': 'right', 'home': 'a', 'away': 'b', 'date': '2026-12-06T15:00', 'result': None},
                {'id': 'wrong-day', 'home': 'a', 'away': 'b', 'date': '2026-12-13T15:00', 'result': None},
            ],
        }
        def fetch(resource, key, **params):
            if resource == 'search':
                return {'items': [{'id': {'videoId': '_5rl0EwCoak'}}]}
            snippet = {'title': 'SG Erfurt electronic - Sparda BSP Stuttgart (2. Volleyball Bundesliga Süd F 26/27)',
                       'channelId': CHANNEL, 'liveBroadcastContent': 'live'}
            details = {'scheduledStartTime': '2026-12-06T13:50:00Z', 'concurrentViewers': '42'}
            return {'items': [{'id': '_5rl0EwCoak', 'snippet': snippet, 'liveStreamingDetails': details}]}

        self.assertEqual(update_streams({'sued': league}, 'test', '2026-12-06T14:10:00+00:00', fetch), 1)
        self.assertEqual(league['games'][0]['youtube']['viewers'], 42)
        self.assertNotIn('youtube', league['games'][1])
