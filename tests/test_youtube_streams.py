import unittest
from datetime import datetime

from scripts.youtube_streams import BERLIN, CHANNEL, assign_announcements, stream_snapshot, update_announcements, update_streams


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
        self.assertNotIn('viewers', league['games'][0]['youtube'])
        self.assertNotIn('youtube', league['games'][1])

    def test_public_programme_matches_ordered_teams_and_rejects_competing_videos(self):
        game = dict(id='fixture', home='a', away='b', date='2026-12-19T18:00')
        leagues = {'sued': {'teams': {'a': {'name': 'Team A'}, 'b': {'name': 'Team B'}}, 'games': [game]}}
        def listing(video_id, competition):
            return (f'<article><p class="meta">19.12.2026, 17:50 Uhr · Dyn Volleyball</p>'
                    f'<h2><a href="https://www.youtube.com/watch?v={video_id}">'
                    f'Team A - Team B ({competition} 26/27)</a></h2></article>')
        first = listing('abcdefghijk', '2. Volleyball Bundesliga Süd F')
        second = listing('12345678901', '2. Volleyball Bundesliga Süd F')
        self.assertEqual(update_announcements(leagues, first + second), 0)
        self.assertEqual(update_announcements(leagues, first + first), 1)
        self.assertEqual(game['videoAnnouncement']['id'], 'abcdefghijk')
        self.assertNotIn('youtube', game)
        self.assertEqual(update_announcements(leagues, listing('12345678901', '2. Volleyball Bundesliga Süd M')), 0)

    def test_separate_dataset_lead_in_ambiguity_and_outage(self):
        game = dict(id='one', home='a', away='b', date='2026-12-19T18:00')
        leagues = {'sued': {'season': '26/27', 'teams': {
            'a': {'name': 'Team A'}, 'b': {'name': 'SG Erfurt electronic'}}, 'games': [game]}}
        row = ('<article><p class="meta">19.12.2026, 17:20 Uhr · Dyn Volleyball</p>'
               '<h2><a href="https://www.youtube.com/watch?v=newStream27">'
               'Team A - SG Erfurt electronic Damen 1 (2. Volleyball Bundesliga Süd F 26/27)</a></h2></article>')
        snapshot = stream_snapshot(leagues, row, {}, '2026-12-19T16:30:00+00:00')
        self.assertEqual(snapshot['matches']['one']['videoAnnouncement']['id'], 'newStream27')
        self.assertIs(stream_snapshot(leagues, '<html/>', snapshot, 'later'), snapshot)
        leagues['sued']['games'].append(dict(game, id='two'))
        ambiguous = stream_snapshot(leagues, row, snapshot, 'later')
        self.assertTrue(ambiguous['matches']['one']['streamConflict'])
        self.assertTrue(ambiguous['matches']['two']['streamConflict'])

    def test_official_id_resolves_tie_but_rejects_mismatched_metadata(self):
        first = dict(id='first', home='a', away='b', date='2026-12-19T18:00')
        second = dict(first, id='second')
        leagues = {'sued': {'teams': {'a': {'name': 'Team A'}, 'b': {'name': 'Team B'}},
                            'games': [first, second]}}
        row = dict(fixtureId='second', video='newStream27',
                   start=datetime(2026, 12, 19, 17, 50, tzinfo=BERLIN))
        self.assertEqual(assign_announcements(leagues, [row]), 1)
        self.assertNotIn('videoAnnouncement', first)
        conflicts = set()
        self.assertEqual(assign_announcements(leagues, [dict(row, away='Different team')], conflicts), 0)
        self.assertEqual(conflicts, {'second'})
