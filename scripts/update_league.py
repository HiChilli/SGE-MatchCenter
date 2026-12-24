"""Publish a validated snapshot of the official VBL schedules and tables."""
import csv
import io
import json
import os
import re
from copy import deepcopy
from zipfile import ZipFile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from lxml import html

if __package__:
    from .career_history import refresh_careers
else:
    from career_history import refresh_careers

ORIGIN = 'https://www.volleyball-bundesliga.de/'
ROOT = urljoin(ORIGIN, 'cms/home/')
DIVISIONS = {
    'frauen-1': ('1_bundesliga_frauen/statistik/hauptrunde/', 'spielplan', 'tabelle_hauptrunde',
                 '1_bundesliga_frauen/teams_spielerinnen/'),
    **{region: (f'2_bundesliga_frauen/2_bundesliga_frauen_{region}/tabellespielplan/', 'spielplan', 'tabelle',
                f'2_bundesliga_frauen/2_bundesliga_frauen_{region}/') for region in ('pro', 'nord', 'sued')},
    'maenner-1': ('1_bundesliga_maenner/statistik/tabelle/', 'hauptrunde', 'tabelle_hauptrunde',
                  '1_bundesliga_maenner/teamsspieler/'),
    **{f'maenner-{region}': (f'2_bundesliga_maenner/2_bundesliga_maenner_{region}/tabellespielplan/',
                            'spielplan', 'tabelle', f'2_bundesliga_maenner/2_bundesliga_maenner_{region}/')
       for region in ('nord', 'sued')},
}
UUID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'


def response_bytes(url):
    request = Request(url, headers={'User-Agent': 'SGE-MatchCenter (public VBL data)'})
    with urlopen(request, timeout=25) as response:
        return response.read()


def load(url):
    request = Request(url, headers={'User-Agent': 'SGE-MatchCenter (public VBL data)'})
    with urlopen(request, timeout=25) as response:
        return response.read().decode(response.headers.get_content_charset() or 'utf-8-sig')


def clean(value):
    return ' '.join(value.split())


def tree(url):
    return html.fromstring(re.sub(r'^<\?xml[^>]+>','',load(url)).encode('utf-8'), parser=html.HTMLParser(encoding='utf-8'))


def texts(node, xpath):
    return [clean(x.text_content()) for x in node.xpath(xpath)]


def param(url, key):
    return parse_qs(urlsplit(url).query).get(key, [None])[0]


def report_id(url, number):
    parts = urlsplit(url)
    if parts.scheme != 'https' or parts.netloc != 'distributor.sams-score.de':
        return None
    match = re.fullmatch(rf'/scoresheet/pdf/({UUID})/{re.escape(number)}(?:\.pdf)?/?', parts.path, re.I)
    return match[1].lower() if match else None


def parse_table(page):
    table = {}
    for row in page.xpath('//tr[td/a[contains(@href,"teamDetails.xhtml")]]'):
        cells = texts(row, './td')
        if len(cells) < 6 or not cells[0].isdigit():
            continue
        played, wins, sets, points = cells[-4:]
        if not (played.isdigit() and wins.isdigit() and points.isdigit() and re.fullmatch(r'\d+:\d+', sets)):
            continue
        link = row.xpath('./td[2]/a[contains(@href,"teamDetails.xhtml")]')[0]
        names = texts(link, './span[contains(@class,"hideLeSmall")]')
        team = param(link.get('href'), 'teamId')
        table[team] = dict(name=names[0] if names else clean(link.text_content()),
                           rank=int(cells[0]), played=int(played), wins=int(wins), sets=sets, points=int(points))
    return table


