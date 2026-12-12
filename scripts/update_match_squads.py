"""Publish confirmed matchday squads and substitutions from the public VBL ticker."""
import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
BERLIN = ZoneInfo('Europe/Berlin')


def collect_squads(games, feed, previous, now):
    if __package__:
        from .update_league import confirmed_squads
    else:
        from update_league import confirmed_squads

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
        for i, (players, swaps, _) in enumerate(confirmed_squads(state)):
            existing = (old.get('teams') or [{}, {}])[i]
            if players:
                teams.append(dict(players=list(players.values()), swaps=swaps))
            else:
                teams.append(existing)
        if not any(team.get('players') for team in teams):
            continue
        entry = dict(gameId=game['id'], finished=bool(state.get('finished')), teams=teams)
        if old.get('finished') and not entry['finished']:
            result[ticker_id] = old
        elif any(entry[key] != old.get(key) for key in entry):
            result[ticker_id] = dict(entry, checked=now.isoformat(timespec='seconds'))
        else:
            result[ticker_id] = old
    return result


def fixtures(leagues, now, hours):
    local = now.astimezone(BERLIN).replace(tzinfo=None)
    lower = (local - timedelta(hours=hours)).isoformat(timespec='minutes')
    upper = (local + timedelta(hours=1)).isoformat(timespec='minutes')
    return [game for league in leagues.values() for game in league['games']
            if game.get('date') and lower <= game['date'] <= upper and len(game['tickerIds']) == 1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='Print whether there are fixtures to check now')
    parser.add_argument('--ticker-capture', type=Path, help='Use a saved official ticker response for verification')
    args = parser.parse_args()
    now = datetime.now(timezone.utc)
    leagues = json.loads((ROOT / 'league-data.json').read_text(encoding='utf-8'))['leagues']
    if args.check:
        print('true' if fixtures(leagues, now, 5) else 'false')
        return
    from update_league import browser_feed

    path = ROOT / 'match-squads.json'
    previous = json.loads(path.read_text(encoding='utf-8'))['matches']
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
