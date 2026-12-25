"""Browser checks against the generated snapshot, without SAMS connectivity."""
import argparse
import functools
import http.server
import json
import re
import socket
from datetime import datetime, timedelta
from pathlib import Path
from threading import Event, Thread
from zoneinfo import ZoneInfo

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FREISEN = '620ad730-62b1-4037-a777-732874ef9023'
BONN = '41bdd8e5-f151-4307-bd2f-ec09522bde59'
STUTTGART = '5be0d945-4378-44d9-a39b-cbd7d7447bc1'
FREISEN_STUTTGART = 'b4f1b01c-f015-4d2e-8a20-2eaaa0f06ec3'
UNREACHABLE = Event()


class TestServerHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if UNREACHABLE.is_set():
            self.connection.shutdown(socket.SHUT_RDWR)
            self.close_connection = True
        else:
            super().do_GET()


def open_match(page, uuid):
    if page.locator('#changeGame').is_visible():
        page.locator('#changeGame').click()
    if not page.locator('#startInput').is_visible():
        page.get_by_text('Mit Spiel-ID oder Link öffnen', exact=True).click()
    page.locator('#startInput').fill(f'https://www.vbl-ticker.de/detail/{uuid}')
    page.locator('#startForm button').click()


def check_bench_crop(browser, url):
    data = json.loads((ROOT / 'league-data.json').read_text())
    league = data['leagues']['sued']
    game = next(game for game in league['games'] if game['id'] == '781913345')
    uuid = game['tickerIds'][0]
    game.update(result=None, lineup=None, setScores=[], liveStatus=None)
    now = datetime(2026, 12, 19, 19, tzinfo=ZoneInfo('Europe/Berlin'))
    for width, height in [(1440, 900), (1180, 820), (390, 844)]:
        for home_count, away_count in [(6, 6), (8, 6), (8, 8)]:
            check_crop_case(browser, url, data, game, now, width, height, home_count, away_count)


def check_crop_case(browser, url, data, game, now, width, height, home_count, away_count):
    uuid = game['tickerIds'][0]
    home_height, away_height = [93 * ((count + 5) // 6) for count in (home_count, away_count)]
    court_top = 432 + home_height + 21
    def players(count, start):
        return [dict(number=i, name=f'Spielerin {i}') for i in range(start, start + count)]
    checked = (now - timedelta(minutes=1)).isoformat()
    entry = dict(gameId=game['id'], checked=checked, started=True, finished=False,
                 lineup=dict(at=checked, teams=[dict(court=players(6, 1), bench=players(count, 7))
                                                for count in (home_count, away_count)], finished=False),
                 score=dict(at=checked, sets=[1, 0], points=[24, 20], setNumber=1, setScores=[[24, 20]]))
    # Recreate the official field and bench bounds, including individual seats.
    def bench(id, top, count):
        seats = ''.join(f'<span style="left:{i % 6 * 58}px;top:{i // 6 * 93}px">{i + 1}</span>'
                        for i in range(count))
        return f'<div id="{id}" class="part" style="top:{top}px">{seats}</div>'
    ticker = f"""<style>body{{margin:0}}.part{{position:absolute;left:36px;width:345px}}
        .part span{{position:absolute;width:55px;height:93px}}
        #court{{height:562px;box-shadow:inset 0 0 0 2px black}}</style>
        {bench('home', 432, home_count)}
        <div id="court" class="part" style="top:{court_top}px"></div>
        {bench('away', court_top + 562, away_count)}
        <div id="score" style="position:absolute;top:265px">24:20 | Satz 1</div>
        <script>window.nextSet = () => {{
          for (const part of document.querySelectorAll('.part')) {{
            part.style.top = (parseInt(part.style.top, 10) + 28) + 'px';
          }}
          document.querySelector('#score').textContent = '0:0 | Satz 2';
        }};</script>"""
    context = browser.new_context(viewport={'width': width, 'height': height}, service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    provider = [ticker]
    context.route(f'https://www.vbl-ticker.de/detail/{uuid}',
                  lambda route: route.fulfill(content_type='text/html; charset=utf-8', body=provider[0])
                  if provider[0] else route.abort())
    context.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    context.route('**/sued-fallback.json', lambda route: route.abort())
    context.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {uuid: entry}}))
    page = context.new_page()
    page.clock.install(time=now)
    page.goto(url)
    open_match(page, uuid)
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand live')
    frames = [page.frame_locator('#' + id) for id in ('embeddedTicker', 'homeBenchTicker', 'awayBenchTicker', 'scoreTicker')]
    windows = [page.locator('#' + id) for id in ('courtWindow', 'homeBenchWindow', 'awayBenchWindow', 'scoreViewport')]
    def check_bounds():
        for frame, window, selector in zip(frames, windows, ('#court', '#home span', '#away span', '#score')):
            crop = window.bounding_box()
            assert window.evaluate("el => { el.scrollTop = 100; return el.scrollTop === 0 }") or selector == '#score'
            for part in frame.locator(selector).all():
                box = part.bounding_box()
                assert box['x'] >= crop['x'] - 1 and box['x'] + box['width'] <= crop['x'] + crop['width'] + 1
                assert box['y'] >= crop['y'] - 1 and box['y'] + box['height'] <= crop['y'] + crop['height'] + 1

    expect(frames[1].locator('#home span')).to_have_count(home_count)
    expect(frames[2].locator('#away span')).to_have_count(away_count)
    expect(frames[3].locator('#score')).to_contain_text('24:20')
    check_bounds()
    viewport = page.locator('#tickerViewport').bounding_box()
    court = windows[0].bounding_box()
    row = page.locator('#tickerBenches').bounding_box()
    bench_scale = min(1, (viewport['width'] - 8) / 760)
    assert abs(row['height'] - max(home_height, away_height) * bench_scale) < 1
    assert abs(windows[1].bounding_box()['height'] - home_height * bench_scale) < 1
    assert abs(windows[2].bounding_box()['height'] - away_height * bench_scale) < 1
    expected = min(viewport['width'], (viewport['height'] - row['height'] - 8) * 380 / 562)
    assert abs(expected - court['width']) < 1
    print(f'{width}x{height} {home_count}/{away_count}: court crop {court["width"]:.1f}px, '
          f'field lines {frames[0].locator("#court").bounding_box()["width"]:.1f}px, '
          f'column {viewport["width"]:.1f}px, bank row {row["height"]:.1f}px')
    for frame in frames:
        frame.locator('body').evaluate('() => window.nextSet()')
    entry['checked'] = now.isoformat()
    entry['score'].update(at=now.isoformat(), setNumber=2, points=[0, 0], setScores=[[24, 20], [0, 0]])
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#confirmedScore')).to_contain_text('Satz 2 0:0')
    check_bounds()
    if home_count == away_count == 8:
        page.locator('#notes').fill('Notiz bleibt bei der Wiederverbindung')
        page.evaluate('window.samePage = true')
        # The network remains online, only the external document goes away.
        provider[0] = None
        page.locator('#embeddedTicker').dispatch_event('error')
        expect(page.locator('#savedLineup')).to_be_visible()
        expect(page.locator('#scoreFinal')).to_have_text('0:0')
        assert page.evaluate('navigator.onLine')
        # The same official URL comes back already showing the second set.
        provider[0] = ticker.replace('24:20 | Satz 1', '1:0 | Satz 2').replace(
            '</script>', 'window.nextSet(); document.querySelector("#score").textContent = "1:0 | Satz 2";</script>')
        page.clock.fast_forward(5001)
        expect(frames[3].locator('#score')).to_contain_text('1:0 | Satz 2')
        expect(frames[1].locator('#home span')).to_have_count(8)
        expect(frames[2].locator('#away span')).to_have_count(8)
        check_bounds()
        assert page.evaluate('window.samePage')
        expect(page.locator('#notes')).to_have_value('Notiz bleibt bei der Wiederverbindung')
        print(f'{width}x{height}: original field, both benches and set 2 score recovered after 5 simulated seconds')
    page.clock.set_fixed_time(now + timedelta(minutes=45))
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#scoreHeading')).to_have_text('Nicht live bestätigt')
    expect(frames[3].locator('#score')).to_contain_text('Satz 2')
    expect(page.locator('#tickerBenches')).to_be_hidden()
    context.set_offline(True)
    expect(page.locator('#tickerViewport')).to_be_hidden()
    expect(page.locator('.savedHalf .savedPlayers span')).to_have_count(12)
    expect(page.locator('.savedBench .savedPlayers span')).to_have_count(home_count + away_count)
    expect(page.locator('#scoreFinal')).to_have_text('0:0')
    context.close()


