import { teamBriefing } from './team-briefing.js';
import { airDistance, applySouthFallback, applyStreamData, confirmedStreamId, confirmedSet, courtAndBench, courtWidth, defaultTeam, findFixture, matchConfirmation, newestSnapshots, parseMatchLink, teamFixtures, teamSchedule, tickerLayout } from './match-data.js';

const el = id => document.getElementById(id);
const read = (key, fallback = null) => {
  try { return JSON.parse(localStorage.getItem(key)) ?? fallback; } catch { return fallback; }
};
const save = (key, value) => {
  try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch { return false; }
};
const formatter = new Intl.DateTimeFormat('de-DE', { dateStyle: 'medium', timeStyle: 'short', timeZone: 'Europe/Berlin' });
const berlinDay = new Intl.DateTimeFormat('sv-SE', { dateStyle: 'short', timeZone: 'Europe/Berlin' });
const headerDate = new Intl.DateTimeFormat('de-DE', { dateStyle: 'full', timeZone: 'Europe/Berlin' });
const dateLabel = value => value ? `${value.slice(8, 10)}.${value.slice(5, 7)}.${value.slice(0, 4)} · ${value.slice(11)} Uhr` : 'Termin offen';
const stored = 'sge-league-v2';
const favoriteTeamKey = 'sge-favorite-team';
const storedFavorite = read(favoriteTeamKey);
let favoriteTeam = typeof storedFavorite === 'string' ? storedFavorite : defaultTeam;
let officialSnapshot = newestSnapshots([read(stored)]);
const streamStore = 'sge-stream-data-v1';
let streamData = read(streamStore);
let streamUnavailable = false;
let snapshot = applyStreamData(officialSnapshot, streamData);
let southFallback;
let feedUnavailable = false;
let request;
let selection;
let notesKey;
let routes = Promise.resolve();

async function download(url, headers) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 6500);
  try {
    const response = await fetch(url, { cache: 'no-store', headers, signal: controller.signal });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return await response.json();
  } finally { clearTimeout(timer); }
}

function refreshSnapshot() {
  if (request) return request;
  const urls = ['./league-data.json'];
  if (location.origin === 'https://hichilli.github.io') {
    urls.push('https://raw.githubusercontent.com/HiChilli/SGE-MatchCenter/main/league-data.json');
  }
  const fallback = southFallback || download('./sued-fallback.json').catch(() => null);
  const feeds = Promise.allSettled(urls.map(url => download(`${url}?ts=${Date.now()}`)));
  const streams = Promise.allSettled(urls.map(url => download(`${url.replace('league-data', 'stream-data')}?ts=${Date.now()}`)));
  request = Promise.all([feeds, fallback, streams]).then(([results, alternate, streamResults]) => {
    const [freshStreams] = streamResults.map(result => result.value)
      .filter(value => value?.version === 1 && value.matches && Number.isFinite(Date.parse(value.checked)))
      .sort((a, b) => Date.parse(b.checked) - Date.parse(a.checked));
    streamUnavailable = !freshStreams;
    if (!streamUnavailable && (!streamData || Date.parse(freshStreams.checked) >= Date.parse(streamData.checked))) {
      streamData = freshStreams;
      save(streamStore, streamData);
    }
    southFallback = alternate;
    const incoming = results.map(result => result.value);
    feedUnavailable = !Object.keys(newestSnapshots(incoming).leagues).length;
    officialSnapshot = newestSnapshots([officialSnapshot, read(stored), ...incoming]);
    save(stored, officialSnapshot);
    snapshot = applyStreamData(applySouthFallback(officialSnapshot, southFallback), streamData);
    updateLeagueOptions();
    if (selection) {
      render();
      refreshMatchSquads();
    }
  }).finally(() => { request = null; });
  return request;
}

let squadEntries = {};
let squadRequest;
let liveRequested = 0;
const liveSquads = 'https://api.github.com/repos/HiChilli/SGE-MatchCenter/contents/match-squads.json?ref=live-data';

function refreshMatchSquads() {
  if (squadRequest) return;
  const paths = ['./match-squads.json'];
  if (location.origin === 'https://hichilli.github.io') {
    paths.push('https://raw.githubusercontent.com/HiChilli/SGE-MatchCenter/live-data/match-squads.json');
  }
  const query = `?ts=${Date.now()}`;
  const downloads = paths.map(path => download(path + query));
  // The raw host caches for five minutes, the API for one. Its limit is 60 anonymous requests an hour.
  if (location.origin === 'https://hichilli.github.io' && Date.now() - liveRequested > 85_000) {
    liveRequested = Date.now();
    downloads.push(download(liveSquads, { Accept: 'application/vnd.github.raw+json' }));
  }
  squadRequest = Promise.allSettled(downloads).then(results => {
    for (const result of results) {
      for (const [id, entry] of Object.entries(result.value?.matches || {})) {
        const previous = squadEntries[id];
        if (!entry || !Number.isFinite(Date.parse(entry.checked))) continue;
        if (previous?.finished && !entry.finished) continue;
        if (!previous || Date.parse(entry.checked) > Date.parse(previous.checked)) squadEntries[id] = entry;
      }
    }
    const active = selection && findFixture(snapshot, selection);
    if (active) renderFixtureField(active.league, active.game);
    else updateFixtureList();
  }).catch(() => {}).finally(() => { squadRequest = null; });
}

function updateTeamOptions() {
  const competition = el('favoriteLeague').value;
  const league = snapshot.leagues[competition];
  const select = el('favoriteTeam');
  select.replaceChildren(new Option(league ? 'Mannschaft wählen' : 'Bitte zuerst eine Liga wählen', ''));
  const teams = Object.entries(league?.teams || {}).sort(([, a], [, b]) => a.name.localeCompare(b.name, 'de'));
  for (const [id, team] of teams) select.append(new Option(team.name, `${competition}:${id}`));
  select.value = [...select.options].some(option => option.value === favoriteTeam) ? favoriteTeam : '';
  select.disabled = select.options.length === 1;
  updateFixtureList();
}

function startConfirmation({ league, game }) {
  const entry = game.tickerIds.length === 1 ? squadEntries[game.tickerIds[0]] : null;
  return matchConfirmation(game, league.fetched, entry, read(`sge-confirmed-v1-${game.id}`));
}

// A match that runs past midnight still belongs to the day it started on.
function playsToday(item, day, now) {
  const matchday = item.game.date.slice(0, 10);
  if (matchday >= day) return matchday === day;
  const state = startConfirmation(item);
  return !state.endedAt && tickerLiveConfirmed(item.game, state, now.getTime());
}

