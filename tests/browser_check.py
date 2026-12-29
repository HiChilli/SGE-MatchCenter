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


def tab(page, name):
    page.locator(f'#tab-{name}').click()
    expect(page.locator(f'#panel-{name}')).to_be_visible()


def write_note(page, text):
    tab(page, 'notes')
    page.locator('#notes').fill(text)


def frame_box(page, frame_id, part):
    """Map a box inside a scaled frame to the page, independent of the browser's own frame mapping."""
    outer = page.locator('#' + frame_id).bounding_box()
    scale = outer['width'] / page.locator('#' + frame_id).evaluate('frame => frame.offsetWidth')
    box = part.evaluate('el => { const r = el.getBoundingClientRect(); return [r.x, r.y, r.width, r.height]; }')
    return dict(x=outer['x'] + box[0] * scale, y=outer['y'] + box[1] * scale,
                width=box[2] * scale, height=box[3] * scale)


IPADS = [(1366, 1024), (1194, 834), (1180, 820), (1180, 735), (1133, 744), (1080, 810), (1024, 768)]
OTHER_SCREENS = [(1440, 900), (820, 1180), (590, 820), (390, 844)]


def check_bench_crop(browser, url, screens):
    data = json.loads((ROOT / 'league-data.json').read_text())
    league = data['leagues']['sued']
    game = next(game for game in league['games'] if game['id'] == '781913345')
    uuid = game['tickerIds'][0]
    game.update(result=None, lineup=None, setScores=[], liveStatus=None)
    now = datetime(2026, 12, 19, 19, tzinfo=ZoneInfo('Europe/Berlin'))
    for width, height in screens:
        for home_count, away_count in [(6, 6), (8, 6), (8, 8)] if width in (1180, 390) else [(8, 8)]:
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
    frame_ids = ('embeddedTicker', 'homeBenchTicker', 'awayBenchTicker', 'scoreTicker')
    frames = [page.frame_locator('#' + id) for id in frame_ids]
    windows = [page.locator('#' + id) for id in ('courtWindow', 'homeBenchWindow', 'awayBenchWindow', 'scoreViewport')]
    def check_bounds():
        for id, frame, window, selector in zip(frame_ids, frames, windows, ('#court', '#home span', '#away span', '#score')):
            crop = window.bounding_box()
            assert window.evaluate("el => { el.scrollTop = 100; return el.scrollTop === 0 }") or selector == '#score'
            for part in frame.locator(selector).all():
                box = frame_box(page, id, part)
                assert box['x'] >= crop['x'] - 1 and box['x'] + box['width'] <= crop['x'] + crop['width'] + 1, (selector, box, crop)
                assert box['y'] >= crop['y'] - 1 and box['y'] + box['height'] <= crop['y'] + crop['height'] + 1, (selector, box, crop)
        panel = page.locator('.fieldPanel').bounding_box()
        court, home, away = [window.bounding_box() for window in windows[:3]]
        for box in (court, home, away):
            assert box['x'] >= panel['x'] and box['x'] + box['width'] <= panel['x'] + panel['width'] + 1
            assert box['y'] >= panel['y'] and box['y'] + box['height'] <= panel['y'] + panel['height'] + 1
        assert min(home['y'], away['y']) >= court['y'] + court['height']
        assert home['x'] + home['width'] <= away['x'] + 1
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    def next_set():
        for frame in frames:
            frame.locator('body').evaluate('() => window.nextSet()')
    def court_width():
        return frame_box(page, 'embeddedTicker', frames[0].locator('#court'))['width']

    expect(frames[1].locator('#home span')).to_have_count(home_count)
    expect(frames[2].locator('#away span')).to_have_count(away_count)
    expect(frames[3].locator('#score')).to_contain_text('24:20')
    check_bounds()
    fresh = court_width()
    # The original page moves to the next set long before our own data does.
    next_set()
    check_bounds()
    entry['checked'] = now.isoformat()
    entry['score'].update(at=now.isoformat(), setNumber=2, points=[0, 0], setScores=[[24, 20], [0, 0]])
    page.locator('#refresh').evaluate('button => button.click()')
    pressed = page.locator('#setPicker [aria-pressed="true"]')
    expect(pressed).to_have_text('2')
    expect(page.locator('#confirmedScore')).not_to_contain_text('0:0')
    check_bounds()
    if home_count == away_count == 8:
        write_note(page, 'Notiz bleibt bei der Wiederverbindung')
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
    # Without any newer confirmation the large court and both benches stay in view.
    page.clock.set_fixed_time(now + timedelta(minutes=45))
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#scoreHeading')).to_have_text('VBL-Ticker')
    expect(page.locator('#tickerBenches')).to_be_visible()
    for _ in range(3):
        check_bounds()
        next_set()
    check_bounds()
    stale = court_width()
    page.locator('#setPicker [data-set="5"]').click()
    expect(pressed).to_have_text('5')
    check_bounds()
    aligned = court_width()
    # In portrait the column width limits the court, so aligning cannot enlarge it further.
    assert aligned >= stale, (aligned, stale)
    # Version 45 showed 345 of 1404 pixels per height in this situation.
    legacy = page.locator('#tickerViewport').bounding_box()['height'] * 345 / 1404
    assert stale > legacy * 1.25, (stale, legacy)
    print(f'{width}x{height} {home_count}/{away_count}: court {fresh:.0f}px fresh, {stale:.0f}px after 45 minutes, '
          f'{aligned:.0f}px aligned, version 45 {legacy:.0f}px')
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


