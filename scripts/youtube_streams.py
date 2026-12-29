"""Collect Dyn stream assignments separately from the VBL schedule."""
import argparse
import json
import os
import re
import unicodedata
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

CHANNEL = 'UCWURHBSgd5qbzR3Sn8_JUFg'
API = 'https://www.googleapis.com/youtube/v3/'
VIDEO_ID = re.compile(r'[\w-]{11}', re.ASCII)


def youtube_json(resource, key, **params):
    request = Request(API + resource + '?' + urlencode(params), headers={'X-Goog-Api-Key': key})
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def normalize(name):
    name = unicodedata.normalize('NFKD', name.casefold())
    return ''.join(character for character in name if character.isascii() and character.isalnum())


STREAM_PROGRAM = 'https://kickscope.org/amp?path=%2Flivestreams'
PROGRAM_LEAGUES = {
    'sued': '2. Volleyball Bundesliga Süd F',
    'nord': '2. Volleyball Bundesliga Nord F',
    'pro': 'Sparda 2. Liga Pro',
    'frauen-1': '1. Volleyball Bundesliga Frauen',
    'maenner-1': '1. Volleyball Bundesliga Männer',
    'maenner-nord': '2. Volleyball Bundesliga Nord M',
    'maenner-sued': '2. Volleyball Bundesliga Süd M',
}


BERLIN = ZoneInfo('Europe/Berlin')
STREAM_FIELDS = ('youtube', 'videoAnnouncement', 'streamConflict', 'streamOptions')
CHANNEL_URL = f'https://www.youtube.com/channel/{CHANNEL}'
TITLE = re.compile(r'(.+?)\s+[-–—]\s+(.+?)\s+\((.+?) \d{2}(?:\d{2})?/\d{2}\)')
TEAM_VARIANTS = {normalize('SG Erfurt electronic Damen 1'): normalize('SG Erfurt electronic')}


def team_name(name):
    key = normalize(name)
    return TEAM_VARIANTS.get(key, key)


def berlin_time(value):
    parsed = datetime.fromisoformat(value)
    return parsed.astimezone(BERLIN) if parsed.tzinfo else parsed.replace(tzinfo=BERLIN)


def program_entries(page):
    from lxml import html

    if not page:
        return
    for anchor in html.fromstring(page).xpath('//article[.//h2/a]/h2/a'):
        article = anchor.xpath('ancestor::article[1]')[0]
        meta = ' '.join(article.xpath('.//p[contains(concat(" ", normalize-space(@class), " "), " meta ")]/text()')).strip()
        time = re.fullmatch(r'(\d{2}\.\d{2}\.\d{4}, \d{2}:\d{2}) Uhr · Dyn Volleyball', meta)
        video = re.fullmatch(r'https://www\.youtube\.com/watch\?v=([\w-]{11})', anchor.get('href', ''), re.ASCII)
        title = TITLE.fullmatch(' '.join(anchor.text_content().split()))
        if time and video and title:
            start = datetime.strptime(time[1], '%d.%m.%Y, %H:%M').replace(tzinfo=BERLIN)
            yield dict(video=video[1], home=title[1], away=title[2], competition=title[3], start=start)


def update_announcements(leagues, page):
    return assign_announcements(leagues, program_entries(page))