/** Our own reports lag behind the ticker, so a running match is always shown with the time of its report. */
function overviewEntry(item, now) {
  const { game } = item;
  const { final, endedAt, reported, lineup, score } = startConfirmation(item);
  const kickoff = `${game.date.slice(11)} Uhr`;
  if (final || endedAt) return { ...item, group: 'Beendet', kickoff, status: final ? final.value.join(':') : 'Ergebnis folgt' };
  const begun = game.liveStatus === 'SAMS meldete Spielbeginn' ? game.liveChecked : null;
  const seen = [score?.at, lineup?.at, reported?.started && reported.at, begun]
    .filter(at => Number.isFinite(Date.parse(at))).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  const report = seen && `Letzte Meldung ${formatter.format(new Date(seen)).slice(-5)} Uhr`;
  if (seen && now - Date.parse(seen) < 20 * 60_000) return { ...item, group: 'Läuft', kickoff, status: report };
  return kickoffPassed(game) ? { ...item, group: 'Müsste laufen', kickoff, status: report || 'Beginn noch nicht gemeldet' }
    : { ...item, group: 'Heute später', kickoff, status: '' };
}

function updateOverview(day, now) {
  const leagues = Object.values(snapshot.leagues);
  const entries = leagues.flatMap(league => league.games.filter(game => game.date).map(game => ({ league, game })))
    .filter(item => playsToday(item, day, now)).map(item => overviewEntry(item, now.getTime()))
    .sort((a, b) => a.game.date.localeCompare(b.game.date) || a.league.name.localeCompare(b.league.name));
  el('overviewStatus').textContent = !leagues.length ? 'Spielplan wird geladen …'
    : entries.length ? 'Antippen öffnet das Spiel mit dem Live-Ticker.' : 'Heute stehen keine Bundesliga-Spiele im Spielplan.';
  const target = el('overviewGroups');
  const focused = target.contains(document.activeElement) ? document.activeElement.dataset.fixture : null;
  target.replaceChildren(...['Läuft', 'Müsste laufen', 'Heute später', 'Beendet'].flatMap(group => {
    const members = entries.filter(entry => entry.group === group);
    if (!members.length) return [];
    const heading = document.createElement('h3');
    heading.textContent = `${group} (${members.length})`;
    return [heading, ...members.map(({ league, game, kickoff, status }) => {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.fixture = game.id;
      button.classList.toggle('running', group === 'Läuft');
      const teams = document.createElement('strong');
      teams.textContent = `${league.teams[game.home].name} – ${league.teams[game.away].name}`;
      const details = document.createElement('small');
      details.textContent = [kickoff, league.name, status].filter(Boolean).join(' · ');
      button.append(teams, details);
      button.onclick = () => open({ fixture: game.id });
      return button;
    })];
  }));
  if (focused) [...target.querySelectorAll('button')].find(button => button.dataset.fixture === focused)?.focus();
}

function updateFixtureList() {
  const now = new Date();
  const label = el('todayDate');
  label.dateTime = berlinDay.format(now);
  label.textContent = headerDate.format(now);
  label.hidden = false;

  const team = el('favoriteTeam').value;
  const fixtures = teamFixtures(snapshot, team).filter(({ game }) => game.date);
  const day = berlinDay.format(now);
  const name = ({ league, game }) => `${league.teams[game.home].name} – ${league.teams[game.away].name} · ${dateLabel(game.date)}`;
  const byDate = (a, b) => a.game.date.localeCompare(b.game.date);
  const today = fixtures.filter(item => playsToday(item, day, now)).sort(byDate);
  updateOverview(day, now);
  const todayIds = new Set(today.map(({ game }) => game.id));
  const todaySection = el('todayFixtures');
  todaySection.hidden = !today.length;
  const todayLinks = el('todayFixtureLinks');
  const focused = todayLinks.contains(document.activeElement) ? document.activeElement.dataset.fixture : null;
  todayLinks.replaceChildren(...today.map(item => {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.fixture = item.game.id;
    button.textContent = name(item);
    button.onclick = () => open({ fixture: item.game.id });
    return button;
  }));
  if (focused) [...todayLinks.children].find(button => button.dataset.fixture === focused)?.focus();
  const upcoming = fixtures.filter(({ game }) => !game.result && game.date.slice(0, 10) > day).sort(byDate);
  const next = upcoming[0];
  const openNext = el('openNext');
  el('nextFixture').textContent = next ? name(next)
    : team ? 'Kein nächstes Spiel im verfügbaren Spielplan.'
      : el('favoriteLeague').value ? 'Bitte eine Mannschaft wählen.' : 'Bitte zuerst eine Liga wählen.';
  openNext.disabled = !next;
  openNext.onclick = next ? () => open({ fixture: next.game.id }) : null;

  const past = fixtures.filter(({ game }) => !todayIds.has(game.id) && (game.result || game.date.slice(0, 10) < day)).sort((a, b) => byDate(b, a));
  for (const [selectId, buttonId, games, placeholder] of [
    ['upcomingFixture', 'openUpcomingFixture', upcoming, 'Kommendes Spiel'],
    ['fixture', 'openFixture', past, 'Vergangenes Spiel'],
  ]) {
    const select = el(selectId);
    const previous = select.value;
    select.replaceChildren(new Option(games.length ? `${placeholder} wählen` : 'Keine Spiele verfügbar', ''));
    for (const item of games) select.append(new Option(name(item), item.game.id));
    select.disabled = !games.length;
    select.value = games.some(item => item.game.id === previous) ? previous : '';
    const button = el(buttonId);
    button.disabled = !select.value;
    select.onchange = () => { button.disabled = !select.value; };
    button.onclick = () => open({ fixture: select.value });
  }
}

function fillLeagueOptions(select, preferred) {
  select.replaceChildren(new Option(Object.keys(snapshot.leagues).length
    ? 'Liga wählen' : 'Keine Ligen verfügbar', ''));
  for (const [label, men] of [['Frauen', false], ['Männer', true]]) {
    const group = document.createElement('optgroup');
    group.label = label;
    const entries = Object.entries(snapshot.leagues)
      .filter(([id]) => id.startsWith('maenner-') === men)
      .sort(([a], [b]) => Number(!a.endsWith('-1')) - Number(!b.endsWith('-1')) || a.localeCompare(b));
    for (const [id, league] of entries) group.append(new Option(league.name, id));
    if (group.children.length) select.append(group);
  }
  select.value = Object.hasOwn(snapshot.leagues, preferred) ? preferred : '';
  select.disabled = select.options.length === 1;
}

function updateLeagueOptions() {
  const allLeagues = el('league');
  fillLeagueOptions(allLeagues, allLeagues.value);
  fillLeagueOptions(el('favoriteLeague'), favoriteTeam.split(':')[0]);
  updateTeamOptions();
  updateLeagueFixtureList();
}