def check_overview_list(browser, url):
    """All of today's matches are listed beside the selection, grouped by their last reported state."""
    data = json.loads((ROOT / 'league-data.json').read_text())
    chosen = [('frauen-1', 'Läuft'), ('maenner-1', 'Müsste laufen'), ('sued', 'Heute später'), ('nord', 'Beendet')]
    for league in data['leagues'].values():
        league['games'] = [game for game in league['games'] if (game['date'] or '')[:10] != '2026-12-29']
    games = {}
    for division, group in chosen:
        game = next(game for game in data['leagues'][division]['games'] if game['date'] and not game['result'])
        game.update(date='2026-12-29T21:00' if group == 'Heute später' else '2026-12-29T19:00',
                    lineup=None, setScores=[], liveStatus=None, liveChecked=None, conflicts=[])
        games[group] = game
    games['Läuft'].update(liveStatus='SAMS meldete Spielbeginn', liveChecked='2026-12-29T18:20:00+00:00')
    games['Beendet'].update(result=[3, 1])
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    context.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    context.route('**/sued-fallback.json', lambda route: route.abort())
    context.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {}}))
    page = context.new_page()
    page.clock.set_fixed_time(datetime(2026, 12, 29, 19, 30, tzinfo=ZoneInfo('Europe/Berlin')))
    page.goto(url)
    expect(page.locator('#overview h3')).to_have_text([f'{group} (1)' for _, group in chosen])
    buttons = page.locator('#overview button')
    assert buttons.evaluate_all('items => items.map(item => item.dataset.fixture)') == [games[group]['id'] for _, group in chosen]
    expect(buttons.nth(0)).to_contain_text('Letzte Meldung 19:20 Uhr')
    expect(buttons.nth(3)).to_contain_text('3:1')
    left, right = (page.locator(part).bounding_box() for part in ('.start section >> nth=0', '#overview'))
    assert left['x'] + left['width'] <= right['x'] and abs(left['y'] - right['y']) < 2
    buttons.nth(1).click()
    expect(page.locator('#matchInfo')).to_contain_text(f"Spiel {games['Müsste laufen']['number']}")
    page.locator('#changeGame').click()
    page.set_viewport_size({'width': 390, 'height': 844})
    assert page.locator('#overview').bounding_box()['x'] < 30
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    # An old report no longer proves that a match is still running.
    page.clock.set_fixed_time(datetime(2026, 12, 29, 20, 30, tzinfo=ZoneInfo('Europe/Berlin')))
    page.reload()
    expect(page.locator('#overview h3').first).to_have_text('Müsste laufen (2)')
    page.clock.set_fixed_time(datetime(2026, 12, 30, 9, tzinfo=ZoneInfo('Europe/Berlin')))
    page.reload()
    expect(page.locator('#overviewStatus')).to_contain_text('Heute stehen')
    expect(buttons).to_have_count(0)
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
                      key=lambda item: item['date'], reverse=True)[:5]
        future = sorted((item for item in fixtures if item['date'] and item['date'] > game['date']),
                        key=lambda item: item['date'])[:2]
        for label, items, upcoming in [('Letzte fünf Ligaspiele', past, False),
                                       ('Nächste zwei Begegnungen', future, True)]:
            row = page.locator('#formTable tbody tr').filter(has=page.locator('th', has_text=label))
            for j, item in enumerate(items):
                opponent = item['away'] if item['home'] == team_id else item['home']
                entry = row.locator('td').nth(i).locator('li').nth(j)
                expect(entry).to_contain_text(league['teams'][opponent]['name'])
                year, month, day = item['date'][:10].split('-')
                expect(entry).to_contain_text(f'{day}.{month}. · ')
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
    expect(page.locator('#compareTable h3')).to_have_text('Mannschaften und Saisonbilanz')
    expect(page.locator('#facts h3')).to_have_text('Gesprächsstoff')
    roster = page.locator('.ticker #rosterPanel')
    expect(roster).to_be_visible()
    expect(page.locator('.fieldPanel #matchRosters')).to_have_count(0)
    if FREISEN not in json.loads((ROOT / 'match-squads.json').read_text())['matches']:
        expect(page.locator('#homeBench')).to_contain_text('Kader noch nicht gemeldet')
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#scoreViewport')).to_be_hidden()
    assert page.locator('#scoreCard').bounding_box()['y'] < roster.bounding_box()['y']
    for width, height in [*IPADS, (1133, 660), (1024, 680)]:
        page.set_viewport_size(dict(width=width, height=height))
        for name in ('squad', 'form', 'teams', 'facts', 'briefing', 'notes'):
            tab(page, name)
            page.wait_for_function("(() => { const e = document.querySelector('.ticker'); return e.scrollHeight <= e.clientHeight; })()")
        page.locator('#changeGame').click()
        page.locator('#start details').evaluate_all('all => all.forEach(item => { item.open = false; })')
        for part in ('#start', '#start > section:first-child', '#overview'):
            assert page.locator(part).evaluate('el => el.scrollHeight <= el.clientHeight'), (width, height, part)
        open_match(page, FREISEN)
    page.set_viewport_size(dict(width=1180, height=820))
    tab(page, 'briefing')
    page.locator('#tab-briefing').press('ArrowRight')
    expect(page.locator('#tab-notes')).to_have_attribute('aria-selected', 'true')
    expect(page.locator('#panel-briefing')).to_be_hidden()
    tab(page, 'briefing')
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
    write_note(page, 'Freisen-Notiz')
    open_match(page, BONN)
    expect(page.locator('#matchTitle')).to_have_text('USC Münster II – SSF Bonn')
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    page.reload()
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4043')
    expect(page.locator('#start')).to_be_hidden()
    verify_briefing(page, snapshot['leagues']['nord'], '4043')
    expect(page.locator('#notes')).to_have_value('')
    write_note(page, 'Bonn-Notiz')
    open_match(page, STUTTGART)
    expect(page.locator('#matchInfo')).to_contain_text('Spiel 4646')
    tab(page, 'briefing')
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
    tab(page, 'briefing')
    page.locator('#refresh').evaluate('button => button.click()')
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
    expect(page.locator('#confirmedScore')).to_contain_text('Punkte direkt aus dem VBL-Ticker · Sicherung')
    expect(page.locator('#rosterSource')).to_contain_text('Stand ')
    expect(page.locator('#homeBench')).to_contain_text('Christel Fröhlich')
    roster = page.get_by_role('region', name='Spieltagskader')
    expect(roster.get_by_role('group')).to_have_count(2)
    expect(page.locator('#fieldTicker')).to_have_attribute(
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
    page.locator('#refresh').evaluate('button => button.click()')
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
    expect(page.locator('#scoreHeading')).to_have_text('VBL-Ticker')
    expect(page.locator('#rosterSource')).to_contain_text('Der Kader wird automatisch nachgeladen')
    page.locator('#embeddedTicker').dispatch_event('error')
    expect(page.locator('#fieldSource')).to_contain_text('keine bestätigte Aufstellung')
    expect(page.locator('#confirmedScore')).to_contain_text('noch keine bestätigten Satzstände')
    tab(page, 'teams')
    expect(page.locator('#compareTable table')).to_be_visible()
    tab(page, 'facts')
    expect(page.locator('#facts table')).to_be_visible()
    outage[0] = False
    payload[match_id] = dict(gameId=game['id'], finished=True, checked=lineup['at'], teams=[])
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#matchInfo')).to_contain_text('Beendet – Ergebnis noch nicht verfügbar')
    expect(page.locator('#scoreHeading')).to_have_text('Spielstand beendet')
    expect(page.locator('#scoreFinal')).to_have_text('Ergebnis noch nicht verfügbar')
    payload[match_id].update(
        checked=(datetime.fromisoformat(lineup['at']) + timedelta(seconds=1)).isoformat(),
        lineup=lineup, score=dict(at=lineup['at'], finished=True, sets=result, setScores=rows),
        teams=[dict(players=team['court']+team['bench'], swaps=team['swaps']) for team in lineup['teams']])
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    write_note(page, 'Notiz bleibt beim SAMS-Ausfall')
    outage[0] = True
    page.reload()
    expect(page.locator('#savedLineup')).to_be_visible()
    expect(page.locator('#fieldSource')).to_contain_text('Letzte bestätigte Aufstellung')
    assert page.locator('#savedLineup').evaluate('el => el.scrollHeight <= el.clientHeight + 1')
    expect(page.locator('#matchInfo')).to_contain_text('Beendet · 3:1')
    expect(page.locator('#scoreFinal')).to_have_text('3:1')
    expect(page.locator('#rosterSource')).to_contain_text('SAMS Score')
    expect(page.locator('#finalSetRows')).to_contain_text('Satz 4 26:24')
    tab(page, 'teams')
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
    tab(page, 'teams')
    distance = page.get_by_role('row', name=re.compile('Entfernung zum Spielort'))
    expect(distance.locator('td').last).to_have_text('ca. 505 km (ca. 4 Std. 45 Min.)', timeout=15000)
    expect(page.locator('#homeBench')).to_contain_text('Kader noch nicht gemeldet')
    tab(page, 'form')
    history = page.get_by_role('row', name=re.compile('Letzte fünf Ligaspiele'))
    expect(history.locator('td').nth(0).locator('li')).to_have_count(5)
    expect(history.locator('td').nth(1).locator('li')).to_have_count(5)
    expect(page.locator('.formStrip').nth(1).locator('i')).to_have_count(5)
    expect(page.locator('#streamLink')).to_have_attribute('href', announced_video)
    expect(page.locator('#streamStatus')).to_contain_text('Laut Streamprogramm ab 17:50 Uhr')
    write_note(page, 'Notiz Altdorf')
    tab(page, 'briefing')
    with page.expect_popup() as opened:
        page.locator('#streamLink').click()
    opened.value.wait_for_url(announced_video)
    opened.value.close()
    before = page.url
    page.locator('#refresh').evaluate('button => button.click()')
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
    write_note(page, 'Notiz zum Stream')
    tab(page, 'briefing')
    with page.expect_popup() as opened:
        page.locator('#streamLink').click()
    opened.value.wait_for_url('https://www.youtube.com/watch?v=_5rl0EwCoak')
    opened.value.close()
    expect(page.locator('#notes')).to_have_value('Notiz zum Stream')
    game = next(game for game in league['games'] if game['number'] == '4646')
    game.update(result=[0, 3], setScores=[])
    league['fetched'] = (datetime.fromisoformat(league['fetched']) + timedelta(hours=1)).isoformat()
    page.locator('#refresh').evaluate('button => button.click()')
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


def check_requested_ticker_and_stream_choice(browser, url):
    """On matchday the ticker opens by itself around kickoff and earlier on request, without any data of our own."""
    data = json.loads((ROOT / 'league-data.json').read_text())
    game = next(game for game in data['leagues']['sued']['games'] if game['id'] == '781913345')
    game.update(result=None, lineup=None, setScores=[], liveStatus=None)
    fixture = json.loads((ROOT / 'stream-data.json').read_text())['matches'][game['id']]['fixture']
    options = [dict(id=id, title=f'Stream {id}', start='2026-12-19T17:50+01:00') for id in ('newStream27', 'newStream28')]
    context = browser.new_context(viewport={'width': 1180, 'height': 820}, service_workers='block')
    context.route('https://**/*', lambda route: route.abort())
    context.route(f"https://www.vbl-ticker.de/detail/{game['tickerIds'][0]}",
                  lambda route: route.fulfill(content_type='text/html', body='<p id="official">Ticker</p>'))
    context.route('**/league-data.json?*', lambda route: route.fulfill(json=data))
    context.route('**/sued-fallback.json', lambda route: route.abort())
    context.route('**/match-squads.json?*', lambda route: route.fulfill(json={'matches': {}}))
    context.route('**/stream-data.json?*', lambda route: route.fulfill(json=dict(
        version=1, checked='2026-12-19T16:00:00+00:00',
        matches={game['id']: dict(fixture=fixture, streamConflict=True, streamOptions=options)})))
    page = context.new_page()
    toggle = page.locator('#tickerFallback')
    page.clock.set_fixed_time(datetime(2026, 12, 18, 18, tzinfo=ZoneInfo('Europe/Berlin')))
    page.goto(url + '?begegnung=781913345')
    expect(page.locator('#currentMatch')).to_contain_text('SG Erfurt electronic')
    expect(toggle).to_be_hidden()
    page.clock.set_fixed_time(datetime(2026, 12, 19, 14, tzinfo=ZoneInfo('Europe/Berlin')))
    page.reload()
    expect(page.locator('#tickerViewport')).to_be_hidden()
    expect(toggle).to_have_text('Ticker laden')
    toggle.click()
    expect(page.frame_locator('#embeddedTicker').locator('#official')).to_be_attached()
    expect(page.locator('#fieldSource')).to_contain_text('ob der Ticker diese Partie zeigt')
    expect(page.locator('#scoreHeading')).to_have_text('Spielbeginn')
    expect(toggle).to_have_text('Sicherung')
    toggle.click()
    expect(page.locator('#savedLineup')).to_be_visible()
    expect(toggle).to_have_text('Ticker laden')
    page.clock.set_fixed_time(datetime(2026, 12, 19, 18, 40, tzinfo=ZoneInfo('Europe/Berlin')))
    page.reload()
    expect(page.frame_locator('#embeddedTicker').locator('#official')).to_be_attached()
    expect(page.locator('#tickerBenches')).to_be_visible()
    expect(page.locator('#setPicker')).to_be_visible()
    expect(page.locator('#scoreHeading')).to_have_text('VBL-Ticker')
    # The whole field used to shrink to a third of this without a reported squad.
    court = page.locator('#courtWindow').bounding_box()
    before = court['width'] * 342 / 380
    page.locator('#setPicker [data-set="2"]').click()
    picked = page.locator('#courtWindow').bounding_box()
    assert before > 150 and picked['width'] >= court['width'], (before, court, picked)
    card = page.locator('#scoreCard').bounding_box()['height']
    assert card < 820 * 0.4, card
    expect(page.locator('#streamOptions a')).to_have_count(2)
    expect(page.locator('#streamLink')).to_be_hidden()
    expect(page.locator('#streamStatus')).to_contain_text('Bitte selbst auswählen')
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
    tab(page, 'briefing')
    expect(page.locator('#streamLink')).to_have_attribute('href', 'https://www.youtube.com/watch?v=SN9ENJ4qyTM')
    write_note(page, 'Notiz bei VBL-Ausfall')
    browser_online[0] = False
    page.reload()
    expect(page.locator('#dataStatus')).to_contain_text('HTTP 403')
    expect(page.locator('#notes')).to_have_value('Notiz bei VBL-Ausfall')
    browser_online[0] = True
    league.pop('sourceOutage')
    league['fetched'] = (now - timedelta(minutes=1)).isoformat()
    page.locator('#refresh').evaluate('button => button.click()')
    expect(page.locator('#dataStatus')).to_contain_text('Offizieller VBL-Datenabruf')
    expect(page.locator('#dataStatus')).not_to_contain_text('HTTP 403')
    expect(page.locator('#notes')).to_have_value('Notiz bei VBL-Ausfall')
    context.close()


CHECKS = {
    'overview': check,
    'crop-ipad': lambda browser, url, data: check_bench_crop(browser, url, IPADS),
    'crop-other': lambda browser, url, data: check_bench_crop(browser, url, OTHER_SCREENS),
    'requested-ticker': lambda browser, url, data: check_requested_ticker_and_stream_choice(browser, url),
    'overview-list': lambda browser, url, data: check_overview_list(browser, url),
    'today': lambda browser, url, data: check_today_fixture(browser, url),
    'squad': check_matchday_squad,
    'outage': check_final_and_outage,
    'package': check_package,
    'finished': check_altdorf_finished,
    'streams': lambda browser, url, data: check_stream_data(browser, url),
    'league-source': lambda browser, url, data: check_league_source_status(browser, url),
}


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--browser', choices=['chromium', 'webkit'], action='append')
    parser.add_argument('--only', choices=CHECKS, action='append', help='Run single checks, for example in parallel processes')
    args = parser.parse_args()
    data = json.loads((ROOT / 'league-data.json').read_text())
    handler = functools.partial(TestServerHandler, directory=ROOT)
    with http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        with sync_playwright() as pw:
            for name in args.browser or ['chromium', 'webkit']:
                with getattr(pw, name).launch() as browser:
                    for label in args.only or CHECKS:
                        CHECKS[label](browser, f'http://127.0.0.1:{server.server_port}/', data)
                        print(f'{name}: {label} passed')
                print(f'{name}: MatchCenter checks passed')
        server.shutdown()
