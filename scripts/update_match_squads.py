"""Publish confirmed matchday squads and substitutions from the public VBL ticker."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BERLIN = ZoneInfo('Europe/Berlin')


def score_pair(value):
    if value and all(type(value.get(side)) is int and value[side] >= 0 for side in ('team1', 'team2')):
        return [value['team1'], value['team2']]
    return None


def collect_squads(games, feed, previous, now):
    if __package__:
        from .update_league import confirmed_squads, extract_lineup
    else:
        from update_league import confirmed_squads, extract_lineup

    result = {}
    for game in games:
        ticker_id, = game['tickerIds']
        old = previous.get(ticker_id, {})
        if old.get('gameId') != game['id']:
            old = {}
        state = feed['matchStates'].get(ticker_id)
        if not state or state.get('matchUuid') != ticker_id:
            if old:
                result[ticker_id] = old
            continue
        teams = []
        for i, (players, swaps, staff) in enumerate(confirmed_squads(state)):
            existing = (old.get('teams') or [{}, {}])[i]
            if players:
                teams.append(dict(players=list(players.values()), swaps=swaps, staff=staff))
            else:
                teams.append(existing)
        finished = state.get('finished') is True
        match_sets = state.get('matchSets') or []
        sets = score_pair(state.get('setPoints'))
        rows = [score_pair(item.get('setScore')) for item in match_sets]
        lineup = extract_lineup(state, now.isoformat(timespec='seconds'))
        events = [event['timestamp'] for event in state.get('eventHistory', [])
                  if isinstance(event.get('timestamp'), int)]
        at = datetime.fromtimestamp(max(events) / 1000, timezone.utc).isoformat() if events else None
        score = None
        if at and state.get('started') and (sets or any(rows)):
            score = dict(at=at, finished=finished, sets=sets, points=rows[-1] if rows else None,
                         setNumber=match_sets[-1].get('setNumber') if match_sets else None,
                         setScores=rows if all(rows) else [])
        if not (finished or score or any(team.get('players') for team in teams)):
            if old:
                result[ticker_id] = old
            continue
        entry = dict(gameId=game['id'], finished=finished, started=state.get('started') is True, teams=teams, score=score,
                     lineup=lineup or old.get('lineup'))
        if old.get('finished') and not entry['finished']:
            result[ticker_id] = old
        elif any(entry[key] != old.get(key) for key in entry):
            result[ticker_id] = dict(entry, checked=now.isoformat(timespec='seconds'))
        else:
            result[ticker_id] = old
    return result


def fixtures(leagues, now, hours, ahead=1.25):
    local = now.astimezone(BERLIN).replace(tzinfo=None)
    lower = (local - timedelta(hours=hours)).isoformat(timespec='minutes')
    upper = (local + timedelta(hours=ahead)).isoformat(timespec='minutes')
    return [game for league in leagues.values() for game in league['games']
            if game.get('date') and lower <= game['date'] <= upper and len(game['tickerIds']) == 1]


def phase(leagues, previous, now):
    """'live' while an unfinished match is near, 'wait' if one follows within hours, otherwise 'false'."""
    def pending(ahead):
        return any(not previous.get(game['tickerIds'][0], {}).get('finished')
                   for game in fixtures(leagues, now, 4, ahead))
    return 'live' if pending(1.25) else 'wait' if pending(5) else 'false'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Print live, wait or false for the fixtures around now')
    parser.add_argument('--ticker-capture', type=Path, help='Use a saved official ticker response for verification')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    leagues = json.loads((ROOT / 'league-data.json').read_text(encoding='utf-8'))['leagues']
    path = ROOT / 'match-squads.json'
    previous = json.loads(path.read_text(encoding='utf-8'))['matches']
    if args.check:
        print(phase(leagues, previous, now))
        return
    from update_league import browser_feed

    feed = json.loads(args.ticker_capture.read_text(encoding='utf-8')) if args.ticker_capture else browser_feed()
    matches = collect_squads(fixtures(leagues, now, 24), feed, previous, now)
    entries = [f'    {json.dumps(key)}: {json.dumps(entry, ensure_ascii=False, separators=(",", ":"), sort_keys=True)}'
               for key, entry in sorted(matches.items())]
    payload = '{\n  "matches": {\n' + ',\n'.join(entries) + '\n  }\n}\n'
    temporary = path.with_suffix('.tmp')
    temporary.write_text(payload, encoding='utf-8')
    temporary.replace(path)


if __name__ == '__main__':
    main()