function updateLeagueFixtureList() {
  const select = el('leagueFixture');
  const previous = select.value;
  const league = snapshot.leagues[el('league').value];
  select.disabled = !league;
  select.replaceChildren(new Option(league ? 'Offizielle Begegnung wählen' : 'Bitte zuerst eine Liga wählen', ''));
  const kickoff = localKickoff(Date.now());
  const fixtures = league?.games || [];
  const byDate = (a, b) => a.date.localeCompare(b.date);
  const groups = [
    ['Künftige Termine', fixtures.filter(game => game.date && !game.result && game.date >= kickoff).sort(byDate)],
    ['Vergangene Termine', fixtures.filter(game => game.date && (game.result || game.date < kickoff))
      .sort((a, b) => byDate(b, a))],
    ['Termin offen', fixtures.filter(game => !game.date)],
  ];
  for (const [label, entries] of groups) {
    if (!entries.length) continue;
    const group = document.createElement('optgroup');
    group.label = label;
    for (const game of entries) {
      const teams = `${league.teams[game.home].name} – ${league.teams[game.away].name}`;
      group.append(new Option(`${dateLabel(game.date)} · ${teams}`, game.id));
    }
    select.append(group);
  }
  select.value = [...select.options].some(option => option.value === previous) ? previous : '';
  el('openLeagueFixture').disabled = !select.value;
}

function link(label, url) {
  if (!url) return;
  const anchor = document.createElement('a');
  anchor.textContent = label;
  anchor.href = url;
  anchor.target = '_blank';
  anchor.rel = 'noopener noreferrer';
  el('sources').append(anchor);
}

function listCell(cell, values) {
  if (!Array.isArray(values)) {
    cell.textContent = values ?? 'Offiziell nicht bestätigt';
    return;
  }
  const list = document.createElement('ul');
  for (const value of values) {
    const item = document.createElement('li');
    if (typeof value === 'string') item.textContent = value;
    else {
      item.textContent = value.label;
      if (value.url) {
        const source = document.createElement('a');
        source.href = value.url;
        source.target = '_blank';
        source.rel = 'noopener noreferrer';
        source.textContent = 'Quelle ↗';
        source.setAttribute('aria-label', `Quelle zu ${value.label}`);
        item.append(' ', source);
      }
      if (value.result) {
        const score = document.createElement('strong');
        score.className = value.won ? 'formWin' : 'formLoss';
        score.textContent = value.result;
        item.append(' · ', score);
        if (value.fromTicker) item.append(' *');
      }
    }
    list.append(item);
  }
  cell.append(list);
}

const shortLeague = title => title.replace(' - ', ' · ').replace('Bundesliga', 'BL').replace(/ (Frauen|Männer)/, '');

function drawTable(teams, rows, target = 'compareTable') {
  const table = document.createElement('table');
  const head = table.createTHead().insertRow();
  for (const name of ['Merkmal', ...teams.map(team => team.name)]) {
    const cell = document.createElement('th');
    cell.scope = 'col';
    cell.textContent = name;
    head.append(cell);
  }
  const body = table.createTBody();
  for (const [label, ...values] of rows) {
    const row = body.insertRow();
    const cell = document.createElement('th');
    cell.scope = 'row';
    cell.textContent = label;
    row.append(cell);
    for (const value of values) listCell(row.insertCell(), value);
  }
  el(target).append(table);
  return body.rows[1];
}

function distanceLabel(team, venue, cell, capturedSelection) {
  if (!team.point || !venue?.point) return;
  const fallback = `ca. ${airDistance(team.point, venue.point)} km (Luftlinie)`;
  const coordinates = [team.point, venue.point].map(point => [...point].reverse().join(',')).join(';');
  const key = `sge-route-${coordinates}`;
  const cached = read(key);
  const showRoad = ({ km, minutes }) => {
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    const time = [hours ? `${hours} Std.` : '', !hours || rest ? `${rest} Min.` : ''].filter(Boolean).join(' ');
    cell.textContent = `ca. ${km} km${Number.isFinite(minutes) ? ` (ca. ${time})` : ''}`;
  };
  cell.textContent = fallback;
  if (cached && Number.isFinite(cached.km) && Date.now() - cached.at < 30 * 86400000) {
    showRoad(cached);
    if (Number.isFinite(cached.minutes)) return;
  }
  routes = routes.then(async () => {
    if (selection !== capturedSelection || !cell.isConnected) return;
    const value = await download(`https://routing.openstreetmap.de/routed-car/route/v1/driving/${coordinates}?overview=false&steps=false`);
    const { distance, duration } = value.routes?.[0] || {};
    if (value.code === 'Ok' && Number.isFinite(distance) && distance >= 0) {
      const route = { km: Math.round(distance / 1000), at: Date.now() };
      if (Number.isFinite(duration) && duration >= 0) route.minutes = Math.round(duration / 60);
      save(key, route);
      if (selection === capturedSelection && cell.isConnected) showRoad(route);
    }
  }).catch(() => {}).then(() => new Promise(resolve => setTimeout(resolve, 1200)));
}


let tickerAddress;
let fieldOnly = false;
const berlinTime = new Intl.DateTimeFormat('sv-SE', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Berlin',
});
const localKickoff = time => berlinTime.format(new Date(time)).replace(' ', 'T');

const tickerViewport = el('tickerViewport');
const tickerFrame = el('embeddedTicker');
const scoreViewport = el('scoreViewport');
const scoreFrame = el('scoreTicker');
const tickerBenches = el('tickerBenches');
const benchFrames = [el('homeBenchTicker'), el('awayBenchTicker')];
let tickerCrop;
let failedTickerAddress;
let requestedTickerAddress;
let tickerRetry;
const tickerRetryDelay = 5000;

const pickedSetKey = game => `sge-set-v1-${game.id}`;
const sinceKickoff = game => (game?.date
  ? Date.parse(`${localKickoff(Date.now())}Z`) - Date.parse(`${game.date}Z`) : -Infinity);
const kickoffPassed = game => sinceKickoff(game) >= 0;
// The provider opens the detail page well before the start; a long match ends within this window.
const tickerExpected = game => sinceKickoff(game) >= -75 * 60_000 && sinceKickoff(game) <= 4 * 3600_000;

function setTickerCrop(game, confirmation) {
  const picked = game ? read(pickedSetKey(game)) : null;
  tickerCrop = tickerLayout(game, confirmation, {
    pickedSet: picked?.set, pickedAt: picked?.at,
    now: Date.now(), kickoff: Date.now() - sinceKickoff(game),
  });
}

function updateSetPicker(game, confirmation) {
  const picker = el('setPicker');
  picker.hidden = tickerViewport.hidden || !(kickoffPassed(game) || confirmation.reported?.started);
  if (picker.hidden) return;
  const known = confirmedSet(confirmation);
  const picked = read(pickedSetKey(game))?.set;
  const setKnown = Boolean(picked || confirmation.score || confirmation.lineup);
  for (const button of picker.querySelectorAll('button')) {
    const set = Number(button.dataset.set);
    button.disabled = set < known;
    button.setAttribute('aria-pressed', String(set === tickerCrop.set && setKnown));
    button.onclick = () => {
      save(pickedSetKey(game), picked === set ? null : { set, at: Date.now() });
      repaintField();
    };
  }
}