def parse_schedule(page, csv_text):
    csv_rows = list(csv.DictReader(io.StringIO(csv_text), delimiter=';'))
    by_number = {row['#']: row for row in csv_rows}
    if len(by_number) != len(csv_rows):
        raise ValueError('Duplicate official match numbers')
    games = []
    venue_urls = {}
    for row in page.xpath('//td[starts-with(@id,"match_")]/parent::tr'):
        cells = row.xpath('./td')
        number = clean(cells[1].text_content())
        data = by_number.pop(number)
        team_ids = [param(cell.xpath('.//a/@href')[0], 'teamId') for cell in cells[2:4]]
        details = urljoin(ORIGIN, row.xpath('.//a[contains(@href,"matchDetails.xhtml")]/@href')[0])
        score = re.match(r'^([0-3]):([0-3])(?:\s|/|$)', data['Ergebnis'])
        result = list(map(int, score.groups())) if score else None
        if result and (max(result) != 3 or min(result) == 3):
            result = None
        reports = [link for link in row.xpath('.//a/@href') if report_id(link, number)]
        locations = row.xpath('.//a[contains(@href,"locationDetails.xhtml")]/@href')
        venue = clean(data['Austragungsort'])
        venue_url = urljoin(ORIGIN, locations[0]) if locations else None
        if venue_url:
            venue_urls.setdefault(venue, set()).add(venue_url)
        raw_date = data['Datum und Uhrzeit']
        date = datetime.strptime(raw_date, '%d.%m.%Y, %H:%M:%S').isoformat(timespec='minutes') if raw_date and raw_date != 'Termin folgt' else None
        set_scores = [[int(a), int(b)] for n in range(1, 6)
                      if (a := (data.get(f'Satz {n} - Ballpunkte 1') or '')).isdigit()
                      and (b := (data.get(f'Satz {n} - Ballpunkte 2') or '')).isdigit()]
        games.append(dict(setScores=set_scores if result and len(set_scores) == sum(result) else [], id=param(details, 'matchId'), number=number, date=date, home=team_ids[0], away=team_ids[1],
                          result=result, venue=venue, venueSource=venue_url, source=details,
                          tickerIds=sorted({report_id(link, number) for link in reports}),
                          report=reports[0] if reports else None, season=data['Saison']))
    if by_number:
        raise ValueError(f'{len(by_number)} CSV fixtures missing in HTML schedule')
    for game in games:
        urls = venue_urls.get(game['venue'], set())
        if not game['venueSource'] and len(urls) == 1:
            game['venueSource'] = next(iter(urls))
    return games


def profile(base, team_id, team, old, stamp):
    source = f'{base}mannschaften.xhtml?c.teamId={team_id}&c.view=teamMain'
    contact = source.replace('teamMain', 'contact')
    if 'tallest' in old and old.get('checked') and datetime.fromisoformat(stamp) - datetime.fromisoformat(old['checked']) < timedelta(days=1):
        return {**old, **team}
    try:
        roster = tree(source)
        header = roster.xpath('//*[@data-team-name]/@data-team-name')
        if team['name'] not in header:
            raise ValueError(f'Profile team mismatch: {header}')
        roster_sizes = []
        for row in roster.xpath('//table[.//th[normalize-space(.)="Size"]]//tr[@data-ri]'):
            cells = texts(row, './td')
            if len(cells) > 1 and re.fullmatch(r'\d+ cm', cells[1]):
                roster_sizes.append((int(cells[1].split()[0]), ' '.join(reversed(cells[0].split(', ')))))
        tallest = [f'{name} · {size} cm' for size, name in roster_sizes
                   if size == max(value[0] for value in roster_sizes)]
        coaches = []
        for row in roster.xpath('//tr[@data-ri]'):
            cells = texts(row, './td')
            if cells and re.fullmatch(r'Trainer|Co-Trainer', cells[-1], re.I):
                parts = cells[0].split(',', 1)
                name = ' '.join(reversed([p.strip() for p in parts]))
                if name:
                    coaches.append(f'{name} ({cells[-1]})')
        club_page = tree(contact)
        clubs = club_page.xpath('//*[contains(@class,"BlockContactView")]//h1[following-sibling::p][1]')
        club = clean(clubs[0].text_content()) if clubs else None
        address = clubs[0].xpath('./following-sibling::p[1]')[0] if clubs else None
        address_text = ' '.join(address.itertext()) if address is not None else ''
        city = re.search(r'\b(\d{5})\s+([^\n]+)', address_text)
        return {**team, 'source': source, 'contact': contact, 'club': club,
                'tallest': tallest, 'city': clean(city[2]) if city else None, 'postal': city[1] if city else None, 'coaches': list(dict.fromkeys(coaches)), 'checked': stamp}
    except (OSError, ValueError, IndexError) as error:
        print(f'{team["name"]}: Profilabruf fehlgeschlagen: {error}')
        return {**old, **team, 'source': source, 'contact': contact}


