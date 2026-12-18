import { teamBriefing } from './team-briefing.js';
import { airDistance, applySouthFallback, confirmedHigherAppearances, confirmedStreamId, courtAndBench, defaultTeam, findFixture, matchConfirmation, newestSnapshots, parseMatchLink, teamFixtures, teamSchedule } from './match-data.js';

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
let snapshot = officialSnapshot;
let southFallback;
let feedUnavailable = false;
let request;
let selection;
let notesKey;
let routes = Promise.resolve();

async function download(url) {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 6500);
  try {
    const response = await fetch(url, { cache: 'no-store', signal: controller.signal });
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
  request = Promise.all([feeds, fallback]).then(([results, alternate]) => {
    southFallback = alternate;
    const incoming = results.map(result => result.value);
    feedUnavailable = !Object.keys(newestSnapshots(incoming).leagues).length;
    officialSnapshot = newestSnapshots([officialSnapshot, read(stored), ...incoming]);
    save(stored, officialSnapshot);
    snapshot = applySouthFallback(officialSnapshot, southFallback);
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
let squadUnavailable = false;

function refreshMatchSquads() {
  const match = selection && findFixture(snapshot, selection)?.game;
  if (squadRequest || match?.tickerIds.length !== 1) return;
  const paths = ['./match-squads.json'];
  if (location.origin === 'https://hichilli.github.io') {
    paths.push('https://raw.githubusercontent.com/HiChilli/SGE-MatchCenter/main/match-squads.json');
  }
  const query = `?ts=${Date.now()}`;
  squadRequest = Promise.allSettled(paths.map(path => download(path + query))).then(results => {
    squadUnavailable = results.every(result => !result.value?.matches);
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

function updateFixtureList() {
  const now = new Date();
  const label = el('todayDate');
  label.dateTime = berlinDay.format(now);
  label.textContent = headerDate.format(now);
  label.hidden = false;

  const team = el('favoriteTeam').value;
  const fixtures = teamFixtures(snapshot, team).filter(({ game }) => game.date);
  const kickoff = localKickoff(now);
  const name = ({ league, game }) => `${league.teams[game.home].name} – ${league.teams[game.away].name} · ${dateLabel(game.date)}`;
  const byDate = (a, b) => a.game.date.localeCompare(b.game.date);
  const upcoming = fixtures.filter(({ game }) => !game.result && game.date >= kickoff).sort(byDate);
  const next = upcoming[0];
  const openNext = el('openNext');
  el('nextFixture').textContent = next ? name(next)
    : team ? 'Kein nächstes Spiel im verfügbaren Spielplan.'
      : el('favoriteLeague').value ? 'Bitte eine Mannschaft wählen.' : 'Bitte zuerst eine Liga wählen.';
  openNext.disabled = !next;
  openNext.onclick = next ? () => open({ fixture: next.game.id }) : null;

  const past = fixtures.filter(({ game }) => game.result || game.date < kickoff).sort((a, b) => byDate(b, a));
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
      }
    }
    list.append(item);
  }
  cell.append(list);
}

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
  const from = team.pointBasis || 'Vereins-PLZ';
  const fallback = `ca. ${airDistance(team.point, venue.point)} km · Luftlinie (${from} → Spielstätte)`;
  const coordinates = [team.point, venue.point].map(point => [...point].reverse().join(',')).join(';');
  const key = `sge-route-${coordinates}`;
  const cached = read(key);
  const showRoad = km => { cell.textContent = `ca. ${km} km · Straße (${from} → Spielstätte)`; };
  cell.textContent = fallback;
  if (cached && Date.now() - cached.at < 30 * 86400000) {
    showRoad(cached.km);
    return;
  }
  routes = routes.then(async () => {
    if (selection !== capturedSelection || !cell.isConnected) return;
    const value = await download(`https://routing.openstreetmap.de/routed-car/route/v1/driving/${coordinates}?overview=false&steps=false`);
    const meters = value.routes?.[0]?.distance;
    if (value.code === 'Ok' && Number.isFinite(meters) && meters >= 0) {
      const km = Math.round(meters / 1000);
      save(key, { km, at: Date.now() });
      if (selection === capturedSelection && cell.isConnected) showRoad(km);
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
const tickerBenches = el('tickerBenches');
const benchFrames = [el('homeBenchTicker'), el('awayBenchTicker')];
const scoreViewport = el('scoreViewport');
const scoreFrame = el('scoreTicker');
const courtWidth = 380;
const courtWithTeamBars = 562;
const benchRowHeight = 93;
const setRowHeight = 28;
let courtCrop = { top: 350, height: 1404 };
let benchCrops = [];

function fitTicker() {
  const { clientWidth: width, clientHeight: height } = tickerViewport;
  if (!width || !height) return;
  const maxBenchHeight = Math.max(0, ...benchCrops.map(bench => bench.height));
  const benchSlotHeight = maxBenchHeight ? Math.max(2 * benchRowHeight, maxBenchHeight) : 0;
  const benchScale = benchSlotHeight ? Math.min(Math.max(0, width - 8) / 2 / courtWidth, height * 0.30 / benchSlotHeight, 1) : 0;
  const benchHeight = benchSlotHeight * benchScale;
  const availableHeight = height - (benchHeight ? benchHeight + 8 : 0);
  const scale = Math.min(width / courtWidth, availableHeight / courtCrop.height);
  tickerViewport.style.setProperty('--ticker-scale', scale);
  tickerViewport.style.setProperty('--court-top', `${courtCrop.top}px`);
  tickerViewport.style.setProperty('--crop-width', `${courtWidth * scale}px`);
  tickerViewport.style.setProperty('--crop-height', `${courtCrop.height * scale}px`);
  tickerViewport.style.setProperty('--bench-scale', benchScale);
  tickerBenches.style.height = `${benchHeight}px`;
  for (const [i, bench] of benchCrops.entries()) {
    const window = benchFrames[i].parentElement;
    window.style.setProperty('--bench-top', `${bench.top}px`);
    window.style.width = `${courtWidth * benchScale}px`;
    window.style.height = `${bench.height * benchScale}px`;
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

function showTickerFrames(hideLive, finished) {
  tickerViewport.hidden = !tickerAddress || hideLive;
  tickerBenches.hidden = tickerViewport.hidden || !benchCrops.length;
  scoreViewport.hidden = tickerViewport.hidden || Boolean(finished);
  for (const [frame, visible] of [
    [tickerFrame, !tickerViewport.hidden], [scoreFrame, !scoreViewport.hidden],
    ...benchFrames.map((frame, i) => [frame, !tickerBenches.hidden && Boolean(benchCrops[i]?.height)]),
  ]) {
    if (!visible || !tickerAddress) frame.removeAttribute('src');
    else if (frame.getAttribute('src') !== tickerAddress) frame.src = tickerAddress;
  }
}

function setTickerCrops(game, { lineup, reported, score, endedAt }) {
  const beforeKickoff = !endedAt && !score && !reported?.started
    && game?.date && localKickoff(Date.now()) < game.date;
  scoreViewport.style.setProperty('--score-height', beforeKickoff ? 248 : 370);
  // The original desktop ticker places the first bank 30px below its header.
  // A started match has one extra 28px header row for each set shown.
  const setCount = score?.rows?.length || score?.setNumber || lineup?.setNumber || game?.setScores?.length;
  const benchSizes = beforeKickoff
    ? reported?.teams?.map(team => team.players?.length)
    : lineup?.teams?.map(team => team.bench?.length);
  const known = benchSizes?.length === 2 && benchSizes.every(Number.isInteger)
    && (beforeKickoff || (Number.isInteger(setCount) && setCount >= 1 && setCount <= 5 && (endedAt || score?.setNumber === lineup?.setNumber)));
  if (!known) {
    courtCrop = { top: 350, height: 1404 };
    benchCrops = [];
    return;
  }
  // The live header is 18px taller than the finished header at the same set count.
  const live = !beforeKickoff && !endedAt;
  const homeTop = beforeKickoff ? 363 : (live ? 422 : 404) + setCount * setRowHeight;
  const [homeHeight, awayHeight] = benchSizes.map(size => Math.ceil(size / 6) * benchRowHeight);
  const courtTop = homeTop + homeHeight + 21;
  // The original frame can add its next set row before our score snapshot catches up.
  const liveSetSpace = live && setCount < 5 ? setRowHeight : 0;
  courtCrop = { top: courtTop, height: courtWithTeamBars + liveSetSpace };
  benchCrops = [
    { top: homeTop, height: homeHeight ? homeHeight + liveSetSpace : 0 },
    { top: courtTop + courtWithTeamBars + 21, height: awayHeight ? awayHeight + liveSetSpace : 0 },
  ];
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
  container.hidden = !message || !confirmed;
  el('fieldTitle').textContent = !message ? 'Live-Aufstellung' : confirmed ? 'Gespeicherte Aufstellung' : 'Spielaufstellung';
  status.hidden = !message;
  status.textContent = message ? confirmed
    ? `${message} Letzte bestätigte Aufstellung vom ${formatter.format(new Date(lineup.at))} Uhr · VBL-Ticker / SAMS Score.`
    : `${message} Für diese Partie liegt keine bestätigte Aufstellung vor.` : '';
  if (container.hidden) return;
  for (const [area, label] of [['court', 'Auf dem Feld'], ['bench', 'Bank']]) {
    const row = document.createElement('div');
    row.className = 'savedLineupRow';
    for (const [side, squad] of squads.entries()) {
      const group = document.createElement('div');
      const heading = document.createElement('h3');
      heading.textContent = `${teams[side]?.name || (side ? 'Gast' : 'Heim')} · ${label}`;
      const players = document.createElement('ul');
      for (const player of squad[area]) {
        const item = document.createElement('li');
        item.textContent = [player.number, player.name].filter(value => value != null && value !== '').join(' ');
        players.append(item);
      }
      if (!squad[area].length) {
        const empty = document.createElement('li');
        empty.textContent = 'Bank leer';
        players.append(empty);
      }
      group.append(heading, players);
      row.append(group);
    }
    container.append(row);
  }
}

function renderField(teams = [], game, confirmation = {}) {
  const { squads, endedAt, lineup, score, reported } = confirmation;
  const ticker = el('fieldTicker');
  const tickerId = game?.tickerIds.length === 1 ? game.tickerIds[0] : null;
  const vblId = selection?.region === 'vbl' ? selection.id : tickerId;
  tickerAddress = vblId ? `https://www.vbl-ticker.de/detail/${vblId}` : null;
  const tickerUrl = tickerAddress || selection?.url;
  ticker.hidden = !tickerUrl;
  if (tickerUrl) ticker.href = tickerUrl;
  setTickerCrops(game, confirmation);
  const latest = Math.max(...[score?.at, lineup?.at, reported?.score?.at]
    .map(Date.parse).filter(Number.isFinite));
  const underway = game?.date && game.date <= localKickoff(Date.now() - 3 * 60_000);
  const stale = underway && Date.now() - latest > 20 * 60_000;
  const interrupted = !navigator.onLine || squadUnavailable || (!endedAt && stale);
  const fieldMessage = interrupted ? 'Live-Aufstellung derzeit unterbrochen oder nicht bestätigt.'
    : !tickerAddress ? 'Kein offizieller Ticker für diese Partie verfügbar.' : '';
  showTickerFrames(Boolean(fieldMessage), endedAt);
  fitTicker();
  renderSavedLineup(teams, lineup, fieldMessage);
  el('scoreCard').hidden = !game && !tickerAddress;
  if (!game) {
    el('scoreHeading').textContent = 'Offizieller Spielstand';
    el('scoreFinalFixture').hidden = true;
    el('scoreFinal').hidden = true;
    el('finalSetRows').hidden = true;
    el('confirmedScore').textContent = '';
  }
  updateFieldMode();

  el('rosterPanel').hidden = !game;
  const rosterLink = el('rosterTickerLink');
  rosterLink.hidden = !tickerAddress;
  if (tickerAddress) rosterLink.href = tickerAddress;
  else rosterLink.removeAttribute('href');
  const timestamps = [...new Set((squads || []).filter(Boolean).map(squad => squad.at))];
  el('rosterSource').textContent = timestamps.length
    ? `Letzter bestätigter Stand · Offizieller VBL-Ticker / SAMS Score · ${timestamps.map(at => formatter.format(new Date(at)) + ' Uhr').join(' / ')}`
    : 'Für diese Begegnung wurde noch kein bestätigter Spieltagskader geladen.';
  for (const [i, side] of ['home', 'away'].entries()) {
    const teamName = teams[i]?.name || (i ? 'Gast' : 'Heim');
    el(side + 'RosterTitle').textContent = teamName;
    const players = squads?.[i]?.players || [];
    const target = el(side + 'Bench');
    target.replaceChildren();
    if (!players.length) {
      const empty = document.createElement('li');
      empty.textContent = 'Kader noch nicht gemeldet';
      target.append(empty);
    }
    for (const player of [...players].sort((a, b) => Number(a.number) - Number(b.number))) {
      const card = document.createElement('li');
      card.className = 'player';
      const number = document.createElement('span');
      number.className = 'number';
      number.textContent = player.number || '–';
      if (player.captain) number.textContent += ' (K)';
      card.append(number, `${player.name}${player.libero ? ' (L)' : ''}`);
      target.append(card);
    }
  }
  if (game) renderConfirmedScore(confirmation.score);
}

function scoreText(score) {
  if (!score) return '';
  const parts = [];
  if (score.sets) parts.push(`Sätze ${score.sets.join(':')}`);
  if (score.rows?.length) parts.push(score.rows.map((points, i) => `Satz ${i + 1} ${points.join(':')}`).join(' · '));
  else if (score.points) parts.push(`${score.setNumber ? 'Satz ' + score.setNumber : 'Punkte'} ${score.points.join(':')}`);
  return parts.join(' · ');
}

function renderConfirmedScore(score) {
  el('confirmedScore').textContent = score
    ? `Letzter bestätigter Stand · ${score.finished && score.rows?.length ? '' : scoreText(score) + ' · '}${score.source} · ${formatter.format(new Date(score.at))} Uhr`
    : 'Für diese Begegnung wurden noch keine bestätigten Satzstände geladen.';

}

function showScoreState(game, league, teams, { final, endedAt, reported, score }) {
  const startedAt = reported?.started ? reported.at
    : game.liveStatus === 'SAMS meldete Spielbeginn' ? game.liveChecked : null;
  const age = Date.now() - Date.parse(startedAt);
  const started = Number.isFinite(age) && age >= 0 && age < 20 * 60 * 1000;
  el('scoreHeading').textContent = endedAt ? 'Spielstand beendet'
    : !scoreViewport.hidden && started ? 'Spielstand live'
      : score ? 'Spielstand zuletzt bestätigt' : 'Spielstand noch nicht bestätigt';
  const display = el('scoreFinal');
  const fixture = el('scoreFinalFixture');
  fixture.hidden = !endedAt;
  fixture.textContent = [teams.map(team => team.name).join(' – '), league.name, dateLabel(game.date)].join(' · ');
  display.hidden = !endedAt;
  display.textContent = final ? final.value.join(':') : endedAt ? 'Ergebnis noch nicht verfügbar' : '';
  const rows = el('finalSetRows');
  rows.replaceChildren();
  rows.hidden = !(endedAt && score?.finished && score.rows?.length);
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

function updateMatchdayCoaches(teams, { lineup, reported }) {
  const row = el('compareTable').querySelector('[data-trainerteam]');
  if (!row) return;
  for (const [i, team] of teams.entries()) {
    const source = reported?.teams?.[i];
    const current = source?.staff?.length ? source.staff : lineup?.teams?.[i]?.staff;
    const at = source?.staff?.length ? reported.at : lineup?.at;
    const cell = row.cells[i + 1];
    cell.replaceChildren();
    const matchday = current?.length ? [`Spieltagsmeldung · SAMS Score · ${formatter.format(new Date(at))} Uhr`, ...current] : [];
    const profile = team.coaches?.length
      ? [`VBL-Teamprofil · ${formatter.format(new Date(team.checked))}`, ...team.coaches] : [];
    const values = [...matchday, ...profile];
    listCell(cell, values.length ? values : null);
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
  updateMatchdayCoaches(teams, confirmation);
  const { final, endedAt } = confirmation;
  const status = final ? `Beendet · ${final.value.join(':')}` : endedAt
    ? 'Beendet – Ergebnis noch nicht verfügbar'
    : game.liveStatus === 'SAMS meldete Spielbeginn' && Number.isFinite(Date.parse(game.liveChecked))
      ? `SAMS meldete Spielbeginn (${formatter.format(new Date(game.liveChecked))} Uhr)`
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
  el('sources').replaceChildren();
  el('venue').textContent = '';
  el('dataStatus').textContent = '';
  el('dataConflict').hidden = true;
  el('resultSource').hidden = true;
  el('notesSection').hidden = !found;
  el('streamPanel').hidden = !found;
  notesKey = null;
  if (selection.url) link('Offizieller Ticker', selection.url);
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
  const confirmation = renderFixtureField(league, game);
  const videoId = confirmedStreamId(game);
  const stream = videoId && findFixture(snapshot, { videoId })?.game === game;
  const streamLink = el('streamLink');
  const official = game.source || (game.tickerIds.length === 1
    ? `https://www.vbl-ticker.de/detail/${game.tickerIds[0]}` : null);
  streamLink.hidden = !stream && !official;
  if (stream || official) streamLink.href = stream ? `https://www.youtube.com/watch?v=${videoId}` : official;
  else streamLink.removeAttribute('href');
  streamLink.textContent = stream ? 'Dyn-Stream auf YouTube öffnen ↗' : 'Offizielle Spielseite öffnen ↗';
  el('streamStatus').textContent = stream
    ? Number.isFinite(Date.parse(game.youtube.checked))
      ? `Dyn-Zuordnung bestätigt am ${formatter.format(new Date(game.youtube.checked))} Uhr`
      : 'Dyn-Zuordnung aus dem gesicherten Spielplan.'
    : 'Konkreter Dyn-Stream noch nicht bestätigt.';
  el('matchTitle').textContent = teams.map(team => team.name).join(' – ');
  el('venue').textContent = game.venue || 'Spielstätte offiziell nicht bestätigt';
  const age = Date.now() - Date.parse(league.fetched);
  const outdated = feedUnavailable || !navigator.onLine || age > 8 * 3600000;
  const freshness = outdated ? 'Gesicherter VBL-Stand vom ' : 'Offizieller VBL-Datenabruf ';
  const availability = outdated ? ' Neuere VBL-Daten sind derzeit nicht bestätigt.' : '';
  const alternate = league.fallback?.usedResults || league.fallback?.usedStandings
    ? ` Fehlende Angaben ergänzt aus Volley.de, Stand ${formatter.format(new Date(league.fallback.asOf))} Uhr.` : '';
  el('dataStatus').textContent = `${freshness}${formatter.format(new Date(league.fetched))} Uhr.${availability}${alternate} Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin.`;
  const schedules = ids.map(id => teamSchedule(league, game, id));
  const gameLabels = (fixtures, i, results) => fixtures.length ? fixtures.map(fixture => {
    const home = fixture.home === ids[i];
    const other = league.teams[home ? fixture.away : fixture.home].name;
    const score = results ? (home ? fixture.result : [...fixture.result].reverse()) : null;
    const date = dateLabel(fixture.date);
    return { label: `${results ? date.split(' · ')[0] : date} · ${other} (${home ? 'H' : 'A'})`,
      result: score?.join(':'), won: score?.[0] === 3 };
  }) : ['Keine weiteren Begegnungen im offiziellen Spielplan'];
  const sportsHeading = document.createElement('h3');
  sportsHeading.textContent = 'Tabelle und Saisonbilanz';
  el('compareTable').append(sportsHeading);
  const distance = drawTable(teams, [
    ['Heimatort', ...teams.map(team => team.city)],
    ['Entfernung zum Spielort', null, null],
    ['Tabellenplatz', ...teams.map(team => team.rank)],
    ['Tabellenpunkte', ...teams.map(team => team.points)],
    ['Absolvierte Spiele', ...teams.map(team => team.played)],
    ['Siege', ...teams.map(team => team.wins)],
    ['Niederlagen', ...teams.map(team => Number.isInteger(team.played) && Number.isInteger(team.wins) ? team.played - team.wins : null)],
    ['Siegquote', ...teams.map(team => Number.isInteger(team.wins) && Number.isInteger(team.played)
      ? team.played ? `${(100 * team.wins / team.played).toLocaleString('de-DE', { maximumFractionDigits: 1 })} %` : 'Noch kein Spiel' : null)],
    ['Heimbilanz', ...schedules.map(item => item.home)],
    ['Auswärtsbilanz', ...schedules.map(item => item.away)],
    ['Trainerteam', null, null],
  ]);
  distance.parentElement.lastElementChild.dataset.trainerteam = '';
  updateMatchdayCoaches(teams, confirmation);
  for (const [i, team] of teams.entries()) {
    distanceLabel(team, league.locations[game.venueSource], distance.cells[i + 1], selection);
  }
  const heading = document.createElement('h3');
  heading.textContent = 'Spielplan und Gesprächsstoff';
  el('facts').append(heading);
  const dossier = ids.map(id => teamBriefing[league.season]?.[id]);
  const cutoff = [game.date?.slice(0, 10), berlinDay.format(new Date())].filter(Boolean).sort()[0];
  drawTable(teams, [
    ['Letzte fünf Ligaspiele', ...schedules.map((item, i) => gameLabels(item.past, i, true))],
    ['Nächste zwei Begegnungen', ...schedules.map((item, i) => gameLabels(item.next, i, false))],
    ['Verein', ...teams.map(team => team.club)],
    ['MVP-Spitze (laufende Saison)', ...teams.map(team => team.mvp?.length ? team.mvp : null)],
    ['Größte im veröffentlichten Kader', ...teams.map(team => team.tallest?.length ? team.tallest : null)],
    ['Erster Zweitliga-Aufstieg oder Einstieg', ...teams.map((team, i) => {
      if (dossier[i]?.promotion) return [dossier[i].promotion];
      const earliest = team.history?.at(-1);
      return earliest
        ? [{ label: `Erster Aufstieg offen · Früheste belegte Archivteilnahme: ${earliest.title}`, url: earliest.url }]
        : 'Erster Aufstieg bisher ohne belegtes Jahr';
    })],
    ['Belegte Einsätze in höheren Ligen', ...teams.map((team, i) => {
      const confirmed = dossier[i]?.higherLeague?.filter(item => item.date < cutoff) || [];
      const fromReports = confirmedHigherAppearances(snapshot.leagues, team.careerStations || [], cutoff)
        .filter(item => !confirmed.some(entry => entry.player === item.player));
      const entries = [...confirmed, ...fromReports];
      return entries.length ? entries : 'Im ausgewerteten Material kein früherer höherklassiger VBL-Einsatz belegt';
    })],
    ['Höherklassige VBL-Kaderstationen', ...teams.map(team => {
      if (/^(?:DEKRA )?1\./.test(league.name)) return 'Aktuell in der höchsten VBL-Spielklasse';
      const entries = (team.careerStations || []).filter(item => item.since < cutoff);
      const latest = new Map();
      for (const item of entries) if (!latest.has(item.player)) latest.set(item.player, item);
      if (!latest.size) return team.careerCoverage ? 'In den ausgewerteten Profilen keine höhere VBL-Kaderstation' : 'VBL-Spielerprofile noch ohne Auswertung';
      return [...latest.values()].map(item => ({
        label: `${item.player} · ${item.competition}, ${item.team} (${item.season})`, url: item.url,
      }));
    })],
    ['Zweitliga-Abschlussplätze im Archiv', ...teams.map(team => team.history?.length
      ? team.history.map(item => `${item.title} · Platz ${item.rank}`) : null)],
  ], 'facts');
  if (!selection.url && game.tickerIds.length === 1) link('Offizieller Ticker', `https://www.vbl-ticker.de/detail/${game.tickerIds[0]}`);
  link('VBL-Spielplan', league.sources[0]);
  link('VBL-Tabelle', league.sources[1]);
  link('VBL-Spielplan (CSV)', league.sources[2]);
  link('Volley.de · Vergleichstabelle', league.fallback?.standingsSource);
  link('Volley.de · Vergleichsergebnisse', league.fallback?.resultsSource);
  link('Offizielle Spieldetails', game.source);
  link('Spielstätte', game.venueSource);
  link('SAMS-Spielbericht', game.report);
  const historySources = new Map(teams.flatMap(team => (team.history || []).map(item => [item.url, item.title])));
  for (const [url, title] of historySources) link(`VBL-Archiv ${title}`, url);
  for (const team of teams) {
    link(`Teamprofil ${team.name}`, team.source);
    link(`Vereinsdaten ${team.name}`, team.contact);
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
    el('startError').textContent = 'Im verfügbaren VBL-Spielplan ist keine eindeutige Begegnung zugeordnet.';
    return;
  }
  selection = { fixture: found.game.id };
  fieldOnly = fullscreen;
  rememberMatch(selection);
  el('startError').textContent = '';
  el('start').hidden = true;
  el('changeGame').hidden = false;
  el('dashboard').hidden = false;
  document.querySelector('.ticker').scrollTop = 0;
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
window.addEventListener('online', repaintField);
el('fieldOnly').onclick = toggleFieldOnly;
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && fieldOnly) toggleFieldOnly();
});
el('changeGame').onclick = () => {
  tickerAddress = null;
  fieldOnly = false;
  showTickerFrames();
  updateFieldMode();
  selection = null;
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
  if (selection && !document.hidden) {
    refreshMatchSquads();
    refreshSnapshot();
  }
});
setInterval(() => { if (selection && !document.hidden) refreshMatchSquads(); }, 60000);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('./sw.js').catch(() => {});