function fitTicker() {
  const { clientWidth: width, clientHeight: height } = tickerViewport;
  if (!width || !height || !tickerCrop) return;
  const { courtTop, height: fieldHeight, visible, benches } = tickerCrop;
  const tallestBench = Math.max(...benches.map(bench => bench.height));
  // Bench rows never take the space the court needs.
  const benchScale = Math.min(1, Math.max(0, width - 8) / 2 / courtWidth, tallestBench ? height * 0.28 / tallestBench : 1);
  const bankHeight = tallestBench * benchScale;
  const availableHeight = height - (bankHeight ? bankHeight + 8 : 0);
  const scale = Math.min(width / courtWidth, Math.max(0, availableHeight) / fieldHeight);
  tickerViewport.style.setProperty('--ticker-scale', scale);
  tickerViewport.style.setProperty('--court-top', `${courtTop}px`);
  tickerViewport.style.setProperty('--crop-width', `${courtWidth * scale}px`);
  // The reserve for the next set keeps its place, so the court never jumps or changes its size.
  tickerViewport.style.setProperty('--crop-height', `${visible * scale}px`);
  tickerViewport.style.setProperty('--crop-reserve', `${(fieldHeight - visible) * scale}px`);
  for (const [side, bench] of benches.entries()) {
    const crop = benchFrames[side].parentElement;
    crop.style.setProperty('--bench-scale', benchScale);
    crop.style.setProperty('--bench-top', `${bench.top}px`);
    crop.style.width = `${courtWidth * benchScale}px`;
    crop.style.height = `${bench.visible * benchScale}px`;
    crop.style.marginBottom = `${(bench.height - bench.visible) * benchScale}px`;
  }
}

const fitViews = new ResizeObserver(() => {
  fitTicker();
  if (scoreViewport.clientWidth) {
    scoreViewport.style.setProperty('--score-scale', scoreViewport.clientWidth / scoreFrame.offsetWidth);
  }
});
fitViews.observe(tickerViewport);
fitViews.observe(scoreViewport);

function showTickerFrames(finished, detailConfirmed = false) {
  const available = tickerAddress && detailConfirmed && !finished
    && navigator.onLine && tickerAddress !== failedTickerAddress;
  tickerViewport.hidden = !available;
  scoreViewport.hidden = !available;
  tickerBenches.hidden = !available || !tickerCrop?.benches.some(bench => bench.height);
  for (const [frame, visible] of [[tickerFrame, !tickerViewport.hidden], [scoreFrame, !scoreViewport.hidden],
    ...benchFrames.map((frame, side) => [frame, !tickerBenches.hidden && Boolean(tickerCrop.benches[side].height)])]) {
    if (!visible) frame.removeAttribute('src');
    else if (frame.getAttribute('src') !== tickerAddress) frame.src = tickerAddress;
  }
}

function tickerLiveConfirmed(game, { reported, score, endedAt }, now = Date.now()) {
  if (endedAt || score?.finished) return false;
  const signals = [reported?.started ? reported.at : null, score?.at,
    game?.liveStatus === 'SAMS meldete Spielbeginn' ? game.liveChecked : null];
  return signals.some(at => {
    const age = now - Date.parse(at);
    return age >= 0 && age < 20 * 60_000;
  });
}

function updateFieldMode() {
  const canShowField = !tickerViewport.hidden || !el('savedLineup').hidden;
  const full = Boolean(fieldOnly && canShowField);
  el('dashboard').classList.toggle('fieldOnly', full);
  const button = el('fieldOnly');
  button.hidden = !canShowField;
  button.textContent = full ? 'Vollbild beenden' : 'Vollbild';
  button.setAttribute('aria-pressed', String(full));
}

function renderSavedLineup(teams, lineup, message) {
  const status = el('fieldSource');
  const container = el('savedLineup');
  container.replaceChildren();
  const squads = lineup?.teams?.map(courtAndBench);
  const confirmed = squads?.length === 2 && squads.every(Boolean);
  container.hidden = !message;
  el('fieldTitle').textContent = !message ? 'Live-Aufstellung' : confirmed ? 'Gespeicherte Aufstellung' : 'Spielaufstellung';
  status.hidden = !message;
  status.textContent = message ? confirmed
    ? `${message} Letzte bestätigte Aufstellung vom ${formatter.format(new Date(lineup.at))} Uhr · VBL-Ticker / SAMS Score.`
    : `${message} Für diese Partie liegt keine bestätigte Aufstellung vor.` : '';
  if (container.hidden) return;
  const field = document.createElement('div');
  field.className = 'savedCourt';
  const benches = document.createElement('div');
  benches.className = 'savedBenches';
  for (const [side, squad] of (confirmed ? squads : [null, null]).entries()) {
    const team = teams[side]?.name || (side ? 'Gast' : 'Heim');
    for (const [area, target] of [['court', field], ['bench', benches]]) {
      const group = document.createElement('div');
      group.className = area === 'court' ? 'savedHalf' : 'savedBench';
      group.setAttribute('aria-label', area === 'court' ? team : `Bank ${team}`);
      const heading = document.createElement('strong');
      heading.textContent = team;
      group.append(heading);
      const positions = document.createElement('div');
      positions.className = 'savedPlayers';
      const order = !squad ? [] : area === 'bench' ? squad.bench
        : (side ? [3, 2, 1, 4, 5, 0] : [0, 5, 4, 1, 2, 3]).map(i => squad.court[i]);
      for (const player of order) {
        const card = document.createElement('span');
        const number = document.createElement('b');
        number.textContent = player.number ?? '–';
        card.append(number, ' ', player.name);
        positions.append(card);
      }
      positions.classList.toggle('empty', !order.length);
      if (!order.length) positions.textContent = squad ? 'Bank leer' : 'Nicht bestätigt';
      group.append(positions);
      target.append(group);
    }
  }
  container.append(field, benches);
}

