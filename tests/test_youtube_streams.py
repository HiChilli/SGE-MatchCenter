import unittest
from datetime import datetime
from unittest.mock import patch

from scripts import youtube_streams as streams
from scripts.youtube_streams import BERLIN, CHANNEL, api_snapshot, assign_announcements, stream_snapshot, update_announcements


class YouTubeStreamTests(unittest.TestCase):
    LEAGUES = {'sued': {'season': '2026/27', 'teams': {
        'a': {'name': 'SG Erfurt electronic'}, 'b': {'name': 'Sparda BSP Stuttgart'}}, 'games': [
        {'id': 'right', 'home': 'a', 'away': 'b', 'date': '2026-12-06T15:00', 'result': None},
        {'id': 'wrong-day', 'home': 'a', 'away': 'b', 'date': '2026-12-13T15:00', 'result': None}]}}
    TITLE = 'SG Erfurt electronic - Sparda BSP Stuttgart (2. Volleyball Bundesliga Süd F 26/27)'

    def fetcher(self, *videos):
        """Videos are (id, title, start, channel)."""
        def fetch(resource, key, **params):
            if resource == 'search':
                return {'items': [{'id': {'videoId': video[0]}} for video in videos]
                        if params['eventType'] == 'upcoming' else []}
            wanted = params['id'].split(',')
            return {'items': [{'id': video, 'snippet': {'title': title, 'channelId': channel},
                               'liveStreamingDetails': {'scheduledStartTime': start}}
                              for video, title, start, channel in videos if video in wanted]}
        return fetch

    def test_api_matches_competition_teams_and_kickoff(self):
        good = ('_5rl0EwCoak', self.TITLE, '2026-12-06T13:50:00Z', CHANNEL)
        others = [
            ('wrongLeague', self.TITLE.replace('Süd F', 'Süd M'), '2026-12-06T13:50:00Z', CHANNEL),
            ('wrongStart1', self.TITLE, '2026-12-06T10:00:00Z', CHANNEL),
            ('wrongChanne', self.TITLE, '2026-12-06T13:50:00Z', 'someone-else'),
            ('reversedTea', 'Sparda BSP Stuttgart - SG Erfurt electronic (2. Volleyball Bundesliga Süd F 26/27)',
             '2026-12-06T13:50:00Z', CHANNEL)]
        first = api_snapshot(self.LEAGUES, {}, 'test', 'one', self.fetcher(good, *others))
        self.assertEqual(first['matches'], {'right': {
            'fixture': dict(division='sued', season='2026/27', home='a', away='b', date='2026-12-06T15:00'),
            'youtube': {'id': '_5rl0EwCoak', 'checked': 'one'}}})
        again = api_snapshot(self.LEAGUES, first, 'test', 'two', self.fetcher(good))
        self.assertEqual(again['matches'], first['matches'])

    def test_api_offers_several_streams_and_recovers(self):
        one = ('newStream27', self.TITLE, '2026-12-06T13:50:00Z', CHANNEL)
        two = ('newStream28', self.TITLE, '2026-12-06T13:55:00Z', CHANNEL)
        both = api_snapshot(self.LEAGUES, {}, 'test', 'one', self.fetcher(one, two))['matches']['right']
        self.assertTrue(both['streamConflict'])
        self.assertEqual([option['id'] for option in both['streamOptions']], ['newStream27', 'newStream28'])
        self.assertNotIn('youtube', both)
        saved = {'matches': {'right': both}}
        recovered = api_snapshot(self.LEAGUES, saved, 'test', 'two', self.fetcher(two))['matches']['right']
        self.assertEqual(recovered['youtube']['id'], 'newStream28')
        self.assertNotIn('streamConflict', recovered)

    def test_api_keeps_the_archive_but_drops_deleted_videos(self):
        fixture = dict(division='sued', season='2026/27', home='a', away='b', date='2026-12-06T15:00')
        saved = {'matches': {'right': {'fixture': fixture, 'youtube': {'id': 'archived001'}}}}
        renamed = ('archived001', 'Highlights', '2026-12-06T13:50:00Z', CHANNEL)
        unrelated = ('newStream27', 'Anderes', '2026-12-20T13:50:00Z', CHANNEL)
        self.assertEqual(api_snapshot(self.LEAGUES, saved, 'test', 'now', self.fetcher(renamed))['matches'], saved['matches'])
        self.assertEqual(api_snapshot(self.LEAGUES, saved, 'test', 'now', self.fetcher(unrelated))['matches'], {})
        with self.assertRaises(ValueError):
            api_snapshot(self.LEAGUES, saved, 'test', 'now', self.fetcher())

    def test_api_without_key_or_connection_leaves_the_file_alone(self):
        before = (streams.Path(streams.__file__).resolve().parents[1] / 'stream-data.json').read_bytes()
        with patch('sys.argv', ['youtube_streams.py', '--api']):
            with patch.dict('os.environ', {'YOUTUBE_API_KEY': ''}):
                streams.main()
            with patch.dict('os.environ', {'YOUTUBE_API_KEY': 'test'}), \
                    patch.object(streams, 'urlopen', side_effect=OSError('offline')), self.assertRaises(SystemExit):
                streams.main()
        after = (streams.Path(streams.__file__).resolve().parents[1] / 'stream-data.json').read_bytes()
        self.assertEqual(before, after)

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