def check_today_fixture(browser, url):
    data = json.loads((ROOT / 'league-data.json').read_text())
    game = next(game for game in data['leagues']['sued']['games'] if game['id'] == '781913345')
    game.update(result=None, lineup=None, setScores=[], liveStatus=None)
    uuid = game['tickerIds'][0]
    entry = {}
    berlin = ZoneInfo('Europe/Berlin')
    context = browser.new_context(service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    context.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    context.route('**/sued-fallback.json', lambda route: route.abort())
    context.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': entry}))
    page = context.new_page()
    today = page.locator('#todayFixtureLinks button')
    for day, hour, minute, status in [(19, 17, 0, 'scheduled'), (19, 18, 30, 'live'),
                                      (19, 20, 0, 'ended'), (20, 0, 5, 'live'),
                                      (20, 0, 8, 'ended')]:
        now = datetime(2026, 12, day, hour, minute, tzinfo=berlin)
        if day == 20 and status == 'live':
            # Alternative match trajectory: it did not end at 20:00.
            page.evaluate("localStorage.removeItem('sge-confirmed-v1-781913345')")
        entry.clear()
        if status != 'scheduled':
            entry[uuid] = dict(gameId=game['id'], checked=now.isoformat(),
                               started=True, finished=status == 'ended')
        page.clock.set_fixed_time(now)
        page.goto(url, wait_until='domcontentloaded')
        expect(page.locator('#nextFixture')).to_contain_text('09.01.2027')
        archived = page.locator(f'#fixture option[value="{game["id"]}"]')
        if day == 20 and status == 'ended':
            expect(archived).to_have_count(1)
            expect(page.locator('#todayFixtures')).to_be_hidden()
        else:
            expect(today).to_contain_text('TV SUSPA Altdorf – SG Erfurt electronic')
            expect(archived).to_have_count(0)
            today.click()
            expect(page.locator('#matchInfo')).to_contain_text('Spiel 4555')
            if status == 'ended':
                expect(page.locator('#scoreFinal')).to_have_text('Ergebnis noch nicht verfügbar')
            page.locator('#changeGame').click()
    context.close()


def verify_briefing(page, league, number):
    game = next(game for game in league['games'] if game['number'] == number)
    expect(page.locator('#compareTable tbody tr')).to_have_count(8)
    for i, side in enumerate(('home', 'away')):
        team_id = game[side]
        team = league['teams'][team_id]
        fixtures = [item for item in league['games'] if team_id in (item['home'], item['away'])]
        values = [team['city'], re.compile(r'ca\. \d+ km'), team['rank'], team['points'], team['played'], team['wins'],
                  team['played'] - team['wins']]
        rows = page.locator('#compareTable tbody tr')
        for index, value in enumerate(values):
            expect(rows.nth(index).locator('td').nth(i)).to_contain_text(str(value) if isinstance(value, int) else value)
        past = sorted((item for item in fixtures if item['result'] and item['date'] < game['date']),
                      key=lambda item: item['date'], reverse=True)[:3]
        future = sorted((item for item in fixtures if item['date'] and item['date'] > game['date']),
                        key=lambda item: item['date'])[:2]
        for label, items, upcoming in [('Letzte drei Ligaspiele', past, False),
                                       ('Nächste zwei Begegnungen', future, True)]:
            row = page.locator('#facts tbody tr').filter(has=page.get_by_role('rowheader', name=label, exact=True))
            for j, item in enumerate(items):
                opponent = item['away'] if item['home'] == team_id else item['home']
                entry = row.locator('td').nth(i).locator('li').nth(j)
                expect(entry).to_contain_text(league['teams'][opponent]['name'])
                year, month, day = item['date'][:10].split('-')
                expect(entry).to_contain_text(f'{day}.{month}.{year}')
                if upcoming:
                    expect(entry).to_contain_text(item['date'][11:])
                else:
                    expect(entry).not_to_contain_text(item['date'][11:])
                    score = item['result'] if item['home'] == team_id else item['result'][::-1]
                    expect(entry).to_contain_text(':'.join(map(str, score)))
        for coach in team['coaches']:
            if re.search(r'\((?:Co-)?Trainer\)$', coach):
                expect(rows.last.locator('td').nth(i)).to_contain_text(coach)
        expect(rows.last.locator('td').nth(i)).not_to_contain_text('Scout')


def check(browser, url, snapshot):
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, has_touch=True)
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.goto(url)
    expect(page.locator('#dashboard')).to_be_hidden()
    page.get_by_text('Alle Bundesliga-Spiele', exact=True).click()
    expect(page.locator('#league option')).to_have_count(len(snapshot['leagues']) + 1)
    for key, league in snapshot['leagues'].items():
        page.locator('#league').select_option(key)
        game = next(game for game in league['games'] if game['result'])
        assert page.locator('#leagueFixture option').count() == len(league['games']) + 1
        page.locator('#leagueFixture').select_option(game['id'])
        page.locator('#openLeagueFixture').click()
        expect(page.locator('#matchInfo')).to_contain_text(league['name'])
        expect(page.locator('#matchInfo')).to_contain_text(f"Spiel {game['number']}")
        expect(page.locator('#compareTable tbody tr')).to_have_count(8)
        expect(page.locator('#facts')).to_contain_text('Erster Zweitliga-Aufstieg oder Einstieg')
        expect(page.locator('#facts')).not_to_contain_text('Höherklassige VBL-Kaderstationen')
        page.locator('#changeGame').click()
    page.locator('#league').select_option('sued')
    groups = page.locator('#leagueFixture optgroup')
    expect(groups.first).to_be_attached()
    now = page.evaluate("""new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeStyle: 'short',
        timeZone: 'Europe/Berlin' }).format(new Date()).replace(' ', 'T')""")
    games = snapshot['leagues']['sued']['games']
    dates = {game['id']: game['date'] for game in games}
    expected = [
        ('Künftige Termine', sorted(game['date'] for game in games
                                    if game['date'] and not game['result'] and game['date'] >= now)),
        ('Vergangene Termine', sorted((game['date'] for game in games
                                     if game['date'] and (game['result'] or game['date'] < now)), reverse=True)),
        ('Termin offen', [None for date in dates.values() if not date]),
    ]
    expected = [(label, values) for label, values in expected if values]
    assert groups.count() == len(expected)
    for index, (label, values) in enumerate(expected):
        group = groups.nth(index)
        assert group.get_attribute('label') == label
        assert [dates[value] for value in group.locator('option').evaluate_all('(options) => options.map(o => o.value)')] == values
    page.get_by_text('Mit Spiel-ID oder Link öffnen', exact=True).click()
    for stream_url, number in [('https://youtu.be/TWeuNpsaL7s', '4175'),
                               ('https://www.youtube.com/live/_5rl0EwCoak', '4646')]:
        page.locator('#startInput').fill(stream_url)
        page.locator('#startForm button').click()
        expect(page.locator('#matchInfo')).to_contain_text(f'Spiel {number}')
        expect(page.locator('#streamLink')).to_have_attribute('href', re.compile(r'^https://www\.youtube\.com/watch'))
        page.locator('#changeGame').click()
    open_match(page, FREISEN)
    expect(page.locator('#matchTitle')).to_have_text('SG Erfurt electronic – SSC Freisen')
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4543')
    expect(page.locator('#audience')).to_have_count(0)
    expect(page.locator('#matchInfo')).to_contain_text('3:1')
    verify_briefing(page, snapshot['leagues']['sued'], '4543')
    expect(page.locator('#compareTable h3')).to_have_text('Tabelle und Saisonbilanz')
    expect(page.locator('#facts h3')).to_have_text('Spielplan und Gesprächsstoff')
    roster = page.locator('.ticker #rosterPanel')
    expect(roster).to_be_visible()
    expect(page.locator('.fieldPanel #matchRosters')).to_have_count(0)
    assert roster.bounding_box()['y'] < page.locator('#compareTable').bounding_box()['y']
    if FREISEN not in json.loads((ROOT / 'match-squads.json').read_text())['matches']:
        expect(page.locator('#homeBench')).to_contain_text('Kader noch nicht gemeldet')
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#scoreViewport')).to_be_hidden()
    assert page.locator('#scoreCard').bounding_box()['y'] < roster.bounding_box()['y']
    assert roster.bounding_box()['y'] < page.locator('#matchTitle').bounding_box()['y']
    expect(page.locator('#compareTable [data-trainerteam]')).not_to_contain_text('Scout')
    expect(page.locator('#tickerViewport')).to_be_hidden()
    expect(page.locator('#savedLineup')).to_be_visible()
    page.locator('#fieldOnly').click()
    expect(page.locator('#fieldOnly')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.ticker')).to_be_hidden()
    page.reload()
    expect(page.locator('#fieldOnly')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('#savedLineup')).to_be_visible()
    page.locator('#fieldOnly').click()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4543')
    expect(page.locator('#compareTable tbody tr')).to_have_count(8)
    expect(page.locator('#substitutionNotice, #confirmedSwaps')).to_have_count(0)
    expect(page.locator('#facts')).to_contain_text('MVP-Spitze')
    expect(page.get_by_role('row', name=re.compile('MVP-Spitze')).locator('li')).to_have_count(0)
    expect(page.get_by_role('rowheader', name='Belegte Einsätze in höheren Ligen')).to_have_count(0)
    for name in ('Verein', 'Heimbilanz', 'Auswärtsbilanz', 'Siegquote', 'Größte im veröffentlichten Kader'):
        expect(page.get_by_role('rowheader', name=name, exact=True)).to_have_count(0)
    expect(page.locator('#facts')).to_contain_text('Zweitliga-Abschlussplätze')
    expect(page.locator('#venue')).to_contain_text('Pierre de Coubertin')
    page.locator('#notes').fill('Freisen-Notiz')
    open_match(page, BONN)
    expect(page.locator('#matchTitle')).to_have_text('USC Münster II – SSF Bonn')
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    page.reload()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    expect(page.locator('#start')).to_be_hidden()
    verify_briefing(page, snapshot['leagues']['nord'], '4043')
    expect(page.locator('#notes')).to_have_value('')
    page.locator('#notes').fill('Bonn-Notiz')
    open_match(page, STUTTGART)
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4646')
    expect(page.get_by_role('link', name='Dyn-Stream auf YouTube öffnen ↗')).to_have_attribute('href', 'https://www.youtube.com/watch?v=_5rl0EwCoak')
    for text in ['Erster Zweitliga-Aufstieg oder Einstieg', '2026/27 · Erster Aufstieg',
                 '2023/24 · Erste Zweitligasaison']:
        expect(page.locator('#facts')).to_contain_text(text)
    verify_briefing(page, snapshot['leagues']['sued'], '4646')
    expect(page.locator('#matchTitle')).to_have_text('SG Erfurt electronic – Sparda BSP Stuttgart')
    page.locator('#changeGame').click()
    if not page.locator('#league').is_visible():
        page.get_by_text('Alle Bundesliga-Spiele', exact=True).click()
    page.locator('#league').select_option('maenner-nord')
    frankfurt = next(game for game in snapshot['leagues']['maenner-nord']['games'] if game['number'] == '5140')
    page.locator('#leagueFixture').select_option(frankfurt['id'])
    page.locator('#openLeagueFixture').click()
    page.reload()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 5140')
    pro = next(game for game in snapshot['leagues']['pro']['games'] if game['tickerIds'])
    open_match(page, pro['tickerIds'][0])
    expect(page.locator('#matchInfo')).to_contain_text('Sparda 2. Liga Pro')
    open_match(page, '00000000-0000-0000-0000-000000000000')
    expect(page.locator('#startError')).to_contain_text('keine eindeutige Begegnung')
    expect(page.locator('#dashboard')).to_be_hidden()
    open_match(page, FREISEN)
    expect(page.locator('#notes')).to_have_value('Freisen-Notiz')
    assert page.locator('.fieldPanel').evaluate('(panel) => getComputedStyle(panel).overflowY') == 'clip'
    assert page.locator('.ticker').evaluate('(p) => p.scrollHeight > p.clientHeight')
    page.evaluate('navigator.serviceWorker.ready')
    page.reload()
    page.wait_for_function('navigator.serviceWorker.controller !== null')
    if browser.browser_type.name == 'webkit':
        # Playwright WebKit's offline option fails navigation before the service
        # worker runs on Linux. Drop origin connections to exercise the cached shell.
        UNREACHABLE.set()
        try:
            page.goto(url + '?source-unreachable')
            open_match(page, BONN)
            expect(page.locator('#notes')).to_have_value('Bonn-Notiz')
            expect(page.locator('#matchTitle')).to_have_text('USC Münster II – SSF Bonn')
        finally:
            UNREACHABLE.clear()
    else:
        context.set_offline(True)
        page.reload()
        expect(page.locator('#matchTitle')).to_have_text('SG Erfurt electronic – SSC Freisen')
        open_match(page, BONN)
        expect(page.locator('#notes')).to_have_value('Bonn-Notiz')
        expect(page.locator('#matchTitle')).to_have_text('USC Münster II – SSF Bonn')
        context.set_offline(False)
    old = json.loads(json.dumps(snapshot))
    old['leagues']['sued']['fetched'] = '2000-01-01T10:00:00Z'
    old['leagues']['sued']['teams'][next(iter(old['leagues']['sued']['teams']))]['name'] = 'Veraltetes Team'
    page.route('**/league-data.json?*', lambda route: route.fulfill(json=old))
    page.locator('#refresh').click()
    open_match(page, FREISEN)
    expect(page.locator('#dataStatus')).not_to_contain_text('2000')
    context.close()


def check_matchday_squad(browser, url, snapshot):
    data = json.loads(json.dumps(snapshot))
    game = next(game for game in data['leagues']['sued']['games'] if FREISEN in game['tickerIds'])
    lineup = game.pop('lineup')
    game.update(result=None, setScores=[], liveStatus=None)
    now = datetime.fromisoformat(game['date']).replace(tzinfo=ZoneInfo('Europe/Berlin')) + timedelta(minutes=45)
    teams = [dict(players=team['court'] + team['bench'], swaps=[]) for team in lineup['teams']]
    checked = (now - timedelta(minutes=1)).isoformat()
    entry = dict(gameId=game['id'], checked=checked, started=True, finished=False, teams=teams,
                 score=dict(at=checked, finished=False, sets=[1, 0], points=[14, 12], setNumber=2))
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, has_touch=True)
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.clock.install(time=now)
    page.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    page.route('**/sued-fallback.json', lambda route: route.abort())
    page.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {FREISEN: entry}}))
    page.goto(url)
    open_match(page, FREISEN)
    expect(page.locator('#embeddedTicker')).to_be_visible()
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand live')
    expect(page.locator('#scoreViewport')).to_be_visible()
    expect(page.locator('#confirmedScore')).to_contain_text('Letzter bestätigter Stand · Sätze 1:0 · Satz 2 14:12')
    expect(page.locator('#rosterSource')).to_contain_text('Letzter bestätigter Stand')
    expect(page.locator('#homeBench')).to_contain_text('Christel Fröhlich')
    roster = page.get_by_role('region', name='Spieltagskader')
    expect(roster.get_by_role('group')).to_have_count(2)
    expect(page.locator('#scoreCard + #rosterPanel')).to_be_visible()
    expect(roster.get_by_role('link', name='Offizieller Ticker')).to_have_attribute(
        'href', f'https://www.vbl-ticker.de/detail/{FREISEN}')
    original = lineup['teams'][0]
    outgoing, incoming = original['court'][0], original['bench'][0]
    swap = dict(id='confirmed-test-swap', at=int((now - timedelta(seconds=30)).timestamp() * 1000),
                outgoing=outgoing, incoming=incoming)
    teams[0]['swaps'] = [swap]
    entry['checked'] = now.isoformat()
    entry['lineup'] = dict(lineup, finished=False, at=entry['checked'], setNumber=2,
                          teams=[dict(original, court=[incoming, *original['court'][1:]],
                                      bench=[outgoing, *original['bench']]), lineup['teams'][1]])
    page.locator('#refresh').click()
    expect(page.locator('#scoreViewport')).to_be_visible()
    expect(page.locator('#embeddedTicker')).to_be_visible()
    expect(page.locator('#scoreViewport')).to_be_visible()
    expect(page.locator('#substitutionNotice, #confirmedSwaps')).to_have_count(0)
    crop = page.locator('#courtWindow').bounding_box()
    outer = page.locator('#tickerViewport').bounding_box()
    assert crop['width'] <= outer['width'] + 1
    assert page.locator('#embeddedTicker').evaluate('''node => {
      const matrix = new DOMMatrix(getComputedStyle(node).transform);
      return Math.abs(matrix.a - matrix.d) < 0.001;
    }''')
    assert crop['height'] <= outer['height'] + 1
    entry['checked'] = (now + timedelta(seconds=30)).isoformat()
    teams[0]['players'].append(dict(name='Nachgemeldete Testspielerin', number=99))
    page.clock.fast_forward(61_000)
    expect(page.locator('#homeBench')).to_contain_text('Nachgemeldete Testspielerin')
    expect(page.locator('#awayBench')).not_to_contain_text('Nachgemeldete Testspielerin')
    open_match(page, BONN)
    expect(page.locator('#homeBench')).not_to_contain_text('Christel Fröhlich')
    expect(page.locator('#homeBench')).not_to_contain_text('Nachgemeldete Testspielerin')
    context.close()