def assign_announcements(leagues, entries, conflicts=None):
    """Prefer a supplied official fixture ID and reject contradictory metadata."""
    by_id = {}
    fixtures = {}
    for key, league in leagues.items():
        competition = normalize(PROGRAM_LEAGUES.get(key, ''))
        for game in league['games']:
            if not game.get('date'):
                continue
            pair = tuple(team_name(league['teams'][game[side]]['name']) for side in ('home', 'away'))
            identity = (competition, *pair)
            fixtures.setdefault(identity, []).append(game)
            by_id.setdefault(game['id'], []).append((identity, game))

    conflicts = conflicts if conflicts is not None else set()
    by_video = {}
    rejected_videos = set()
    by_game = {}
    existing = {}
    for records in by_id.values():
        for _, game in records:
            for field in ('youtube', 'videoAnnouncement'):
                record = game.get(field) or {}
                if record.get('id') and (field == 'youtube' or record.get('matchDate') == game['date']):
                    existing.setdefault(record['id'], set()).add(game['id'])

    for entry in entries:
        video = entry['video']
        if not VIDEO_ID.fullmatch(video):
            continue
        identity = (normalize(entry.get('competition', '')),
                    team_name(entry.get('home', '')), team_name(entry.get('away', '')))
        start = entry['start'].astimezone(BERLIN)

        def timing_matches(game):
            kickoff = berlin_time(game['date'])
            return kickoff.date() == start.date() and abs((kickoff - start).total_seconds()) <= 3600

        official_id = entry.get('fixtureId')
        if official_id is not None:
            records = by_id.get(str(official_id), [])
            candidates = [game for expected, game in records
                          if all(not actual or actual == known for actual, known in zip(identity, expected))
                          and timing_matches(game)]
            if len(records) != 1 or len(candidates) != 1:
                rejected_videos.add(video)
                conflicts.update(game['id'] for _, game in records)
                conflicts.update(existing.get(video, ()))
                conflicts.update(game['id'] for game in fixtures.get(identity, ()) if timing_matches(game))
                continue
        else:
            candidates = [game for game in fixtures.get(identity, ()) if all(identity) and timing_matches(game)]
            if not candidates:
                # A known video with changed metadata must not silently keep its old link.
                rejected_videos.add(video)
                conflicts.update(existing.get(video, ()))
        if len(candidates) > 1:
            conflicts.update(game['id'] for game in candidates)
        for game in candidates:
            by_video.setdefault(video, set()).add(game['id'])
            assignments = by_game.setdefault(game['id'], {})
            if video in assignments and assignments[video][1] != start:
                conflicts.add(game['id'])
            assignments[video] = (game, start)

    for video, ids in by_video.items():
        related = ids | existing.get(video, set())
        if len(related) > 1 or video in rejected_videos:
            conflicts.update(related)

    updated = 0
    for game_id, candidates in by_game.items():
        if len(candidates) != 1:
            conflicts.add(game_id)
            continue
        video, (game, start) = next(iter(candidates.items()))
        prior = game.get('videoAnnouncement') or {}
        if ((game.get('youtube') or {}).get('id') not in (None, video)
                or (prior.get('matchDate') == game['date'] and prior.get('id') != video)):
            conflicts.add(game_id)
        if game_id in conflicts:
            continue
        game.pop('streamConflict', None)
        announcement = dict(id=video, matchDate=game['date'], start=start.isoformat(timespec='minutes'), source=STREAM_PROGRAM)
        if prior != announcement:
            game['videoAnnouncement'] = announcement
            updated += 1
    return updated


def fixture_identity(division, league, game):
    return dict(division=division, season=league.get('season'),
                home=game['home'], away=game['away'], date=game['date'])


def stream_snapshot(leagues, page, previous, checked):
    entries = list(program_entries(page))
    if not entries:
        return previous
    leagues = deepcopy(leagues)
    for division, league in leagues.items():
        for game in league['games']:
            saved = previous.get('matches', {}).get(game['id'], {})
            if saved.get('fixture') == fixture_identity(division, league, game):
                game.update({key: saved[key] for key in STREAM_FIELDS if key in saved})
    conflicts = set()
    assign_announcements(leagues, entries, conflicts)
    matches = {}
    for division, league in leagues.items():
        for game in league['games']:
            if game['id'] in conflicts:
                game['streamConflict'] = True
            fields = {key: game[key] for key in STREAM_FIELDS if key in game}
            if fields:
                matches[game['id']] = dict(fixture=fixture_identity(division, league, game), **fields)
    return dict(version=1, source=STREAM_PROGRAM, checked=checked, matches=matches)


def channel_videos(known, key, fetch=youtube_json):
    """Return the channel's current broadcasts and the known videos that still exist."""
    ids = set(known)
    for event_type in ('live', 'upcoming', 'completed'):
        token = None
        for _ in range(3 if event_type == 'upcoming' else 1):
            params = dict(part='id', channelId=CHANNEL, type='video', eventType=event_type, maxResults=50, order='date')
            search = fetch('search', key, **params, **({'pageToken': token} if token else {}))
            ids.update(item['id']['videoId'] for item in search['items'] if 'videoId' in item.get('id', {}))
            token = search.get('nextPageToken')
            if not token:
                break
    ids = sorted(video for video in ids if VIDEO_ID.fullmatch(video))
    videos = {}
    for offset in range(0, len(ids), 50):
        page = fetch('videos', key, part='snippet,liveStreamingDetails', id=','.join(ids[offset:offset + 50]), maxResults=50)
        videos.update((video['id'], video) for video in page['items'])
    return videos


