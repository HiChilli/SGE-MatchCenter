"""Find public Dyn Volleyball streams through the documented YouTube Data API."""
import json
import re
import unicodedata
from datetime import datetime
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


def update_streams(leagues, key, stamp, fetch=youtube_json):
    """Match exact home/away names and the broadcast start, allowing a pregame lead-in."""
    video_ids = set()
    for event_type in ('live', 'upcoming'):
        search = fetch('search', key, part='snippet', channelId=CHANNEL, type='video',
                       eventType=event_type, maxResults=50, order='date')
        video_ids.update(item['id']['videoId'] for item in search['items'] if 'videoId' in item.get('id', {}))
    ids = sorted(video for video in video_ids if VIDEO_ID.fullmatch(video))
    if not ids:
        return 0
    fixtures = {}
    for league in leagues.values():
        for game in league['games']:
            if game['date'] and not game['result']:
                pair = tuple(normalize(league['teams'][game[side]]['name']) for side in ('home', 'away'))
                start = datetime.fromisoformat(game['date']).replace(tzinfo=ZoneInfo('Europe/Berlin'))
                fixtures.setdefault(pair, []).append((game, start))
    matches = {}
    for offset in range(0, len(ids), 50):
        videos = fetch('videos', key, part='snippet,liveStreamingDetails', id=','.join(ids[offset:offset + 50]))
        for video in videos['items']:
            snippet = video['snippet']
            detail = video.get('liveStreamingDetails', {})
            start = detail.get('scheduledStartTime')
            status = snippet.get('liveBroadcastContent')
            if (snippet.get('channelId') != CHANNEL or status not in ('live', 'upcoming') or not start
                    or not VIDEO_ID.fullmatch(video['id'])):
                continue
            title = re.fullmatch(r'(.+?)\s+[-–—]\s+(.+?)\s+\((.*Bundesliga.*|Sparda 2\. Liga Pro.*)\)', snippet['title'], re.I)
            if not title:
                continue
            pair = tuple(normalize(name) for name in title.groups()[:2])
            start = datetime.fromisoformat(start.replace('Z', '+00:00'))
            candidates = [game for game, kickoff in fixtures.get(pair, ())
                          if abs((kickoff - start).total_seconds()) <= 60 * 60]
            if len(candidates) != 1:
                continue
            viewers = detail.get('concurrentViewers')
            stream = dict(id=video['id'], checked=stamp,
                          viewers=int(viewers) if status == 'live' and str(viewers).isdecimal() else None)
            game = candidates[0]
            matches.setdefault(game['id'], []).append((game, stream))
    for candidates in matches.values():
        if len(candidates) == 1:
            game, stream = candidates[0]
            game['youtube'] = stream
    return sum(len(items) == 1 for items in matches.values())