def check_final_and_outage(browser, url, snapshot):
    match_id = '38efaf20-3f24-40ca-9388-d1b562e0495b'
    data = json.loads(json.dumps(snapshot))
    league = data['leagues']['sued']
    game = next(game for game in league['games'] if match_id in game['tickerIds'])
    result, rows, lineup = game['result'], game['setScores'], game.pop('lineup')
    assert result == [3, 1]
    stale = datetime.fromisoformat('2026-12-12T18:35:00+00:00')
    game.update(result=None, setScores=[], liveStatus='SAMS meldete Spielbeginn', liveChecked=stale.isoformat())
    payload = {}
    outage = [False]
    context = browser.new_context(viewport={'width': 1024, 'height': 768}, has_touch=True, service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    page.route('**/sued-fallback.json', lambda route: route.abort())
    page.route('**/match-squads.json?*', lambda route: route.abort() if outage[0] else route.fulfill(json={'matches': payload}))
    page.goto(url)
    outage[0] = True
    open_match(page, match_id)
    expect(page.locator('#matchInfo')).to_contain_text('SAMS meldete Spielbeginn')
    expect(page.locator('#scoreHeading')).to_have_text('Nicht live bestätigt')
    expect(page.locator('#rosterSource')).to_contain_text('noch kein bestätigter Spieltagskader')
    page.locator('#embeddedTicker').dispatch_event('error')
    expect(page.locator('#fieldSource')).to_contain_text('keine bestätigte Aufstellung')
    expect(page.locator('#confirmedScore')).to_contain_text('noch keine bestätigten Satzstände')
    expect(page.locator('#compareTable table')).to_be_visible()
    expect(page.locator('#facts table')).to_be_visible()
    outage[0] = False
    payload[match_id] = dict(gameId=game['id'], finished=True, checked=lineup['at'], teams=[])
    page.locator('#refresh').click()
    expect(page.locator('#matchInfo')).to_contain_text('Beendet – Ergebnis noch nicht verfügbar')
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
    expect(page.locator('#scoreFinal')).to_have_text('Ergebnis noch nicht verfügbar')
    payload[match_id].update(
        checked=(datetime.fromisoformat(lineup['at']) + timedelta(seconds=1)).isoformat(),
        lineup=lineup, score=dict(at=lineup['at'], finished=True, sets=result, setScores=rows),
        teams=[dict(players=team['court']+team['bench'], swaps=team['swaps']) for team in lineup['teams']])
    page.locator('#refresh').click()
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    page.locator('#notes').fill('Notiz bleibt beim SAMS-Ausfall')
    outage[0] = True
    page.reload()
    expect(page.locator('#savedLineup')).to_be_visible()
    expect(page.locator('#fieldSource')).to_contain_text('Letzte bestätigte Aufstellung')
    assert page.locator('#savedLineup').evaluate('el => el.scrollHeight <= el.clientHeight + 1')
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#rosterSource')).to_contain_text('SAMS Score')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    expect(page.locator('#compareTable table')).to_be_visible()
    expect(page.locator('#notes')).to_have_value('Notiz bleibt beim SAMS-Ausfall')
    open_match(page, BONN)
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    expect(page.locator('#finalSetRows')).not_to_contain_text('Satz 4 26:24')
    open_match(page, match_id)
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    context.close()


def check_altdorf_finished(browser, url, snapshot):
    data = json.loads(json.dumps(snapshot))
    game = next(game for game in data['leagues']['sued']['games'] if game['id'] == '781913345')
    game.update(result=[1, 3], setScores=[[16, 25], [23, 25], [25, 15], [20, 25]],
                liveStatus='SAMS meldete Spielbeginn', liveChecked='2026-12-19T17:05:00Z')
    with browser.new_context(service_workers='block') as context:
        context.route('https://**/*', lambda route: route.abort())
        context.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
        context.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {}}))
        context.route('**/sued-fallback.json', lambda route: route.abort())
        page = context.new_page()
        page.clock.set_fixed_time(datetime(2026, 12, 19, 21, tzinfo=ZoneInfo('Europe/Berlin')))
        page.goto(url + '?begegnung=781913345')
        expect(page.locator('#matchInfo')).to_contain_text('Spiel 4555')
        expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
        expect(page.locator('#scoreFinal')).to_have_text('1:3')
        expect(page.locator('#finalSetRows li')).to_have_count(4)
        expect(page.locator('#scoreViewport')).to_be_hidden()