def api_snapshot(leagues, previous, key, checked, fetch=youtube_json):
    """Match official channel videos by competition, ordered teams and kickoff. Never pick between several."""
    saved = {game: record for game, record in previous.get('matches', {}).items() if record.get('fixture')}
    known = {record[field]['id'] for record in saved.values()
             for field in ('youtube', 'videoAnnouncement') if (record.get(field) or {}).get('id')}
    videos = channel_videos(known, key, fetch)
    if not any(video['snippet'].get('channelId') == CHANNEL for video in videos.values()):
        raise ValueError('keine Videos des Dyn-Kanals in der API-Antwort')

    fixtures = {}
    games = {}
    for division, league in leagues.items():
        competition = normalize(PROGRAM_LEAGUES.get(division, ''))
        for game in league['games']:
            games[game['id']] = (division, league, game)
            if game.get('date') and competition:
                pair = tuple(team_name(league['teams'][game[side]]['name']) for side in ('home', 'away'))
                fixtures.setdefault((competition, *pair), []).append(game)

    found = {}
    for video in videos.values():
        snippet = video['snippet']
        start = video.get('liveStreamingDetails', {}).get('scheduledStartTime')
        title = TITLE.fullmatch(' '.join(snippet['title'].split()))
        if snippet.get('channelId') != CHANNEL or not start or not title:
            continue
        start = datetime.fromisoformat(start.replace('Z', '+00:00')).astimezone(BERLIN)
        identity = (normalize(title[3]), team_name(title[1]), team_name(title[2]))
        candidates = [game for game in fixtures.get(identity, ())
                      if abs((berlin_time(game['date']) - start).total_seconds()) <= 3600]
        if len(candidates) == 1:
            found.setdefault(candidates[0]['id'], []).append(dict(
                id=video['id'], title=snippet['title'], start=start.isoformat(timespec='minutes')))

    matches = {}
    for game_id, (division, league, game) in games.items():
        fixture = fixture_identity(division, league, game)
        record = saved.get(game_id, {})
        old = record if record.get('fixture') == fixture else {}
        options = sorted(found.get(game_id, []), key=lambda option: (option['start'], option['id']))
        if len(options) > 1:
            matches[game_id] = dict(fixture=fixture, streamConflict=True, streamOptions=options)
        elif options:
            stream = old.get('youtube') or {}
            if stream.get('id') != options[0]['id']:
                stream = dict(id=options[0]['id'], checked=checked)
            matches[game_id] = dict(fixture=fixture, youtube=stream)
        else:
            # Keep earlier assignments while their video still exists on YouTube.
            fields = {field: old[field] for field in ('youtube', 'videoAnnouncement')
                      if (old.get(field) or {}).get('id') in videos}
            if fields:
                matches[game_id] = dict(fixture=fixture, **fields)
    return dict(version=1, source=CHANNEL_URL, checked=checked, matches=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', type=Path, help='Previously downloaded public programme HTML')
    parser.add_argument('--api', action='store_true', help='Use the official YouTube Data API with YOUTUBE_API_KEY')
    args = parser.parse_args()
    key = os.getenv('YOUTUBE_API_KEY', '').strip()
    if args.api and not key:
        print('::notice::Streamdaten unverändert: YOUTUBE_API_KEY ist nicht hinterlegt')
        return
    root = Path(__file__).resolve().parents[1]
    path = root / 'stream-data.json'
    previous = json.loads(path.read_text()) if path.exists() else {}
    leagues = json.loads((root / 'league-data.json').read_text())['leagues']
    try:
        page = None
        if args.api:
            checked = datetime.now(timezone.utc)
        elif args.capture:
            page = args.capture.read_bytes()
            checked = datetime.fromtimestamp(args.capture.stat().st_mtime, timezone.utc)
        else:
            with urlopen(STREAM_PROGRAM, timeout=20) as response:
                page = response.read()
            checked = datetime.now(timezone.utc)
        if previous.get('checked') and checked < datetime.fromisoformat(previous['checked']):
            raise SystemExit('Streamdaten unverändert: der Programmstand ist älter als der gespeicherte Stand')
        snapshot = (api_snapshot(leagues, previous, key, checked.isoformat()) if args.api
                    else stream_snapshot(leagues, page, previous, checked.isoformat()))
    except (OSError, ValueError, KeyError) as error:
        raise SystemExit(f'Streamdaten unverändert: {error}') from error
    if snapshot is previous:
        raise SystemExit('Streamdaten unverändert: keine lesbaren Dyn-Programmeinträge')
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    temporary.replace(path)
    print(f'{len(snapshot["matches"])} Stream-Einträge · Stand {snapshot["checked"]}')


if __name__ == '__main__':
    main()
