"""Read higher-division registrations from public VBL player profiles."""
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from urllib.parse import urljoin

FIRST = re.compile(r'\b1\.\s*(?:Volleyball\s*)?Bundesliga\b', re.I)
PRO = re.compile(r'\b2\.\s*(?:Volleyball\s*)?(?:Bundesliga(?:\s+Frauen)?|Liga)\s+Pro\b', re.I)


def division_level(label):
    if FIRST.search(label):
        return 1
    if PRO.search(label):
        return 2
    return None


def profile_links(page, name, origin):
    if name not in page.xpath('//*[@data-team-name]/@data-team-name'):
        raise ValueError(f'Unexpected team profile for {name}')
    players = {}
    for link in page.xpath('//table[.//th[normalize-space(.)="Size"]]//tr[@data-ri]/td[1]/a[contains(@href,"teamMemberDetails.xhtml")]'):
        name = ' '.join(reversed(' '.join(link.text_content().split()).split(', ', 1)))
        if name:
            players[urljoin(origin, link.get('href'))] = name
    if not players:
        raise ValueError('No verified roster links')
    return players


def higher_stations(page, player, url, level):
    stations = []
    for row in page.xpath('//table[.//th[normalize-space(.)="Match round"]]//tr[td]'):
        cells = [' '.join(cell.text_content().split()) for cell in row.xpath('./td')]
        if len(cells) != 5 or not re.fullmatch(r'\d{4}/\d{2}', cells[0]):
            continue
        season, competition, team, start, _ = cells
        division = division_level(competition)
        if division is None or division >= level:
            continue
        try:
            since = datetime.strptime(start, '%b %d, %Y').date().isoformat()
        except ValueError:
            continue
        stations.append(dict(player=player, season=season, competition=competition.rstrip(' ♀♂'),
                             team=team, since=since, url=url))
    return stations


def refresh_careers(leagues, stamp, load_page, origin):
    """Reuse recent results. Failed profiles leave the team eligible for the next run."""
    checked = datetime.fromisoformat(stamp)
    with ThreadPoolExecutor(max_workers=8) as pool:
        roster_jobs = {}
        for key, league in leagues.items():
            level = 1 if key.endswith('-1') else 2 if key.startswith('maenner-') or key == 'pro' else 3
            if level == 1:
                continue
            for team in league['teams'].values():
                if not team.get('source'):
                    continue
                last = team.get('careerChecked')
                if last and checked - datetime.fromisoformat(last) < timedelta(days=7):
                    continue
                roster_jobs[pool.submit(load_page, team['source'])] = (team, level)
        pending = {}
        for request in as_completed(roster_jobs):
            team, level = roster_jobs[request]
            try:
                players = profile_links(request.result(), team['name'], origin)
                pending_players = [(pool.submit(load_page, url), url, name) for url, name in players.items()]
                pending[team['source']] = (team, level, pending_players)
            except (OSError, ValueError) as error:
                print(f'VBL Karriere {team["name"]}: {error}')
        for team, level, requests in pending.values():
            stations = []
            available = 0
            for request, url, name in requests:
                try:
                    stations.extend(higher_stations(request.result(), name, url, level))
                    available += 1
                except (OSError, ValueError) as error:
                    print(f'VBL Karriere {name}: {error}')
            if available == len(requests) or not team.get('careerStations'):
                team['careerStations'] = sorted(stations, key=lambda item: (-int(item['season'][:4]), item['player'], item['team']))
                team['careerCoverage'] = [available, len(requests)]
            if available == len(requests):
                team['careerChecked'] = stamp