def fixture_location(game):
    try:
        page = tree(game['source'])
        links = page.xpath('//*[contains(@class,"matchInformationHeader")]//a[contains(@href,"locationDetails.xhtml")]/@href')
        if len(links) == 1:
            return urljoin(ORIGIN, links[0])
    except OSError as error:
        print(f'{game["source"]}: Spielstätte konnte nicht abgerufen werden: {error}')
    return None


def location(url):
    try:
        doc = tree(url)
        for script in doc.xpath('//script/text()'):
            point = re.search(r'position: new google\.maps\.LatLng\(([-.\d]+),\s*([-.\d]+)\)', script)
            if point:
                city = re.search(r'\b\d{5}\s+([^<]+)<br', script)
                return dict(point=[float(point[1]), float(point[2])], city=clean(city[1]) if city else None)
    except OSError as error:
        print(f'{url}: Spielstätte konnte nicht abgerufen werden: {error}')
    return None


def mvp_rows(page):
    return page.xpath('//tr[td/a[contains(@href,"singleMvpDetails.xhtml")]]')


def mvp_total(page, visible_rows):
    pager = page.xpath('//*[contains(@class,"ui-paginator-current")]/text()')
    if not pager:
        return visible_rows
    total = re.search(r'/\s*(\d+)', pager[0])
    if not total:
        raise ValueError('MVP pagination has no record count')
    return int(total[1])


def read_mvp_rows(source):
    page = tree(source)
    rows = mvp_rows(page)
    total = mvp_total(page, len(rows))
    if len(rows) == total:
        return rows
    from playwright.sync_api import Error as BrowserError, sync_playwright
    try:
        with sync_playwright() as playwright, playwright.chromium.launch() as browser:
            tab = browser.new_page()
            response = tab.goto(source, wait_until='domcontentloaded', timeout=20000)
            if not response or not response.ok:
                raise OSError(f'MVP-Seite HTTP {response.status if response else "unbekannt"}')
            current = tab.locator('.ui-paginator-current').first
            collected = []
            seen = set()
            while True:
                position = current.inner_text(timeout=10000)
                if position in seen:
                    raise ValueError('MVP pagination repeated a page')
                seen.add(position)
                document = html.fromstring(tab.content())
                collected.extend(mvp_rows(document))
                more = tab.locator('.ui-paginator-next').first
                if 'ui-state-disabled' in (more.get_attribute('class') or '') or more.is_disabled():
                    break
                more.click()
                tab.wait_for_function(
                    '(previous) => document.querySelector(".ui-paginator-current")?.textContent.trim() !== previous',
                    arg=position.strip(), timeout=10000)
            if len(collected) != total:
                raise ValueError(f'Incomplete MVP table: {len(collected)}/{total}')
            return collected
    except BrowserError as error:
        raise OSError('Öffentliche MVP-Tabelle konnte nicht vollständig geladen werden') from error


