import { teamBriefing } from './team-briefing.js';
import { airDistance, confirmedHigherAppearances, findFixture, newestSnapshots, parseMatchLink, previousTeamLineups, teamSchedule } from './match-data.js';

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
let snapshot = newestSnapshots([read(stored)]);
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
  request = Promise.allSettled(urls.map(url => download(`${url}?ts=${Date.now()}`))).then(results => {
    snapshot = newestSnapshots([...results.map(result => result.value), snapshot, read(stored)]);
    save(stored, snapshot);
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

function refreshMatchSquads() {
  const match = selection && findFixture(snapshot, selection)?.game;
  if (squadRequest || match?.tickerIds.length !== 1) return;
  const paths = ['./match-squads.json'];
  if (location.origin === 'https://hichilli.github.io') {
    paths.push('https://raw.githubusercontent.com/HiChilli/SGE-MatchCenter/main/match-squads.json');
  }
  const query = `?ts=${Date.now()}`;
  squadRequest = Promise.allSettled(paths.map(path => download(path + query))).then(results => {
    for (const result of results) {
      for (const [id, entry] of Object.entries(result.value?.matches || {})) {
        const previous = squadEntries[id];
        if (previous?.finished && !entry.finished) continue;
        if (!previous || Date.parse(entry.checked) > Date.parse(previous.checked)) squadEntries[id] = entry;
      }
    }
    const active = selection && findFixture(snapshot, selection);
    if (active) renderFixtureField(active.league, active.game);
  }).catch(() => {}).finally(() => { squadRequest = null; });
}

function updateLeagueOptions() {
  const select = el('league');
  const previous = select.value;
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
  select.value = Object.hasOwn(snapshot.leagues, previous) ? previous : '';
  updateFixtureList();
}

function updateFixtureList() {
  const select = el('fixture');
  const previous = select.value;
  const league = snapshot.leagues[el('league').value];
  select.disabled = !league;
  select.replaceChildren(new Option(league ? 'Offizielle Begegnung wählen' : 'Bitte zuerst eine Liga wählen', ''));
  const now = new Date();
  const today = berlinDay.format(now);
  const label = el('todayDate');
  label.dateTime = today;
  label.textContent = headerDate.format(now);
  label.hidden = false;
  const fixtures = league?.games || [];
  const byDate = (a, b) => a.date.localeCompare(b.date);
  const groups = [
    ['Heute', fixtures.filter(game => game.date?.startsWith(today)).sort(byDate)],
    ['Vergangene Termine', fixtures.filter(game => game.date && game.date.slice(0, 10) < today)
      .sort((a, b) => byDate(b, a))],
    ['Künftige Termine', fixtures.filter(game => game.date && game.date.slice(0, 10) > today).sort(byDate)],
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
  el('openFixture').disabled = !select.value;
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

let shownChanges = { id: null, ready: false, keys: new Set() };
let changeTimer;
const playerLabel = player => [player.number ? 'Nr. ' + player.number : '', player.name].filter(Boolean).join(' ');

let tickerSelection;
let tickerAddress;
let showTicker = false;
let tickerViewChosen = false;
const berlinTime = new Intl.DateTimeFormat('sv-SE', {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Europe/Berlin',
});
const localKickoff = time => berlinTime.format(new Date(time)).replace(' ', 'T');

function updateTickerView() {
  const iframe = el('embeddedTicker');
  const toggle = el('liveToggle');
  const visible = Boolean(tickerAddress && showTicker);
  const roster = el('matchRosters');
  const source = el('rosterSource');
  roster.classList.toggle('matchRostersLive', visible);
  roster.hidden = !tickerSelection || (!visible && !roster.dataset.available) || (visible && !roster.dataset.current && !roster.dataset.fixture);
  source.hidden = roster.hidden || (!visible && !roster.dataset.current);
  toggle.hidden = !tickerAddress;
  toggle.textContent = visible ? 'Gesicherte Aufstellung' : 'Live-Ticker anzeigen';
  toggle.setAttribute('aria-pressed', String(visible));
  iframe.hidden = !visible;
  el('liveLineupHint').hidden = !visible;
  el('savedField').hidden = visible;
  if (visible && iframe.getAttribute('src') !== tickerAddress) iframe.src = tickerAddress;
  if (!visible) iframe.removeAttribute('src');
}

function renderField(teams = [], field, previous = [], game, report) {
  const ticker = el('fieldTicker');
  const tickerUrl = selection?.url || (game?.tickerIds.length === 1
    ? `https://www.vbl-ticker.de/detail/${game.tickerIds[0]}` : null);
  ticker.hidden = !tickerUrl;
  if (tickerUrl) ticker.href = tickerUrl;
  const embedUrl = tickerUrl && new URL(tickerUrl).hostname === 'www.vbl-ticker.de' ? tickerUrl : null;
  if (tickerSelection !== selection) {
    tickerSelection = selection;
    tickerViewChosen = false;
  }
  tickerAddress = embedUrl;
  if (!tickerViewChosen) {
    const now = Date.now();
    showTicker = Boolean(embedUrl && game?.date && !game.result && !field?.finished
      && game.date >= localKickoff(now - 4 * 60 * 60 * 1000)
      && game.date <= localKickoff(now + 15 * 60 * 1000));
  }
  const score = el('matchScore');
  const sets = game?.result || field?.sets;
  const officialPoints = game?.setScores?.at(-1);
  const points = officialPoints || field?.points;
  const number = officialPoints ? game.setScores.length : field?.setNumber;
  score.hidden = !sets && !points;
  const setScores = game?.setScores?.length ? game.setScores.map(pair => pair.join(':')).join(' / ') : '';
  score.textContent = [sets && `Sätze ${sets.join(':')}`, points && `${number ? 'Satz ' + number : 'Punkte'} · ${points.join(':')}`, setScores]
    .filter(Boolean).join('  |  ');
  const notice = el('substitutionNotice');
  const sameMatch = shownChanges.id === game?.id;
  if (!sameMatch) {
    clearTimeout(changeTimer);
    notice.hidden = true;
    shownChanges = { id: game?.id, ready: false, keys: new Set() };
  }
  const changes = [];
  const rosterPanel = el('matchRosters');
  rosterPanel.dataset.available = field || report || previous.some(Boolean) ? 'yes' : '';
  rosterPanel.dataset.current = field || report ? 'yes' : '';
  rosterPanel.dataset.fixture = game ? 'yes' : '';
  el('rosterSource').textContent = report ? 'Spieltagskader · von SAMS Score gemeldet'
    : field ? `Spieltagskader · letzter bestätigter Stand ${formatter.format(new Date(field.at))} Uhr`
      : 'Spieltagskader wird angezeigt, sobald die Meldung vorliegt.';
  el('fieldSource').textContent = field
    ? `${field.finished ? 'Historische Aufstellung' : 'Gesicherte Aufstellung'} · SAMS Score · ${formatter.format(new Date(field.at))}`
    : previous.some(Boolean)
      ? 'Für dieses Spiel steht die Aufstellung noch aus. Gezeigt werden bestätigte Aufstellungen aus früheren Spielen.'
      : 'Keine bestätigte Aufstellung verfügbar.';
  for (const [i, side] of ['home', 'away'].entries()) {
    const reported = report?.teams?.[i];
    const archive = report ? null : previous[i];
    const squad = field?.teams?.[i] || archive?.squad;
    const timeout = Number.isInteger(squad?.timeouts) && !archive
      ? `Auszeiten im letzten erfassten Satz: ${squad.timeouts} genommen · ${2 - squad.timeouts} frei` : '';
    const swap = field?.teams?.[i]?.swaps?.[0];
    const change = swap?.id ? `↓ ${playerLabel(swap.outgoing)} · ↑ ${playerLabel(swap.incoming)}` : '';
    const teamName = teams[i]?.name || (i ? 'Gast' : 'Heim');
    el(side + 'RosterTitle').textContent = teamName + ' · Kader';
    for (const event of reported?.swaps || field?.teams?.[i]?.swaps || []) {
      if (event.id && Number.isFinite(event.at)) changes.push({ ...event, teamName });
    }
    const details = [teamName];
    if (archive) details.push(`${dateLabel(archive.date)} gegen ${archive.opponent}`);
    const captain = [...(squad?.court || []), ...(squad?.bench || [])].find(player => player.captain);
    if (captain) details.push(`Kapitän: ${playerLabel(captain)}`);
    details.push(timeout, change || (typeof swap === 'string' ? swap : ''));
    el(side + 'Name').textContent = details.filter(Boolean).join(' · ');
    const court = squad?.court || Array(6).fill(null);
    const storedRoster = squad ? [...squad.court.map(player => ({ ...player, onCourt: true })), ...squad.bench.map(player => ({ ...player, onCourt: false }))] : [];
    const roster = (reported?.players?.length ? reported.players.map(player => ({ ...player,
      onCourt: field?.teams?.[i] ? court.some(onCourt => onCourt?.number === player.number) : null,
    })) : showTicker && archive ? [] : storedRoster).sort((a, b) => Number(a.number) - Number(b.number));
    for (const [part, players] of [['Court', court], ['Bench', roster]]) {
      const target = el(side + part);
      target.replaceChildren();
      if (part === 'Bench' && !players.length) target.textContent = 'Kader noch nicht gemeldet';
      const ordered = part === 'Court' ? (i ? [0, 5, 4, 1, 2, 3] : [3, 2, 1, 4, 5, 0]).map(index => players[index]) : players;
      for (const player of ordered) {
        const card = document.createElement('div');
        card.className = 'player';
        if (player && swap?.id && [swap.incoming.number, swap.outgoing.number].includes(player.number)) {
          card.classList.add('changedPlayer');
        }
        const number = document.createElement('span');
        number.className = 'number';
        number.textContent = player?.number || '–';
        if (player?.captain) number.textContent += ' (K)';
        card.append(number, player ? `${player.name}${player.libero ? ' (L)' : ''}` : '');
        if (player && part === 'Bench' && typeof player.onCourt === 'boolean') {
          const status = document.createElement('span');
          status.className = 'rosterStatus';
          status.textContent = player.onCourt ? 'Feld' : 'Bank';
          card.append(status);
        } else if (player?.server && !archive) {
          card.append(' · Aufschlag');
        }
        target.append(card);
      }
    }
  }
  updateTickerView();
  const now = Date.now();
  const recent = changes.filter(event => event.at <= now && now - event.at < 20 * 60 * 1000)
    .sort((a, b) => b.at - a.at);
  const added = shownChanges.ready && showTicker && !game?.result && !report?.finished
    ? recent.find(event => !shownChanges.keys.has(event.id)) : null;
  if (report || field) shownChanges.ready = true;
  for (const event of changes) shownChanges.keys.add(event.id);
  if (added) {
    const label = document.createElement('strong');
    label.textContent = `${added.teamName} · Wechsel um ${formatter.format(new Date(added.at)).split(', ').at(-1)} Uhr`;
    const outgoing = document.createElement('div');
    outgoing.textContent = `↓ ${playerLabel(added.outgoing)}`;
    const incoming = document.createElement('div');
    incoming.textContent = `↑ ${playerLabel(added.incoming)}`;
    notice.replaceChildren(label, outgoing, incoming);
    notice.hidden = false;
    clearTimeout(changeTimer);
    changeTimer = setTimeout(() => { notice.hidden = true; }, 7000);
  }
}

function renderFixtureField(league, game) {
  const teams = [league.teams[game.home], league.teams[game.away]];
  const report = game.tickerIds.length === 1 ? squadEntries[game.tickerIds[0]] : null;
  renderField(teams, game.lineup, game.lineup ? [] : previousTeamLineups(league, game), game,
    report?.gameId === game.id && (!game.lineup?.finished || report.finished) ? report : null);
}

function render() {
  const found = findFixture(snapshot, selection);
  el('compareTable').replaceChildren();
  el('facts').replaceChildren();
  el('sources').replaceChildren();
  el('venue').textContent = '';
  el('dataStatus').textContent = '';
  el('notesSection').hidden = !found;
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
  renderFixtureField(league, game);
  const status = game.result ? `Beendet · ${game.result.join(':')}` : game.liveStatus ? `${game.liveStatus} (${formatter.format(new Date(game.liveChecked))} Uhr)`
      : game.date && game.date > localKickoff(Date.now())
        ? 'Angesetzt' : 'Kein offizielles Endergebnis';
  el('matchTitle').textContent = teams.map(team => team.name).join(' – ');
  el('matchInfo').textContent = [league.name, league.season, `Spiel ${game.number}`, dateLabel(game.date), status].join(' · ');
  el('venue').textContent = game.venue || 'Spielstätte offiziell nicht bestätigt';
  const age = Date.now() - Date.parse(league.fetched);
  const freshness = !navigator.onLine || age > 8 * 3600000 ? 'Gesicherter Stand vom ' : 'Offizieller Datenabruf ';
  el('dataStatus').textContent = `${freshness}${formatter.format(new Date(league.fetched))} Uhr. Tabelle und Bilanzen beziehen sich auf diesen Saisonstand. Die letzten und nächsten Spiele beziehen sich auf den gewählten Spieltermin.`;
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
    ['Niederlagen', ...teams.map(team => team.played - team.wins)],
    ['Siegquote', ...teams.map(team => team.played ? `${(100 * team.wins / team.played).toLocaleString('de-DE', { maximumFractionDigits: 1 })} %` : 'Noch kein Spiel')],
    ['Heimbilanz', ...schedules.map(item => item.home)],
    ['Auswärtsbilanz', ...schedules.map(item => item.away)],
    ['Trainerteam', ...teams.map(team => team.coaches?.length
      ? [...team.coaches, `Profilabruf ${formatter.format(new Date(team.checked))}`] : null)],
  ]);
  for (const [i, team] of teams.entries()) {
    distanceLabel(team, league.locations[game.venueSource], distance.cells[i + 1], selection);
  }
  const heading = document.createElement('h3');
  heading.textContent = 'Spielplan und Gesprächsstoff';
  el('facts').append(heading);
  const dossier = ids.map(id => teamBriefing[league.season]?.[id]);
  const cutoff = [game.date?.slice(0, 10), berlinDay.format(new Date())].filter(Boolean).sort()[0];
  drawTable(teams, [
    ['Letzte drei Spiele', ...schedules.map((item, i) => gameLabels(item.past, i, true))],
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
  if (game.youtube?.id) link('Dyn-Stream öffnen ↗', `https://www.youtube.com/watch?v=${game.youtube.id}`);
  link('VBL-Spielplan', league.sources[0]);
  link('VBL-Tabelle', league.sources[1]);
  link('VBL-Spielplan (CSV)', league.sources[2]);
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

function open(value) {
  selection = value;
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
    el('startError').textContent = '';
  } catch (error) {
    el('startError').textContent = error.message;
  }
};
el('league').onchange = updateFixtureList;
el('fixture').onchange = () => { el('openFixture').disabled = !el('fixture').value; };
el('openFixture').onclick = () => open({ fixture: el('fixture').value });
el('liveToggle').onclick = () => {
  tickerViewChosen = true;
  showTicker = !showTicker;
  updateTickerView();
};
el('changeGame').onclick = () => {
  tickerAddress = null;
  clearTimeout(changeTimer);
  el('substitutionNotice').hidden = true;
  shownChanges = { id: null, ready: false, keys: new Set() };
  updateTickerView();
  selection = null;
  notesKey = null;
  el('dashboard').hidden = true;
  el('changeGame').hidden = true;
  el('start').hidden = false;
  el('league').focus();
};
el('notes').oninput = () => {
  if (!notesKey) return;
  el('notesStatus').textContent = save(notesKey, el('notes').value) ? 'Lokal gespeichert.' : 'Lokale Speicherung ist in diesem Browser nicht verfügbar.';
};
el('refresh').onclick = () => {
  refreshMatchSquads();
  refreshSnapshot();
};
updateFixtureList();
refreshSnapshot();
setInterval(refreshSnapshot, 5 * 60 * 1000);
setInterval(() => { if (showTicker && !document.hidden) refreshMatchSquads(); }, 60000);
if ('serviceWorker' in navigator) navigator.serviceWorker.register('./sw.js').catch(() => {});