def check_package(browser, url, snapshot):
    data = json.loads(json.dumps(snapshot))
    league = data['leagues']['sued']
    altdorf = next(game for game in league['games'] if game['id'] == '781913345')
    # This scenario runs before kickoff even when the real snapshot already includes the result.
    altdorf.update(result=None, setScores=[])
    for field in ('liveStatus', 'liveChecked', 'lineup', 'resultFallback'):
        altdorf.pop(field, None)
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, has_touch=True, service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    announced_video = 'https://www.youtube.com/watch?v=' + json.loads((ROOT / 'stream-data.json').read_text())['matches'][altdorf['id']]['videoAnnouncement']['id']
    context.route(announced_video, lambda route: route.fulfill(body='Angekündigtes YouTube-Ziel simuliert'))
    wrong_overview_requests = []
    unready_ticker = 'https://www.vbl-ticker.de/detail/' + altdorf['tickerIds'][0]
    def wrong_overview(route):
        wrong_overview_requests.append(route.request.url)
        route.fulfill(body='Grizzlys – Juniors Frankfurt')
    context.route(unready_ticker, wrong_overview)
    context.route('https://routing.openstreetmap.de/**', lambda route: route.fulfill(
        headers={'access-control-allow-origin': '*'},
        json={'code': 'Ok', 'routes': [{'distance': 505000, 'duration': 17100}]}))
    context.route('https://www.youtube.com/watch?v=_5rl0EwCoak',
                  lambda route: route.fulfill(body='YouTube-Ziel simuliert'))
    page = context.new_page()
    page.route('**/sued-fallback.json', lambda route: route.abort())
    page.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {}}))
    page.clock.set_fixed_time(datetime(2026, 12, 18, 19, tzinfo=ZoneInfo('Europe/Berlin')))
    page.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    page.goto(url)
    expect(page.locator('#nextFixture')).to_contain_text('TV SUSPA Altdorf – SG Erfurt electronic')
    expect(page.locator('#dashboard')).to_be_hidden()
    expect(page.locator('#fixture')).not_to_contain_text('USC Münster II')
    favorite_league = page.locator('#favoriteLeague')
    favorite = page.locator('#favoriteTeam')
    expect(favorite_league.locator('optgroup option')).to_have_count(len(snapshot['leagues']))
    expect(favorite_league).to_have_value('sued')
    expect(favorite).to_have_value('sued:781346192')
    favorite_league.select_option('nord')
    expect(favorite).to_have_value('')
    expect(favorite.locator('option')).to_have_count(len(snapshot['leagues']['nord']['teams']) + 1)
    expect(favorite).not_to_contain_text('TSV Unterhaching')
    expect(page.locator('#openNext')).to_be_disabled()
    page.reload()
    expect(favorite_league).to_have_value('nord')
    expect(favorite).to_have_value('')
    favorite_league.select_option('sued')
    favorite.select_option('sued:781345608')
    expect(page.locator('#nextFixture')).to_contain_text('TSV Unterhaching')
    for selector in ('#upcomingFixture', '#fixture'):
        names = page.locator(selector + ' option').all_text_contents()[1:]
        assert names and all('TSV Unterhaching' in name for name in names)
    expect(page.locator('#dashboard')).to_be_hidden()
    page.reload()
    expect(favorite).to_have_value('sued:781345608')
    expect(page.locator('#nextFixture')).to_contain_text('TSV Unterhaching')
    favorite.select_option('sued:781346192')
    expected = sorted((game for game in league['games']
                       if '781346192' in (game['home'], game['away']) and not game['result']
                       and game['date'] and game['date'] >= '2026-12-18T19:00'),
                      key=lambda game: game['date'])
    expect(page.locator('#upcomingFixture option')).to_have_count(len(expected) + 1)
    assert page.locator('#upcomingFixture option').evaluate_all(
        'options => options.slice(1).map(option => option.value)') == [game['id'] for game in expected]
    assert page.locator('#upcomingFixture').bounding_box()['y'] < page.locator('#fixture').bounding_box()['y']
    page.locator('#upcomingFixture').select_option(expected[1]['id'])
    expect(page.locator('#dashboard')).to_be_hidden()
    page.locator('#openUpcomingFixture').click()
    expect(page.locator('#matchInfo')).to_contain_text(f"Spiel {expected[1]['number']}")
    page.locator('#changeGame').click()
    page.locator('#openNext').click()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4555')
    expect(page.locator('#fieldSource')).to_contain_text('keine Ticker-Detailansicht bestätigt')
    expect(page.locator('#tickerViewport')).to_be_hidden()
    expect(page.locator('#scoreViewport')).to_be_hidden()
    expect(page.locator('#scoreFixture')).to_have_text('TV SUSPA Altdorf – SG Erfurt electronic')
    expect(page.locator('#scoreHeading')).to_have_text('Spielbeginn')
    expect(page.locator('#scoreFinal')).to_have_text('18:00 Uhr')
    assert not wrong_overview_requests
    expect(page.locator('#venue')).to_contain_text('Mittelschule')
    distance = page.get_by_role('row', name=re.compile('Entfernung zum Spielort'))
    expect(distance.locator('td').last).to_have_text('ca. 505 km (ca. 4 Std. 45 Min.)', timeout=15000)
    expect(page.locator('#homeBench')).to_contain_text('Kader noch nicht gemeldet')
    history = page.get_by_role('row', name=re.compile('Letzte drei Ligaspiele'))
    expect(history.locator('td').nth(0).locator('li')).to_have_count(3)
    expect(history.locator('td').nth(1).locator('li')).to_have_count(3)
    expect(page.locator('#streamLink')).to_have_attribute('href', announced_video)
    expect(page.locator('#streamStatus')).to_contain_text('Laut Streamprogramm ab 17:50 Uhr')
    page.locator('#notes').fill('Notiz Altdorf')
    with page.expect_popup() as opened:
        page.locator('#streamLink').click()
    opened.value.wait_for_url(announced_video)
    opened.value.close()
    before = page.url
    page.locator('#refresh').click()
    expect(page.locator('#notes')).to_have_value('Notiz Altdorf')
    assert page.url == before
    page.reload()
    expect(page.locator('#notes')).to_have_value('Notiz Altdorf')
    page.locator('#changeGame').click()
    page.get_by_text('Mit Spiel-ID oder Link öffnen', exact=True).click()
    page.locator('#startInput').fill('781913345')
    page.locator('#startForm button').click()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4555')
    page.locator('#changeGame').click()
    page.locator('#startInput').fill('https://youtu.be/_5rl0EwCoak')
    page.locator('#startForm button').click()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4646')
    page.locator('#notes').fill('Notiz zum Stream')
    with page.expect_popup() as opened:
        page.locator('#streamLink').click()
    opened.value.wait_for_url('https://www.youtube.com/watch?v=_5rl0EwCoak')
    opened.value.close()
    expect(page.locator('#notes')).to_have_value('Notiz zum Stream')
    game = next(game for game in league['games'] if game['number'] == '4646')
    game.update(result=[0, 3], setScores=[])
    league['fetched'] = (datetime.fromisoformat(league['fetched']) + timedelta(hours=1)).isoformat()
    page.locator('#refresh').click()
    expect(page.locator('#dataConflict')).to_contain_text('Ergebnis bei Spiel 4646')
    expect(page.locator('#scoreFinal')).to_have_text('3:0')
    context.close()