def add_mvp(division, base, teams, stamp, previous):
    path = {
        'frauen-1': '1_bundesliga_frauen/statistik/mvp_rankings/mvp.xhtml',
        'pro': '2_bundesliga_frauen/2_bundesliga_frauen_pro/mvp/mvp.xhtml',
        'maenner-1': '1_bundesliga_maenner/statistik/mvprankings/mvp.xhtml',
    }.get(division)
    source = urljoin(ROOT, path) if path else urljoin(base, 'mvp.xhtml')
    for team_id, team in teams.items():
        old = previous.get(team_id, {})
        for key in ('mvp', 'mvpSource', 'mvpChecked'):
            if key in old:
                team[key] = old[key]
    try:
        rankings = {}
        for row in read_mvp_rows(source):
            cells = texts(row, './td')
            links = row.xpath('./td/a[contains(@href,"teamDetails.xhtml")]/@href')
            if len(cells) < 7 or not cells[-1].isdigit() or len(links) != 1:
                raise ValueError('Unexpected MVP row format')
            key = param(links[0], 'teamId')
            name = ' '.join(reversed(cells[1].split(', ')))
            rankings.setdefault(key, []).append((int(cells[-1]), name))
        if not (rankings.keys() & teams.keys()):
            raise ValueError('No matching official MVP entries')
        for team_id, team in teams.items():
            entries = rankings.get(team_id, [])
            highest_counts = sorted({count for count, _ in entries}, reverse=True)[:2]
            team['mvpSource'] = source
            team['mvpChecked'] = stamp
            team['mvp'] = [
                f'{name} · {count} {"Auszeichnung" if count == 1 else "Auszeichnungen"}'
                for count, name in sorted(set(entries), key=lambda entry: (-entry[0], entry[1]))
                if count in highest_counts
            ]
    except (OSError, ValueError) as error:
        print(f'MVP {division}: {error}')


def collect(division, old, stamp):
    route, schedule_page, table_page, profile_route = DIVISIONS[division]
    base = urljoin(ROOT, profile_route)
    schedule = urljoin(ROOT, f'{route}{schedule_page}.xhtml?playingScheduleMode=full')
    table = urljoin(ROOT, f'{route}{table_page}.xhtml')
    page = tree(schedule)
    csv_url = urljoin(ORIGIN, page.xpath('//a[contains(@href,"PlayingScheduleCsvExport")]/@href')[0])
    table_source = load(table)
    table_doc = html.fromstring(table_source.encode('utf-8'), parser=html.HTMLParser(encoding='utf-8'))
    title = texts(table_doc, '//h1')[0].split('|', 1)[1].strip()
    teams = parse_table(table_doc)
    for row in re.findall(r'data_scoreHistory_\d+\.push\((\{[^\n]*\})\);', table_source):
        team = json.loads(row)
        if str(team['id']) in teams and team['name'] == teams[str(team['id'])]['name']:
            teams[str(team['id'])]['tickerTeamId'] = team['uuid']
    games = parse_schedule(page, load(csv_url))
    season = {game['season'] for game in games}
    if len(season) != 1 or len(teams) < 8 or len(games) < 100:
        raise ValueError(f'Unexpected official coverage: {len(teams)} teams, {len(games)} matches, {season}')
    if {game[side] for game in games for side in ('home', 'away')} != set(teams):
        raise ValueError('Table and schedule contain different team IDs')
    if old.get('season') != next(iter(season)):
        old = {}
    old_games = {game['id']: game for game in old.get('games', [])}
    for game in games:
        previous = old_games.get(game['id'], {})
        if any(previous.get(side) != game[side] for side in ('home', 'away')):
            continue
        if previous.get('result') and not game['result']:
            raise ValueError(f'Source lost confirmed result for {game["number"]}')
        if previous.get('report') and not game['report']:
            game['report'] = previous['report']
        if game['date'] == previous.get('date') or game['report']:
            game['tickerIds'] = sorted(set(game['tickerIds'] + previous.get('tickerIds', [])))
            if previous.get('lineup'):
                game['lineup'] = previous['lineup']
    for team_id, team in teams.items():
        finished = [g for g in games if g['result'] and team_id in (g['home'], g['away'])]
        wins = sum(g['result'][int(g['away'] == team_id)] == 3 for g in finished)
        if (len(finished), wins) != (team['played'], team['wins']):
            raise ValueError(f'Standings and results disagree for {team["name"]}')
    locations = old.get('locations', {})
    with ThreadPoolExecutor(max_workers=5) as pool:
        missing_venues = [game for game in games if game['venue'] and not game['venueSource']]
        for game, url in zip(missing_venues, pool.map(fixture_location, missing_venues)):
            game['venueSource'] = url
        urls = sorted({game['venueSource'] for game in games if game['venueSource'] and not locations.get(game['venueSource'])})
        profile_jobs = {key: pool.submit(profile, base, key, team, old.get('teams', {}).get(key, {}), stamp)
                        for key, team in teams.items()}
        locations = {**locations, **{url: value for url, value in zip(urls, pool.map(location, urls)) if value}}
        teams = {key: job.result() for key, job in profile_jobs.items()}
    add_mvp(division, base, teams, stamp, old.get('teams', {}))
    return dict(name=title, season=next(iter(season)), sources=[schedule, table, csv_url],
                fetched=stamp, teams=teams, games=games, locations=locations)