function renderField(teams = [], game, confirmation = {}) {
  const { squads, endedAt, lineup, reported, score } = confirmation;
  const ticker = el('fieldTicker');
  const tickerId = game?.tickerIds.length === 1 ? game.tickerIds[0] : null;
  tickerAddress = tickerId ? `https://www.vbl-ticker.de/detail/${tickerId}` : null;
  ticker.hidden = !tickerAddress;
  if (tickerAddress) ticker.href = tickerAddress;
  else ticker.removeAttribute('href');
  // A mapped UUID alone can still return the provider's overview before it opens the detail page.
  const detailConfirmed = Boolean(reported || lineup || score
    || (game?.liveStatus === 'SAMS meldete Spielbeginn' && Number.isFinite(Date.parse(game.liveChecked))));
  const requested = Boolean(tickerAddress) && requestedTickerAddress === tickerAddress;
  setTickerCrop(game, confirmation);
  showTickerFrames(endedAt, detailConfirmed || requested || tickerExpected(game));
  fitTicker();
  updateSetPicker(game, confirmation);
  const matchday = game?.date?.slice(0, 10) === berlinDay.format(new Date());
  const toggle = el('tickerFallback');
  toggle.hidden = tickerViewport.hidden && (!tickerAddress || Boolean(endedAt) || !navigator.onLine || !(detailConfirmed || matchday));
  toggle.textContent = tickerViewport.hidden ? 'Ticker laden' : 'Sicherung';
  const status = [detailConfirmed ? '' : 'Bitte prüfe kurz, ob der Ticker diese Partie zeigt.',
    game && kickoffPassed(game) && !lineup && !score && !read(pickedSetKey(game))
      ? 'Tippe oben den laufenden Satz an, dann wird das Feld größer.' : ''].filter(Boolean).join(' ');
  if (tickerViewport.hidden) {
    const message = endedAt ? 'Partie beendet.' : !tickerAddress || !detailConfirmed
      ? 'Für diese Partie ist keine Ticker-Detailansicht bestätigt.'
      : 'Ticker derzeit nicht verfügbar. Nicht live bestätigt.';
    renderSavedLineup(teams, lineup, message);
  } else {
    renderSavedLineup(teams);
    el('fieldTitle').textContent = 'Aufstellung im VBL-Ticker';
    el('fieldSource').hidden = !status;
    el('fieldSource').textContent = status;
  }
  el('scoreCard').hidden = !game && !tickerAddress;
  if (!game) {
    el('scoreHeading').textContent = 'Offizieller Spielstand';
    el('scoreFixture').hidden = true;
    el('scoreFixtureMeta').hidden = true;
    el('scoreFinal').hidden = true;
    el('finalSetRows').hidden = true;
    el('confirmedScore').textContent = '';
  }
  updateFieldMode();

  el('rosterPanel').hidden = !game;
  const timestamps = [...new Set((squads || []).filter(Boolean).map(squad => squad.at))];
  el('rosterSource').textContent = timestamps.length
    ? `Stand ${timestamps.map(at => formatter.format(new Date(at)) + ' Uhr').join(' / ')} · Offizieller VBL-Ticker / SAMS Score`
    : tickerViewport.hidden ? 'Für diese Begegnung wurde noch kein bestätigter Spieltagskader geladen.'
      : 'Der Kader wird automatisch nachgeladen. Bis dahin stehen alle Spieler links auf Feld und Bänken.';
  for (const [i, side] of ['home', 'away'].entries()) {
    const teamName = teams[i]?.name || (i ? 'Gast' : 'Heim');
    el(side + 'RosterTitle').textContent = teamName;
    const players = squads?.[i]?.players || [];
    const target = el(side + 'Bench');
    target.replaceChildren();
    if (!players.length) {
      const empty = document.createElement('li');
      empty.textContent = tickerViewport.hidden ? 'Kader noch nicht gemeldet' : 'Wird nachgeladen …';
      target.append(empty);
    }
    for (const player of [...players].sort((a, b) => Number(a.number) - Number(b.number))) {
      const card = document.createElement('li');
      card.className = 'player';
      const number = document.createElement('span');
      number.className = 'number';
      number.textContent = player.number || '–';
      const name = document.createElement('span');
      name.textContent = player.name;
      const role = [player.captain && '(K)', player.libero && '(L)'].filter(Boolean).join(' ');
      if (role) {
        const note = document.createElement('small');
        note.textContent = ` ${role}`;
        name.append(note);
      }
      card.append(number, name);
      target.append(card);
    }
  }
}

function scoreText(score) {
  if (!score) return '';
  const parts = [];
  if (score.sets) parts.push(`Sätze ${score.sets.join(':')}`);
  if (score.rows?.length) parts.push(score.rows.map((points, i) => `Satz ${i + 1} ${points.join(':')}`).join(' · '));
  else if (score.points) parts.push(`${score.setNumber ? 'Satz ' + score.setNumber : 'Punkte'} ${score.points.join(':')}`);
  return parts.join(' · ');
}

function showScoreState(game, league, teams, { final, endedAt, reported, score }) {
  const started = tickerLiveConfirmed(game, { reported, score, endedAt });
  const tickerVisible = !scoreViewport.hidden;
  const scheduled = !endedAt && !score && !reported?.started
    && game.date && game.date >= localKickoff(Date.now());
  el('scoreHeading').textContent = endedAt ? 'Spielstand beendet'
    : tickerVisible && started ? 'Spielstand live'
      : scheduled ? 'Spielbeginn'
      : tickerVisible ? 'VBL-Ticker' : 'Nicht live bestätigt';
  const display = el('scoreFinal');
  const fixture = el('scoreFixture');
  const meta = el('scoreFixtureMeta');
  fixture.hidden = meta.hidden = tickerVisible;
  fixture.textContent = teams.map(team => team.name).join(' – ');
  const date = scheduled ? dateLabel(game.date).split(' · ')[0] : dateLabel(game.date);
  meta.textContent = [league.name, date].join(' · ');
  const headline = endedAt ? final?.value.join(':') || 'Ergebnis noch nicht verfügbar'
    : scheduled ? `${game.date.slice(11)} Uhr`
      : score?.points ? score.points.join(':') : score?.sets ? `Sätze ${score.sets.join(':')}` : '';
  display.hidden = tickerVisible || !headline;
  display.textContent = headline;
  display.classList.toggle('words', !/^[\d:]+$/.test(headline));
  // Next to the live frame an older score of our own would contradict the running one.
  el('confirmedScore').hidden = tickerVisible;
  el('confirmedScore').textContent = tickerVisible ? score
    ? `Punkte direkt aus dem VBL-Ticker · Sicherung ${formatter.format(new Date(score.at))} Uhr`
    : 'Punkte direkt aus dem VBL-Ticker.' : score
    ? `Letzter bestätigter Stand · ${score.finished && score.rows?.length ? '' : scoreText(score) + ' · '}${score.source} · ${formatter.format(new Date(score.at))} Uhr`
    : scheduled ? 'Termin laut offiziellem Spielplan. Ein Spielstand folgt nach der ersten bestätigten Meldung.'
      : 'Für diese Begegnung wurden noch keine bestätigten Satzstände geladen.';
  const rows = el('finalSetRows');
  rows.replaceChildren();
  rows.hidden = tickerVisible || !score?.rows?.length || Boolean(endedAt && !score.finished);
  if (!rows.hidden) {
    for (const [i, points] of score.rows.entries()) {
      const row = document.createElement('li');
      const result = document.createElement('strong');
      result.textContent = points.join(':');
      row.append(`Satz ${i + 1} `, result);
      rows.append(row);
    }
  }
}

