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
        page.locator('#start details summary').click()
    page.locator('#startInput').fill(f'https://www.vbl-ticker.de/detail/{uuid}')
    page.locator('#startForm button').click()


def check_bench_crop(browser, url):
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, has_touch=True)
    # These are the measured bench bounds in the official pre-match ticker.
    ticker = '''<style>body{margin:0}.bench{position:absolute;left:37px;width:345px;height:186px}</style>
        <div class="bench" style="top:363px">Heim</div>
        <div class="bench" style="top:1153px">Gast</div>'''
    context.route('https://www.vbl-ticker.de/detail/' + FREISEN_STUTTGART,
                  lambda route: route.fulfill(content_type='text/html', body=ticker))
    snapshot = json.loads((ROOT / 'match-squads.json').read_text())
    entry = snapshot['matches'][FREISEN_STUTTGART]
    entry.update(started=False, finished=False, lineup=None, score=None)
    context.route('**/match-squads.json?*', lambda route: route.fulfill(json=snapshot))
    page = context.new_page()
    page.clock.set_fixed_time(datetime(2026, 12, 13, 14, tzinfo=ZoneInfo('Europe/Berlin')))
    page.goto(url)
    open_match(page, FREISEN_STUTTGART)
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4650')
    expect(page.locator('#tickerBenches')).to_be_visible()
    expect(page.locator('#homeBench')).to_contain_text('Dewes')
    expect(page.locator('#awayBench')).to_contain_text('Baur')
    for full in (False, True):
        if full:
            page.locator('#fieldOnly').click()
        court = page.locator('#courtWindow').bounding_box()
        for i, side in enumerate(('home', 'away')):
            bench = page.frame_locator('#' + side + 'BenchTicker').locator('.bench').nth(i)
            crop = page.locator('#' + side + 'BenchWindow').bounding_box()
            box = bench.bounding_box()
            assert court['y'] + court['height'] <= crop['y']
            assert box['y'] >= crop['y'] - 1
            assert box['y'] + box['height'] <= crop['y'] + crop['height'] + 1
        for id in ('embeddedTicker', 'homeBenchTicker', 'awayBenchTicker'):
            frame = page.locator('#' + id)
            expect(frame).to_have_attribute('scrolling', 'no')
            assert frame.evaluate('''element => {
                const container = element.parentElement;
                container.scrollTop = 100;
                const {x, y, width, height} = container.getBoundingClientRect();
                return container.scrollTop === 0 && element.inert
                    && document.elementFromPoint(x + width / 2, y + height / 2) === container;
            }''')
    context.close()