def add_archive(leagues, previous, stamp):
    """Match published final tables by unique exact team name."""
    histories = {}
    for key in ('nord', 'sued', 'pro', 'maenner-nord', 'maenner-sued'):
        gender = 'maenner' if key.startswith('maenner-') else 'frauen'
        region = key.removeprefix('maenner-')
        source = urljoin(ROOT, f'2_bundesliga_{gender}/archiv/2_bundesliga_{gender}_{region}/ergebnisse.xhtml')
        old = previous.get(key, {})
        cached = old.get('archive')
        if cached and datetime.fromisoformat(stamp) - datetime.fromisoformat(cached['checked']) < timedelta(days=7):
            archive = cached
        else:
            archive = dict(checked=stamp, seasons=[])
            try:
                page = tree(source)
                jobs = []
                for block in page.xpath('//*[contains(@class,"samsMatchSeriesOverviewComponentMatchSeriesList")]'):
                    heading = texts(block, './h1')
                    if not heading or not re.match(r'^\d{4}/\d{2} - ', heading[0]):
                        continue
                    for row in block.xpath('./table/tbody/tr'):
                        cells = texts(row, './td')
                        count = re.fullmatch(r'(\d+)/\1', cells[-1]) if cells else None
                        links = row.xpath('.//a[contains(@href,"LeaguePresenter.view=resultTable")]/@href')
                        if count and int(count[1]) > 0 and len(links) == 1:
                            jobs.append((heading[0], urljoin(ORIGIN, links[0])))
                with ThreadPoolExecutor(max_workers=4) as pool:
                    for (title, url), doc in zip(jobs, pool.map(tree, [url for _, url in jobs])):
                        rows = parse_table(doc)
                        names = [team['name'] for team in rows.values()]
                        ranks = {team['name']: team['rank'] for team in rows.values() if names.count(team['name']) == 1}
                        if ranks:
                            archive['seasons'].append(dict(title=title, url=url, ranks=ranks))
            except (OSError, ValueError, IndexError) as error:
                print(f'VBL archive {key}: {error}')
                archive = cached or archive
        leagues[key]['archive'] = archive
        for season in archive['seasons']:
            for name, rank in season['ranks'].items():
                histories.setdefault(name, []).append(dict(title=season['title'], rank=rank, url=season['url']))
    for league in leagues.values():
        for team in league['teams'].values():
            team['history'] = sorted(histories.get(team['name'], []), key=lambda row: row['title'], reverse=True)