function renderFixtureField(league, game) {
  const teams = [league.teams[game.home], league.teams[game.away]];
  const report = game.tickerIds.length === 1 ? squadEntries[game.tickerIds[0]] : null;
  const key = `sge-confirmed-v1-${game.id}`;
  const previous = read(key);
  const confirmation = matchConfirmation(game, league.fetched, report, previous);
  if (JSON.stringify(confirmation) !== JSON.stringify(previous)) save(key, confirmation);
  renderField(teams, game, confirmation);
  showScoreState(game, league, teams, confirmation);
  const { final, endedAt } = confirmation;
  const status = final ? `Beendet · ${final.value.join(':')}` : endedAt
    ? 'Beendet – Ergebnis noch nicht verfügbar'
    : game.liveStatus === 'SAMS meldete Spielbeginn' && Number.isFinite(Date.parse(game.liveChecked))
      ? `SAMS meldete Spielbeginn (${formatter.format(new Date(game.liveChecked))} Uhr)`
      : confirmation.reported?.started || confirmation.score ? 'Läuft laut VBL-Ticker'
      : game.date && game.date > localKickoff(Date.now()) ? 'Angesetzt' : 'Kein offizielles Endergebnis';
  el('matchInfo').textContent = [league.name, league.season, `Spiel ${game.number}`, dateLabel(game.date), status].join(' · ');
  const source = el('resultSource');
  source.hidden = !final;
  source.textContent = final ? `${final.source} · ${formatter.format(new Date(final.at))} Uhr` : '';
  const conflicts = [...new Set([...(league.conflicts || []), ...confirmation.conflicts])];
  const warning = el('dataConflict');
  warning.hidden = !conflicts.length;
  warning.textContent = conflicts.length ? `Datenkonflikt. Der bestätigte Stand bleibt erhalten. Betroffen: ${conflicts.join(', ')}.` : '';
  return confirmation;
}