def verify_briefing(page, league, number):
    game = next(game for game in league['games'] if game['number'] == number)
    expect(page.locator('#compareTable tbody tr')).to_have_count(11)
    for i, side in enumerate(('home', 'away')):
        team_id = game[side]
        team = league['teams'][team_id]
        fixtures = [item for item in league['games'] if team_id in (item['home'], item['away'])]
        bilanz = []
        for record_side in ('home', 'away'):
            scores = [item['result'][record_side == 'away'] for item in fixtures
                      if item['result'] and item[record_side] == team_id]
            bilanz.append(f'{scores.count(3)} S / {len(scores) - scores.count(3)} N')
        values = [team['city'], re.compile(r'km · (Luftlinie|Straße)'), team['rank'], team['points'], team['played'], team['wins'],
                  team['played'] - team['wins'], ' %', *bilanz]
        rows = page.locator('#compareTable tbody tr')
        for index, value in enumerate(values):
            expect(rows.nth(index).locator('td').nth(i)).to_contain_text(str(value) if isinstance(value, int) else value)
        past = sorted((item for item in fixtures if item['result'] and item['date'] < game['date']),
                      key=lambda item: item['date'], reverse=True)[:3]
        future = sorted((item for item in fixtures if item['date'] and item['date'] > game['date']),
                        key=lambda item: item['date'])[:2]
        for label, items, upcoming in [('Letzte drei Spiele', past, False),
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
            expect(rows.last.locator('td').nth(i)).to_contain_text(coach)


def check(browser, url, snapshot):
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, has_touch=True)
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.goto(url)
    expect(page.locator('#fixture')).to_be_disabled()
    expect(page.locator('#league option')).to_have_count(len(snapshot['leagues']) + 1)
    for key, league in snapshot['leagues'].items():
        page.locator('#league').select_option(key)
        game = next(game for game in league['games'] if game['result'])
        assert page.locator('#fixture option').count() == len(league['games']) + 1
        page.locator('#fixture').select_option(game['id'])
        page.locator('#openFixture').click()
        expect(page.locator('#matchInfo')).to_contain_text(league['name'])
        expect(page.locator('#matchInfo')).to_contain_text(f"Spiel {game['number']}")
        expect(page.locator('#compareTable tbody tr')).to_have_count(11)
        expect(page.locator('#facts')).to_contain_text('Erster Zweitliga-Aufstieg oder Einstieg')
        expect(page.locator('#facts')).to_contain_text('Höherklassige VBL-Kaderstationen')
        page.locator('#changeGame').click()
    page.locator('#league').select_option('sued')
    groups = page.locator('#fixture optgroup')
    expect(groups.first).to_be_attached()
    today = page.evaluate("new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeZone: 'Europe/Berlin' }).format(new Date())")
    dates = {game['id']: game['date'] for game in snapshot['leagues']['sued']['games']}
    expected = [
        ('Heute', sorted(date for date in dates.values() if date and date[:10] == today)),
        ('Vergangene Termine', sorted((date for date in dates.values() if date and date[:10] < today), reverse=True)),
        ('Künftige Termine', sorted(date for date in dates.values() if date and date[:10] > today)),
        ('Termin offen', [None for date in dates.values() if not date]),
    ]
    expected = [(label, values) for label, values in expected if values]
    assert groups.count() == len(expected)
    for index, (label, values) in enumerate(expected):
        group = groups.nth(index)
        assert group.get_attribute('label') == label
        assert [dates[value] for value in group.locator('option').evaluate_all('(options) => options.map(o => o.value)')] == values
    page.locator('#start details summary').click()
    for stream_url, number in [('https://youtu.be/TWeuNpsaL7s', '4175'),
                               ('https://www.youtube.com/live/_5rl0EwCoak', '4646')]:
        page.locator('#startInput').fill(stream_url)
        page.locator('#startForm button').click()
        expect(page.locator('#matchInfo')).to_contain_text(f'Spiel {number}')
        expect(page.locator('#fieldTicker')).to_have_attribute('href', re.compile(r'^https://www\.vbl-ticker\.de/detail/'))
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
    expect(page.locator('#homeBench')).to_contain_text('Christel Fröhlich')
    expect(page.locator('#homeBench').get_by_text('7 (K)', exact=True)).to_be_visible()
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#scoreViewport')).to_be_hidden()
    assert page.locator('#scoreCard').bounding_box()['y'] < roster.bounding_box()['y']
    assert roster.bounding_box()['y'] < page.locator('#matchTitle').bounding_box()['y']
    expect(page.locator('#compareTable [data-trainerteam]')).to_contain_text('Spieltagsmeldung · SAMS Score')
    iframe = page.locator('#embeddedTicker')
    expect(iframe).to_be_visible()
    expect(iframe).to_have_attribute('src', f'https://www.vbl-ticker.de/detail/{FREISEN}')
    crop = page.locator('#courtWindow')
    regular_height = crop.bounding_box()['height']
    page.locator('#fieldOnly').click()
    expect(page.locator('#fieldOnly')).to_have_attribute('aria-pressed', 'true')
    expect(page.locator('.ticker')).to_be_hidden()
    page.wait_for_function(
        "document.querySelector('#courtWindow').getBoundingClientRect().height > " + str(regular_height)
    )
    viewport = page.locator('#tickerViewport').bounding_box()
    assert crop.bounding_box()['height'] <= viewport['height'] + 1
    page.reload()
    expect(page.locator('#fieldOnly')).to_have_attribute('aria-pressed', 'true')
    expect(iframe).to_have_attribute('src', f'https://www.vbl-ticker.de/detail/{FREISEN}')
    page.locator('#fieldOnly').click()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4543')
    expect(page.locator('#compareTable tbody tr')).to_have_count(11)
    expect(page.locator('#substitutionNotice, #confirmedSwaps')).to_have_count(0)
    expect(page.locator('#facts')).to_contain_text('MVP-Spitze')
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
    expect(page.get_by_role('link', name='Dyn-Stream öffnen ↗')).to_have_attribute('href', 'https://www.youtube.com/watch?v=_5rl0EwCoak')
    for text in ['Erster Zweitliga-Aufstieg oder Einstieg', '2026/27 · Erster Aufstieg',
                 '2023/24 · Erste Zweitligasaison', 'Mia Anna Stauß', 'Zoe Neboh']:
        expect(page.locator('#facts')).to_contain_text(text)
    expect(page.get_by_role('link', name='Quelle zu Zoe Neboh · 1. Bundesliga Frauen für Allianz MTV Stuttgart · Startaufstellung im dritten Satz am 13.10.2026 gegen TSV Flacht', exact=True)).to_have_attribute('href', 'https://distributor.sams-score.de/scoresheet/pdf/06a1bb81-4f04-434e-836b-ee01b2e39283/2007')
    verify_briefing(page, snapshot['leagues']['sued'], '4646')
    expect(page.locator('#matchTitle')).to_have_text('SG Erfurt electronic – Sparda BSP Stuttgart')
    page.locator('#changeGame').click()
    page.locator('#league').select_option('maenner-nord')
    frankfurt = next(game for game in snapshot['leagues']['maenner-nord']['games'] if game['number'] == '5140')
    page.locator('#fixture').select_option(frankfurt['id'])
    page.locator('#openFixture').click()
    page.reload()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 5140')
    expect(page.locator('#facts tr').filter(has_text='Belegte Einsätze in höheren Ligen')).to_contain_text('Luk Hansen')
    pro = next(game for game in snapshot['leagues']['pro']['games'] if game['tickerIds'])
    open_match(page, pro['tickerIds'][0])
    expect(page.locator('#matchInfo')).to_contain_text('Sparda 2. Liga Pro')
    open_match(page, '00000000-0000-0000-0000-000000000000')
    expect(page.locator('#compareTable table')).to_have_count(0)
    expect(page.locator('#notesSection')).to_be_hidden()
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
    game.update(result=None, setScores=[])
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
    expect(page.locator('#tickerBenches')).to_be_visible()
    assert page.locator('#homeBenchWindow').evaluate(
        'node => node.style.getPropertyValue("--bench-top")') == '478px'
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
    context = browser.new_context(viewport={'width': 1024, 'height': 768}, has_touch=True)
    context.route('https://**/*', lambda route: route.abort())
    page = context.new_page()
    page.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    page.route('**/match-squads.json?*', lambda route: route.abort() if outage[0] else route.fulfill(json={'matches': payload}))
    page.goto(url)
    outage[0] = True
    open_match(page, match_id)
    expect(page.locator('#matchInfo')).to_contain_text('SAMS meldete Spielbeginn')
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand noch nicht bestätigt')
    expect(page.locator('#rosterSource')).to_contain_text('noch kein bestätigter Spieltagskader')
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
    outage[0] = True
    page.reload()
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#rosterSource')).to_contain_text('SAMS Score')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    expect(page.locator('#compareTable table')).to_be_visible()
    open_match(page, BONN)
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    expect(page.locator('#finalSetRows')).not_to_contain_text('Satz 4 26:24')
    open_match(page, match_id)
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    context.close()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', choices=['chromium', 'webkit'], action='append')
    args = parser.parse_args()
    data = json.loads((ROOT / 'league-data.json').read_text())
    handler = functools.partial(TestServerHandler, directory=ROOT)
    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            for name in args.browser or ['chromium', 'webkit']:
                driver = getattr(pw, name)
                with driver.launch() as browser:
                    check(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_bench_crop(browser, f'http://127.0.0.1:{server.server_port}/')
                    check_matchday_squad(browser, f'http://127.0.0.1:{server.server_port}/', data)
                    check_final_and_outage(browser, f'http://127.0.0.1:{server.server_port}/', data)
                print(f'{driver.name}: MatchCenter checks passed')
        server.shutdown()