def add_points(leagues, previous):
    def contact_key(team):
        return team.get('postal'), team.get('city')

    known = {contact_key(team): (team['point'], team.get('pointBasis', 'Vereins-PLZ'))
             for league in previous.values() for team in league['teams'].values()
             if all(contact_key(team)) and team.get('point')}
    teams = [team for league in leagues.values() for team in league['teams'].values() if all(contact_key(team))]
    missing = {contact_key(team) for team in teams} - known.keys()
    if missing:
        try:
            candidates = {}
            with ZipFile(io.BytesIO(response_bytes('https://download.geonames.org/export/zip/DE.zip'))) as archive:
                with archive.open('DE.txt') as source:
                    for raw in source:
                        row = raw.decode('utf-8').rstrip('\r\n').split('\t')
                        for key in missing:
                            postal, city = key
                            if row[1] == postal and (row[2] == city or row[2].startswith(city + ' ')) and row[9] and row[10]:
                                candidates.setdefault(key, set()).add((float(row[9]), float(row[10])))
            for key, points in candidates.items():
                if len(points) == 1:
                    known[key] = (list(next(iter(points))), 'Vereins-PLZ')
        except (OSError, ValueError) as error:
            print(f'GeoNames: {error}')
    unmatched = {key[1] for key in missing - known.keys()}
    if unmatched:
        try:
            candidates = {}
            with ZipFile(io.BytesIO(response_bytes('https://download.geonames.org/export/dump/DE.zip'))) as archive:
                with archive.open('DE.txt') as source:
                    for raw in source:
                        row = raw.decode('utf-8').split('\t')
                        if row[2] in unmatched and row[6] == 'P' and row[7] in ('PPL', 'PPLA', 'PPLA2', 'PPLA3', 'PPLC'):
                            candidates.setdefault(row[2], []).append([float(row[4]), float(row[5])])
            for key in missing - known.keys():
                places = candidates.get(key[1], [])
                if len(places) == 1:
                    known[key] = (places[0], 'Ortsmitte')
        except (OSError, ValueError) as error:
            print(f'GeoNames Orte: {error}')
    for team in teams:
        if contact_key(team) in known:
            team['point'], team['pointBasis'] = known[contact_key(team)]


def apply_ticker(leagues, feed, stamp):
    """Join verified VBL team UUIDs and the exact local fixture time."""
    entries = {}
    for day in feed['matchDays']:
        for match in day['matches']:
            match_id = match.get('id', '')
            if not re.fullmatch(UUID, match_id) or not match.get('date'):
                continue
            date = datetime.fromtimestamp(match['date'] / 1000, ZoneInfo('Europe/Berlin')).replace(tzinfo=None)
            key = (match.get('team1'), match.get('team2'), date.isoformat(timespec='minutes'))
            entries.setdefault(key, set()).add(match_id)
    matches = 0
    for league in leagues.values():
        for game in league['games']:
            key = tuple(league['teams'][game[side]].get('tickerTeamId') for side in ('home', 'away')) + (game['date'],)
            candidate = entries.get(key, ())
            if len(candidate) == 1:
                match_id = next(iter(candidate))
                if not game['tickerIds'] or match_id in game['tickerIds']:
                    game['tickerIds'] = [match_id]
            if len(game['tickerIds']) != 1:
                continue
            match_id = game['tickerIds'][0]
            state = feed['matchStates'].get(match_id)
            if not state or state.get('matchUuid') != match_id:
                continue
            events = [event['timestamp'] for event in state.get('eventHistory', [])
                      if type(event.get('timestamp')) is int]
            if not events:
                continue
            observed = datetime.fromtimestamp(max(events) / 1000, timezone.utc).isoformat()
            if state.get('started') and not game['result'] and (
                not game.get('liveChecked') or datetime.fromisoformat(observed) >= datetime.fromisoformat(game['liveChecked'])
            ) and (state.get('finished') or game.get('liveStatus') != 'SAMS meldete Spielende'):
                game['liveStatus'] = 'SAMS meldete ' + ('Spielende' if state.get('finished') else 'Spielbeginn')
                game['liveChecked'] = observed
            field = extract_lineup(state, stamp)
            previous = game.get('lineup', {})
            if field and (field['finished'] or not previous.get('finished')) and (
                field['finished'] and not previous.get('finished')
                or not previous.get('at')
                or datetime.fromisoformat(field['at']) >= datetime.fromisoformat(previous['at'])
            ):
                game['lineup'] = field
                matches += 1
    print(f'Public VBL ticker: {matches} confirmed lineups')