function render() {
  const found = findFixture(snapshot, selection);
  el('compareTable').replaceChildren();
  el('facts').replaceChildren();
  el('formTable').replaceChildren();
  el('formSource').textContent = '';
  el('currentMatch').hidden = !found;
  el('tabs').hidden = !found;
  showTab(found ? activeTab : 'briefing');
  el('sources').replaceChildren();
  el('venue').textContent = '';
  el('dataStatus').textContent = '';
  el('dataConflict').hidden = true;
  el('resultSource').hidden = true;
  el('notesSection').hidden = !found;
  el('streamPanel').hidden = !found;
  el('streamStatus').textContent = '';
  notesKey = null;
  if (!found) {
    renderField();
    el('matchTitle').textContent = 'Kommentatoren-Briefing';
    el('matchInfo').textContent = Object.keys(snapshot.leagues).length
      ? selection.videoId
        ? 'Dieser YouTube-Stream ist noch keiner Begegnung eindeutig zugeordnet. Unter „Spiel wechseln“ kannst du das Spiel im offiziellen Spielplan auswählen.'
        : 'Für diese Ticker-ID ist keine eindeutige offizielle Zuordnung verfügbar. Der offizielle Spielplan steht unter „Spiel wechseln“ bereit.'
      : 'Der offizielle Spielplan ist derzeit nicht verfügbar.';
    return;
  }
  const { league, game } = found;
  const ids = [game.home, game.away];
  const teams = ids.map(id => league.teams[id]);
  renderFixtureField(league, game);
  const videoId = confirmedStreamId(game);
  const stream = videoId && findFixture(snapshot, { videoId })?.game === game;
  const announcement = game.videoAnnouncement;
  const announced = !stream && announcement?.id && findFixture(snapshot, { videoId: announcement.id })?.game === game;
  const streamLink = el('streamLink');
  const official = game.source || league.sources?.[0];
  const options = (game.streamOptions || []).filter(option => /^[A-Za-z0-9_-]{11}$/.test(option?.id || '')
    && Number.isFinite(Date.parse(option.start)));
  const choices = el('streamOptions');
  choices.hidden = !options.length;
  choices.replaceChildren(...options.map(option => {
    const choice = document.createElement('a');
    choice.href = `https://www.youtube.com/watch?v=${option.id}`;
    choice.target = '_blank';
    choice.rel = 'noopener noreferrer';
    choice.textContent = `${option.title} · ${formatter.format(new Date(option.start))} Uhr ↗`;
    return choice;
  }));
  streamLink.hidden = !stream && !announced && (Boolean(options.length) || !official);
  if (stream || announced || official) streamLink.href = stream || announced
    ? `https://www.youtube.com/watch?v=${stream ? videoId : announcement.id}` : official;
  else streamLink.removeAttribute('href');
  streamLink.textContent = stream ? 'Dyn-Stream auf YouTube öffnen ↗'
    : announced ? 'Angekündigten Dyn-Stream öffnen ↗' : 'Offizielle Spielseite öffnen ↗';
  const streamStatus = stream
    ? Number.isFinite(Date.parse(game.youtube.checked))
      ? `Dyn-Zuordnung bestätigt am ${formatter.format(new Date(game.youtube.checked))} Uhr`
      : 'Dyn-Zuordnung aus dem gesicherten Spielplan.'
    : announced ? `Laut Streamprogramm ab ${announcement.start.slice(11, 16)} Uhr.`
      : options.length ? 'Mehrere passende Streams gefunden. Bitte selbst auswählen.'
      : game.streamConflict ? 'Widersprüchliche Stream-Zuordnung.' : 'Konkreter Dyn-Stream noch nicht im Datenstand.';
  const streamChecked = Date.parse(streamData?.checked);
  el('streamStatus').textContent = Number.isFinite(streamChecked)
    ? `${streamStatus} ${streamUnavailable ? 'Gesicherter Programmstand' : 'Letzter erfolgreicher Programmabruf'} vom ${formatter.format(new Date(streamChecked))} Uhr.`
    : `${streamStatus} Kein gesicherter Programmstand vorhanden.`;
  el('matchTitle').textContent = el('currentMatch').textContent = teams.map(team => team.name).join(' – ');
  el('venue').textContent = game.venue || 'Spielstätte offiziell nicht bestätigt';
  const age = Date.now() - Date.parse(league.fetched);
  const outdated = league.sourceOutage || feedUnavailable || !navigator.onLine || age > 8 * 3600000;
  const freshness = outdated ? 'Gesicherter VBL-Stand vom ' : 'Offizieller VBL-Datenabruf ';
  const availability = league.sourceOutage
    ? ` Offizielle VBL-Ligaquelle nicht erreichbar (${league.sourceOutage.reason}).`
    : outdated ? ' Neuere VBL-Daten sind derzeit nicht bestätigt.' : '';
  const alternate = league.fallback?.usedResults || league.fallback?.usedStandings
    ? ` Fehlende Angaben ergänzt aus Volley.de, Stand ${formatter.format(new Date(league.fallback.asOf))} Uhr.` : '';
  el('dataStatus').textContent = `${freshness}${formatter.format(new Date(league.fetched))} Uhr.${availability}${alternate} Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin.`;
  const schedules = ids.map(id => teamSchedule(league, game, id));
  const gameLabels = (fixtures, i, results) => fixtures.length ? fixtures.map(fixture => {
    const home = fixture.home === ids[i];
    const other = league.teams[home ? fixture.away : fixture.home].name;
    const score = results ? (home ? fixture.result : [...fixture.result].reverse()) : null;
    const date = dateLabel(fixture.date).replace(/\.\d{4}/, '.');
    return { label: `${results ? date.split(' · ')[0] : date} · ${other} (${home ? 'H' : 'A'})`,
      result: score?.join(':'), won: score?.[0] === 3, fromTicker: fixture.resultFromTicker };
  }) : ['Keine weiteren Begegnungen im offiziellen Spielplan'];
  const sportsHeading = document.createElement('h3');
  sportsHeading.className = 'srOnly';
  sportsHeading.textContent = 'Mannschaften und Saisonbilanz';
  el('compareTable').append(sportsHeading);
  const distance = drawTable(teams, [
    ['Heimatort', ...teams.map(team => team.city)],
    ['Entfernung zum Spielort', null, null],
    ['Tabellenplatz', ...teams.map(team => team.rank)],
    ['Tabellenpunkte', ...teams.map(team => team.points)],
    ['Absolvierte Spiele', ...teams.map(team => team.played)],
    ['Siege', ...teams.map(team => team.wins)],
    ['Niederlagen', ...teams.map(team => Number.isInteger(team.played) && Number.isInteger(team.wins) ? team.played - team.wins : null)],
    ['Trainerteam', ...teams.map(team => {
      const coaches = team.coaches?.filter(name => /\((?:Co-)?Trainer\)$/i.test(name));
      return coaches?.length ? coaches : null;
    })],
  ]);
  distance.parentElement.lastElementChild.dataset.trainerteam = '';
  for (const [i, team] of teams.entries()) {
    distanceLabel(team, league.locations[game.venueSource], distance.cells[i + 1], selection);
  }
  const heading = document.createElement('h3');
  heading.className = 'srOnly';
  heading.textContent = 'Gesprächsstoff';
  el('facts').append(heading);
  const history = schedules.map((item, i) => item.past.length
    ? gameLabels(item.past, i, true) : 'Noch kein abgeschlossenes Ligaspiel vor diesem Termin');
  const formRow = drawTable(teams, [
    ['Form', null, null],
    ['Letzte fünf Ligaspiele, neuestes zuerst', ...history],
    ['Nächste zwei Begegnungen', ...schedules.map((item, i) => gameLabels(item.next, i, false))],
    ['Tabelle', ...teams.map(team => Number.isInteger(team.rank)
      ? `Platz ${team.rank} · ${team.points} Punkte · ${team.played} Spiele` : null)],
  ], 'formTable').parentElement.rows[0];
  formRow.cells[0].className = 'srOnly';
  for (const [i, results] of history.entries()) {
    const cell = formRow.cells[i + 1];
    if (!Array.isArray(results)) { cell.textContent = '–'; continue; }
    const strip = document.createElement('div');
    strip.className = 'formStrip';
    strip.setAttribute('role', 'img');
    strip.setAttribute('aria-label', `Neuestes Spiel zuerst: ${results.map(item => item.won ? 'Sieg' : 'Niederlage').join(', ')}`);
    for (const item of results) {
      const mark = document.createElement('i');
      mark.textContent = item.won ? 'S' : 'N';
      if (!item.won) mark.className = 'lost';
      strip.append(mark);
    }
    cell.replaceChildren(strip);
  }
  const tickerResults = schedules.some(item => item.past.some(entry => entry.resultFromTicker));
  el('formSource').textContent = [`Tabelle vom ${formatter.format(new Date(league.fetched))} Uhr.`,
    league.sourceOutage ? 'Neuere Tabelle derzeit nicht abrufbar.' : '',
    tickerResults ? '* Endstand aus dem Ticker, noch nicht in der Tabelle.' : ''].filter(Boolean).join(' ');
  const dossier = ids.map(id => teamBriefing[league.season]?.[id]);
  drawTable(teams, [
    ['MVP-Spitze', ...teams.map(team => team.mvp?.[0])],
    ['Erster Zweitliga-Aufstieg oder Einstieg', ...teams.map((team, i) => {
      if (dossier[i]?.promotion) return [dossier[i].promotion];
      const earliest = team.history?.at(-1);
      return earliest
        ? [{ label: `Erster Aufstieg offen · Früheste belegte Archivteilnahme: ${earliest.title}`, url: earliest.url }]
        : 'Erster Aufstieg bisher ohne belegtes Jahr';
    })],
    ['Zweitliga-Abschlussplätze im Archiv', ...teams.map(team => team.history?.length
      ? team.history.map(item => `${shortLeague(item.title)} · Platz ${item.rank}`) : null)],
  ], 'facts');
  link('VBL-Spielplan', league.sources[0]);
  link('VBL-Tabelle', league.sources[1]);
  link('VBL-Spielplan (CSV)', league.sources[2]);
  link('Volley.de · Vergleichstabelle', league.fallback?.standingsSource);
  link('Volley.de · Vergleichsergebnisse', league.fallback?.resultsSource);
  link('Offizielle Spieldetails', game.source);
  if (announced) link('Quelle zur Streamankündigung', announcement.source);
  link('Spielstätte', game.venueSource);
  link('SAMS-Spielbericht', game.report);
  const historySources = new Map(teams.flatMap(team => (team.history || []).map(item => [item.url, item.title])));
  for (const [url, title] of historySources) link(`VBL-Archiv ${title}`, url);
  for (const team of teams) {
    link(`Teamprofil ${team.name}`, team.source);
    if (team.mvpSource && ![...el('sources').children].some(a => a.href === team.mvpSource)) link('Offizielle MVP-Wertung', team.mvpSource);
  }
  if (teams.some(team => team.point)) {
    link('Ortskoordinaten © GeoNames', 'https://www.geonames.org/');
    link('Straßendaten © OpenStreetMap', 'https://www.openstreetmap.org/copyright');
  }
  const nextNotesKey = `sge-notes-fixture-${league.season}-${game.id}`;
  const oldKeys = [...game.tickerIds, `vbl-${game.number}`];
  const previous = oldKeys.map(id => read(`sge-notes-${id}`)).find(value => typeof value === 'string');
  if (el('notes').dataset.key !== nextNotesKey) {
    el('notes').value = read(nextNotesKey, previous || '');
    el('notes').dataset.key = nextNotesKey;
    el('notesStatus').textContent = 'Notizen werden in diesem Browser gespeichert.';
  }
  notesKey = nextNotesKey;
}

const tabKey = 'sge-tab-v1';
const tabs = [...el('tabs').children];
let activeTab = tabs.some(tab => tab.dataset.tab === read(tabKey)) ? read(tabKey) : 'squad';

function showTab(name) {
  for (const tab of tabs) {
    const active = tab.dataset.tab === name;
    tab.setAttribute('aria-selected', String(active));
    tab.tabIndex = active ? 0 : -1;
    el(`panel-${tab.dataset.tab}`).hidden = !active;
  }
  fitPanel();
}