def check_stream_data(browser, url):
    context = browser.new_context(service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.goto(url)
    page.get_by_text('Mit Spiel-ID oder Link öffnen', exact=True).click()
    for link in ('https://www.youtube.com/live/SN9ENJ4qyTM?is=qMHW8g_WHfXMnFbf',
                 'https://www.youtube.com/watch?v=SN9ENJ4qyTM',
                 'https://youtu.be/SN9ENJ4qyTM?si=qMHW8g_WHfXMnFbf'):
        page.locator('#startInput').fill(link)
        page.locator('#startForm button').click()
        expect(page.locator('#matchInfo')).to_contain_text('Spiel 4555')
        expect(page.locator('#streamLink')).to_have_text('Angekündigten Dyn-Stream öffnen ↗')
        page.locator('#changeGame').click()
    page.locator('#startInput').fill('https://youtu.be/newStream27')
    page.locator('#startForm button').click()
    expect(page.locator('#startError')).to_contain_text('Bitte wähle das Spiel aus der Liste')
    page.locator('#startInput').fill('781913345')
    page.locator('#startForm button').click()
    expect(page.locator('#streamLink')).to_have_attribute('href', 'https://www.youtube.com/watch?v=SN9ENJ4qyTM')
    page.route('**/stream-data.json?*', lambda route: route.abort())
    page.reload()
    expect(page.locator('#streamStatus')).to_contain_text('Gesicherter Programmstand')
    expect(page.locator('#streamLink')).to_have_attribute('href', 'https://www.youtube.com/watch?v=SN9ENJ4qyTM')
    context.close()


def check_league_source_status(browser, url):
    data = json.loads((ROOT / 'league-data.json').read_text())
    league = data['leagues']['sued']
    fetched = datetime.fromisoformat(league['fetched'])
    now = fetched + timedelta(hours=2)
    league['sourceOutage'] = {'since': (fetched + timedelta(minutes=5)).isoformat(), 'reason': 'HTTP 403'}
    context = browser.new_context(service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    browser_online = [True]
    context.route('**/league-data.json?*', lambda route:
                  route.fulfill(json=data) if browser_online[0] else route.fulfill(status=503))
    page = context.new_page()
    page.clock.set_fixed_time(now)
    page.goto(url + '?begegnung=781913345')
    expect(page.locator('#dataStatus')).to_contain_text('HTTP 403')
    expect(page.locator('#dataStatus')).to_contain_text('Gesicherter VBL-Stand')
    expect(page.locator('#compareTable table')).to_be_visible()
    expect(page.locator('#streamLink')).to_have_attribute('href', 'https://www.youtube.com/watch?v=SN9ENJ4qyTM')
    page.locator('#notes').fill('Notiz bei VBL-Ausfall')
    browser_online[0] = False
    page.reload()
    expect(page.locator('#dataStatus')).to_contain_text('HTTP 403')
    expect(page.locator('#notes')).to_have_value('Notiz bei VBL-Ausfall')
    browser_online[0] = True
    league.pop('sourceOutage')
    league['fetched'] = (now - timedelta(minutes=1)).isoformat()
    page.locator('#refresh').click()
    expect(page.locator('#dataStatus')).to_contain_text('Offizieller VBL-Datenabruf')
    expect(page.locator('#dataStatus')).not_to_contain_text('HTTP 403')
    expect(page.locator('#notes')).to_have_value('Notiz bei VBL-Ausfall')
    context.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', choices=['chromium', 'webkit'], action='append')
    parser.add_argument('--streams-only', action='store_true')
    parser.add_argument('--ticker-and-today', action='store_true')
    parser.add_argument('--league-source-only', action='store_true')
    args = parser.parse_args()
    data = json.loads((ROOT / 'league-data.json').read_text())
    handler = functools.partial(TestServerHandler, directory=ROOT)
    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            for name in args.browser or ['chromium', 'webkit']:
                driver = getattr(pw, name)
                with driver.launch() as browser:
                    if args.league_source_only:
                        check_league_source_status(browser, f'http://127.0.0.1:{server.server_port}/')
                        print(f'{driver.name}: league source checks passed')
                        continue
                    if args.ticker_and_today:
                        check_bench_crop(browser, f'http://127.0.0.1:{server.server_port}/')
                        check_today_fixture(browser, f'http://127.0.0.1:{server.server_port}/')
                        print(f'{driver.name}: ticker and today checks passed')
                        continue
                    if args.streams_only:
                        check_stream_data(browser, f'http://127.0.0.1:{server.server_port}/')
                        print(f'{driver.name}: stream checks passed')
                        continue
                    check(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_bench_crop(browser, f'http://127.0.0.1:{server.server_port}/')
                    check_today_fixture(browser, f'http://127.0.0.1:{server.server_port}/')
                    check_matchday_squad(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_final_and_outage(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_package(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_altdorf_finished(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_stream_data(browser, f'http://127.0.0.1:{server.server_port}/')
                    check_league_source_status(browser, f'http://127.0.0.1:{server.server_port}/')
                print(f'{driver.name}: MatchCenter checks passed')
        server.shutdown()