def confirmed_squads(state):
    """Use the latest confirmed squad per team and reported substitutions."""
    history = state.get('eventHistory', [])
    squads = {}
    substitutions = {}
    for event in sorted(history, key=lambda event: event.get('timestamp') or 0, reverse=True):
        team = event.get('teamCode')
        if event.get('type') == 'CONFIRM_TEAMSQUAD' and event.get('teamSquad', {}).get('players'):
            squads.setdefault(team, event['teamSquad'])
        if event.get('type') == 'SUBSTITUTION':
            substitutions.setdefault(team, []).append(event)

    result = []
    for side in ('team1', 'team2'):
        squad = squads.get(side, {})
        players = {
            person['uuid']: dict(
                name=' '.join(filter(None, (person.get('firstName'), person.get('lastName')))),
                number=person.get('jerseyNumber'), libero=person.get('position') == 'LIBERO',
                captain=person['uuid'] == (squad.get('captain') or {}).get('uuid'),
            ) for person in squad.get('players', [])
        }
        swaps = [
            dict(id=event['uuid'], at=event['timestamp'],
                 incoming=players[event['playerInUuid']], outgoing=players[event['playerOutUuid']])
            for event in substitutions.get(side, [])
            if event.get('uuid') and isinstance(event.get('timestamp'), int)
            and event.get('playerInUuid') in players and event.get('playerOutUuid') in players
        ][:12]
        staff = [' '.join(filter(None, (p.get('firstName'), p.get('lastName'))))
                 for p in squad.get('officials', []) if p.get('function', '').startswith('TRAINER')]
        result.append((players, swaps, staff))
    return result


def extract_lineup(state, stamp):
    lineups = state.get('teamLineups', {})
    history = state.get('eventHistory', [])
    start = max((event.get('timestamp', 0) for event in history
                 if event.get('type') in ('START_MATCH', 'START_SET')), default=None)
    teams = []
    for side, (players, swaps, staff) in zip(('team1', 'team2'), confirmed_squads(state)):
        on_court = lineups.get(side, {}).get('playerUuids', [])
        if len(on_court) != 6 or len(set(on_court)) != 6 or not set(on_court) <= players.keys():
            return None
        timeouts = sum(event.get('type') == 'START_TIMEOUT' and event.get('teamCode') == side
                       and event.get('timestamp', 0) >= start for event in history) if start is not None else None
        teams.append(dict(court=[dict(players[uuid], server=index == 0 and state.get('serving') == side
                                      and not state.get('finished')) for index, uuid in enumerate(on_court)],
                          bench=[players[uuid] for uuid in players if uuid not in on_court], swaps=swaps[:3],
                          timeouts=timeouts if timeouts in (0, 1, 2) else None, staff=staff))
    events = [event['timestamp'] for event in state.get('eventHistory', []) if isinstance(event.get('timestamp'), int)]
    at = datetime.fromtimestamp(max(events) / 1000, timezone.utc).isoformat() if events else stamp
    def score_pair(value):
        if value and all(isinstance(value.get(side), int) for side in ('team1', 'team2')):
            return [value['team1'], value['team2']]
        return None

    sets = state.get('matchSets') or []
    return dict(teams=teams, at=at, finished=bool(state.get('finished')),
                sets=score_pair(state.get('setPoints')), setNumber=sets[-1].get('setNumber') if sets else None,
                points=score_pair(sets[-1].get('setScore')) if sets else None)