// Each tab is sized to the space below the score, so that nothing has to be scrolled during a match.
const panelArea = document.querySelector('.ticker');
function fitPanel() {
  const panel = panelArea.querySelector('[role="tabpanel"]:not([hidden])');
  if (!panel || !panelArea.clientHeight) return;
  panel.style.zoom = '';
  // Phones scroll the page, and iPadOS enlarges the page when a scaled text field gets the focus.
  if (panel.id === 'panel-notes' || getComputedStyle(panelArea).overflowY === 'visible') return;
  for (let percent = 115; percent >= 80; percent -= 5) {
    panel.style.zoom = percent / 100;
    if (panelArea.scrollHeight <= panelArea.clientHeight) return;
  }
}
const panelObserver = new ResizeObserver(fitPanel);
panelObserver.observe(panelArea);
for (const panel of panelArea.children) panelObserver.observe(panel.firstElementChild);

function chooseTab(tab) {
  activeTab = tab.dataset.tab;
  save(tabKey, activeTab);
  showTab(activeTab);
  panelArea.scrollTop = 0;
}

for (const [index, tab] of tabs.entries()) {
  tab.onclick = () => chooseTab(tab);
  tab.onkeydown = event => {
    const target = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (target === undefined) return;
    event.preventDefault();
    const next = tabs[(target + tabs.length) % tabs.length];
    next.focus();
    chooseTab(next);
  };
}

function rememberMatch(value) {
  const url = new URL(location.href);
  url.searchParams.delete('spiel');
  url.searchParams.delete('begegnung');
  url.searchParams.delete('ansicht');
  url.searchParams.delete('stand');
  if (value?.fixture) url.searchParams.set('begegnung', value.fixture);
  else if (value) url.searchParams.set('spiel', value.url || `https://youtu.be/${value.videoId}`);
  if (value && fieldOnly) url.searchParams.set('ansicht', 'feld');
  history.replaceState(history.state, '', url);
}

async function restoreMatch() {
  const params = new URLSearchParams(location.search);
  const value = params.get('spiel') || params.get('begegnung');
  if (!value) return refreshSnapshot();
  try {
    await open(parseMatchLink(value), params.get('ansicht') === 'feld');
  } catch (error) {
    el('startError').textContent = error.message;
  }
}

async function open(value, fullscreen = false) {
  if (!findFixture(snapshot, value)) await refreshSnapshot();
  const found = findFixture(snapshot, value);
  if (!found) {
    el('startError').textContent = value.videoId
      ? 'Der YouTube-Stream fehlt im verfügbaren Datenstand oder ist mehrdeutig. Bitte wähle das Spiel aus der Liste.'
      : 'Im verfügbaren VBL-Spielplan ist keine eindeutige Begegnung zugeordnet.';
    return;
  }
  selection = { fixture: found.game.id };
  fieldOnly = fullscreen;
  rememberMatch(selection);
  el('startError').textContent = '';
  el('start').hidden = true;
  el('changeGame').hidden = false;
  el('dashboard').hidden = false;
  panelArea.scrollTop = 0;
  render();
  refreshSnapshot();
  refreshMatchSquads();
}

el('startForm').onsubmit = event => {
  event.preventDefault();
  try {
    open(parseMatchLink(el('startInput').value));
  } catch (error) {
    el('startError').textContent = error.message;
  }
};
el('league').onchange = updateLeagueFixtureList;
el('leagueFixture').onchange = () => { el('openLeagueFixture').disabled = !el('leagueFixture').value; };
el('openLeagueFixture').onclick = () => open({ fixture: el('leagueFixture').value });
function toggleFieldOnly() {
  fieldOnly = !fieldOnly;
  updateFieldMode();
  rememberMatch(selection);
}

function repaintField() {
  const active = selection && findFixture(snapshot, selection);
  if (active) renderFixtureField(active.league, active.game);
}

window.addEventListener('offline', repaintField);
window.addEventListener('online', () => {
  clearTimeout(tickerRetry);
  failedTickerAddress = null;
  repaintField();
});
el('tickerFallback').onclick = () => {
  clearTimeout(tickerRetry);
  const loading = tickerViewport.hidden;
  requestedTickerAddress = loading ? tickerAddress : null;
  failedTickerAddress = loading ? null : tickerAddress;
  repaintField();
};
for (const frame of [tickerFrame, ...benchFrames, scoreFrame]) {
  frame.addEventListener('error', () => {
    if (!tickerAddress || frame.getAttribute('src') !== tickerAddress) return;
    const failed = tickerAddress;
    failedTickerAddress = failed;
    repaintField();
    clearTimeout(tickerRetry);
    tickerRetry = setTimeout(() => {
      if (tickerAddress !== failed || failedTickerAddress !== failed || !navigator.onLine) return;
      failedTickerAddress = null;
      repaintField();
    }, tickerRetryDelay);
  });
}
el('fieldOnly').onclick = toggleFieldOnly;
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && fieldOnly) toggleFieldOnly();
});
el('changeGame').onclick = () => {
  clearTimeout(tickerRetry);
  tickerAddress = null;
  failedTickerAddress = null;
  requestedTickerAddress = null;
  fieldOnly = false;
  showTickerFrames();
  updateFieldMode();
  selection = null;
  el('currentMatch').hidden = true;
  rememberMatch(null);
  notesKey = null;
  el('dashboard').hidden = true;
  el('changeGame').hidden = true;
  el('start').hidden = false;
  updateFixtureList();
  const target = !el('openNext').disabled ? 'openNext'
    : el('favoriteLeague').value ? 'favoriteTeam' : 'favoriteLeague';
  el(target).focus();
};
el('notes').oninput = () => {
  if (!notesKey) return;
  el('notesStatus').textContent = save(notesKey, el('notes').value) ? 'Lokal gespeichert.' : 'Lokale Speicherung ist in diesem Browser nicht verfügbar.';
};
el('refresh').onclick = () => {
  clearTimeout(tickerRetry);
  failedTickerAddress = null;
  repaintField();
  refreshMatchSquads();
  refreshSnapshot();
};
el('favoriteLeague').onchange = () => {
  favoriteTeam = el('favoriteLeague').value;
  save(favoriteTeamKey, favoriteTeam);
  updateTeamOptions();
};
el('favoriteTeam').onchange = () => {
  favoriteTeam = el('favoriteTeam').value || el('favoriteLeague').value;
  save(favoriteTeamKey, favoriteTeam);
  updateFixtureList();
};
updateLeagueOptions();
restoreMatch();
setInterval(refreshSnapshot, 5 * 60 * 1000);
document.addEventListener('visibilitychange', () => {
  if (document.hidden) return;
  if (!selection) updateFixtureList();
  refreshMatchSquads();
  refreshSnapshot();
});
refreshMatchSquads();
setInterval(() => {
  if (document.hidden) return;
  if (!selection) updateFixtureList();
  refreshMatchSquads();
}, 60_000);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('./sw.js').catch(() => {});