def browser_feed():
    import asyncio
    from playwright.async_api import Error as BrowserError, async_playwright

    async def read_ticker():
        async with async_playwright() as playwright:
            browser = await playwright.chromium.launch()
            page = await browser.new_page()
            try:
                async with page.expect_response('https://backend.sams-ticker.de/live/indoor/tickers/vbl',
                                                timeout=20000) as response:
                    await page.goto('https://www.vbl-ticker.de/', wait_until='domcontentloaded', timeout=15000)
                result = await response.value
                if not result.ok:
                    raise OSError(f'Official VBL ticker returned HTTP {result.status}')
                return await result.json()
            finally:
                await browser.close()

    try:
        return asyncio.run(read_ticker())
    except BrowserError as error:
        raise OSError(f'Official ticker could not be loaded: {error}') from error


def update_snapshot(previous, stamp, ticker=None):
    """Update confirmed league data independently from the public ticker."""
    leagues = deepcopy(previous)
    unavailable = {}
    for division in DIVISIONS:
        old = previous.get(division, {})
        try:
            leagues[division] = collect(division, old, stamp)
        except (URLError, TimeoutError) as error:
            if isinstance(error, HTTPError) and error.code not in (403, 429) and not 500 <= error.code < 600:
                raise
            if not (old.get('fetched') and old.get('season') and old.get('teams') and old.get('games')):
                raise RuntimeError(f'{division}: official source unavailable and no saved league snapshot') from error
            reason = f'HTTP {error.code}' if isinstance(error, HTTPError) else 'Netzwerkfehler'
            previous_outage = old.get('sourceOutage') or {}
            since = previous_outage.get('since') or stamp
            leagues[division]['sourceOutage'] = {'since': since, 'reason': reason}
            unavailable[division] = reason
            status = '::warning::' if previous_outage != leagues[division]['sourceOutage'] else ''
            print(f'{status}{division}: official league source unavailable ({reason}); kept {old["fetched"]}')
        else:
            print(f'{division}: official league snapshot refreshed')
    refreshed = {key: league for key, league in leagues.items() if key not in unavailable}
    if refreshed:
        add_points(refreshed, previous)
        archives = {key: deepcopy(league) if key in unavailable else league for key, league in leagues.items()}
        add_archive(archives, previous, stamp)
        refresh_careers(refreshed, stamp, tree, ORIGIN)
    if ticker:
        try:
            feed = ticker()
        except (OSError, ValueError) as error:
            print(f'Official ticker unavailable: {error}')
        else:
            apply_ticker(leagues, feed, stamp)
    ids = [uuid for league in leagues.values() for g in league['games'] for uuid in g['tickerIds']]
    if len(ids) != len(set(ids)):
        raise SystemExit('Ambiguous ticker mapping, snapshot unchanged')
    return leagues, unavailable


def main():
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument('--ticker', action='store_true', help='Observe the public feed in the official VBL browser page')
    parser.add_argument('--ticker-capture', type=Path, help='Replay a captured official browser response for verification')
    parser.add_argument('--output', type=Path, help='Use a separate working snapshot file')
    args = parser.parse_args()
    path = args.output or Path(__file__).resolve().parents[1] / 'league-data.json'
    previous = json.loads(path.read_text(encoding='utf-8')).get('leagues', {})
    stamp = datetime.now(timezone.utc).isoformat(timespec='seconds')
    ticker = None
    if args.ticker_capture:
        feed = json.loads(args.ticker_capture.read_text())
        ticker = lambda: feed
    elif args.ticker:
        ticker = browser_feed
    leagues, unavailable = update_snapshot(previous, stamp, ticker)
    if summary := os.getenv('GITHUB_STEP_SUMMARY'):
        with Path(summary).open('a', encoding='utf-8') as target:
            for division, league in sorted(leagues.items()):
                status = unavailable.get(division, 'Offiziell aktualisiert')
                target.write(f'- **{division}** · {status} · bestätigter Ligastand {league["fetched"]}\n')
    if leagues != previous:
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(dict(version=2, leagues=leagues), ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        temporary.replace(path)


if __name__ == '__main__':
    main()
