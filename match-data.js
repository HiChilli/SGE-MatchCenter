export const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;
export const defaultTeam = 'sued:781346192';

export function teamFixtures(snapshot, selection) {
  const [competition, team] = selection.split(':');
  const league = snapshot.leagues[competition];
  if (!league || !Object.hasOwn(league.teams, team)) return [];
  return league.games.filter(game => game.home === team || game.away === team)
    .map(game => ({ league, game }));
}

export function parseTickerLink(value) {
  const url = new URL(value.trim());
  const hosts = new Map([
    ['www.vbl-ticker.de', 'vbl'], ['vbl-ticker.de', 'vbl'],
    ['dvv.sams-ticker.de', 'dvv'], ['vbl.sams-ticker.de', 'vbl'],
  ]);
  const region = hosts.get(url.hostname);
  const id = url.pathname.match(/^\/detail\/([^/]+)\/?$/)?.[1];
  if (url.origin !== `https://${url.hostname}` || url.username || url.password || !region || !uuidPattern.test(id || '')) {
    throw new Error('Bitte einen offiziellen HTTPS-Spiellink mit Ticker-ID eingeben.');
  }
  return { id: id.toLowerCase(), region, url: url.href };
}

export function parseMatchLink(value) {
  if (/^\d+$/.test(value.trim())) return { fixture: value.trim() };
  const url = new URL(value.trim());
  const youtube = ['www.youtube.com', 'youtube.com', 'm.youtube.com', 'youtu.be'];
  if (!youtube.includes(url.hostname)) return parseTickerLink(value);
  const videoId = url.hostname === 'youtu.be'
    ? url.pathname.match(/^\/([^/]+)\/?$/)?.[1]
    : url.pathname === '/watch' ? url.searchParams.get('v')
      : url.pathname.match(/^\/live\/([^/]+)\/?$/)?.[1];
  if (url.origin !== `https://${url.hostname}` || url.username || url.password || !/^[A-Za-z0-9_-]{11}$/.test(videoId || '')) {
    throw new Error('Bitte einen direkten HTTPS-Link zum YouTube-Video oder Livestream eingeben.');
  }
  return { videoId };
}

export function validLeague(data) {
  return data && Number.isFinite(Date.parse(data.fetched)) && typeof data.season === 'string'
    && data.teams && Array.isArray(data.games) && data.games.length > 0
    && data.games.every(game => game.id && data.teams[game.home] && data.teams[game.away]
      && Array.isArray(game.tickerIds) && game.tickerIds.every(id => uuidPattern.test(id)));
}

export function newestSnapshots(snapshots) {
  const leagues = {};
  for (const snapshot of snapshots) {
    if (snapshot?.version !== 2) continue;
    for (const [key, league] of Object.entries(snapshot.leagues || {})) {
      if (!validLeague(league)) continue;
      const previous = leagues[key];
      if (!previous) leagues[key] = league;
      else if (previous.season === league.season) leagues[key] = mergeLeague(previous, league);
      else if (Date.parse(league.fetched) > Date.parse(previous.fetched)) leagues[key] = league;
    }
  }
  return { version: 2, leagues };
}

function mergeLeague(confirmed, incoming) {
  const delta = Date.parse(incoming.fetched) - Date.parse(confirmed.fetched);
  const newest = delta > 0 ? incoming : confirmed;
  const conflicts = new Set(newest.conflicts || []);
  const teams = { ...newest.teams };
  for (const [id, team] of Object.entries(teams)) {
    const old = confirmed.teams[id];
    if (!old || !incoming.teams[id] || delta !== 0) continue;
    if (['rank', 'points', 'played', 'wins'].some(field => team[field] != null
      && incoming.teams[id][field] != null && team[field] !== incoming.teams[id][field])) {
      conflicts.add(`Tabellenstand für ${team.name}`);
    }
  }
  const latestGames = new Map(newest.games.map(game => [game.id, game]));
  const otherGames = new Map((delta > 0 ? confirmed : incoming).games.map(game => [game.id, game]));
  for (const [id, old] of otherGames) {
    if (!latestGames.has(id) && newest.teams[old.home] && newest.teams[old.away]) latestGames.set(id, old);
  }
  const games = [...latestGames.values()].map(game => {
    const other = otherGames.get(game.id);
    if (!other) return game;
    if (game.home !== other.home || game.away !== other.away) {
      conflicts.add(`Mannschaften bei Spiel ${game.number}`);
      return delta > 0 ? other : game;
    }
    const merged = { ...game };
    for (const field of ['venue', 'venueSource', 'source', 'report', 'youtube', 'videoAnnouncement']) merged[field] ??= other[field];
    if (delta === 0) {
      for (const [field, label] of [['date', 'Termin'], ['venue', 'Spielstätte']]) {
        if (game[field] && other[field] && game[field] !== other[field]) conflicts.add(`${label} bei Spiel ${game.number}`);
      }
    }
    if (game.youtube?.id && other.youtube?.id && game.youtube.id !== other.youtube.id) {
      merged.streamConflict = true;
      conflicts.add(`Stream bei Spiel ${game.number}`);
    }
    if (game.date === other.date && other.tickerIds.length === 1
      && (game.tickerIds.length === 0 || game.tickerIds.join() === other.tickerIds.join())) {
      merged.tickerIds = other.tickerIds;
      if (stamp(other.lineup?.at) && (!merged.lineup || (other.lineup.finished && !merged.lineup.finished)
        || ((!merged.lineup.finished || other.lineup.finished) && Date.parse(other.lineup.at) > Date.parse(merged.lineup.at)))) {
        merged.lineup = other.lineup;
      }
      if (stamp(other.liveChecked) && (other.liveStatus === 'SAMS meldete Spielende'
        || merged.liveStatus !== 'SAMS meldete Spielende')
        && (!stamp(merged.liveChecked) || Date.parse(other.liveChecked) > Date.parse(merged.liveChecked))) {
        merged.liveStatus = other.liveStatus;
        merged.liveChecked = other.liveChecked;
      }
    }
    if (!game.result && other.result) Object.assign(merged, { result: other.result, setScores: other.setScores });
    const conflictingSets = game.setScores?.length && other.setScores?.length
      && JSON.stringify(game.setScores) !== JSON.stringify(other.setScores);
    if (isFinal(game.result) && isFinal(other.result)
      && (game.result.join(':') !== other.result.join(':') || conflictingSets)) {
      conflicts.add(`Ergebnis bei Spiel ${game.number}`);
      const old = delta > 0 ? other : game;
      Object.assign(merged, { result: old.result, setScores: old.setScores });
    }
    return merged;
  }).filter(game => teams[game.home] && teams[game.away]);
  const sourceOutage = [incoming.sourceOutage, confirmed.sourceOutage]
    .filter(outage => Date.parse(outage?.since) >= Date.parse(newest.fetched))
    .sort((a, b) => Date.parse(b.since) - Date.parse(a.since))[0];
  return { ...newest, sourceOutage, games, teams, locations: { ...incoming.locations, ...confirmed.locations, ...newest.locations }, conflicts: [...conflicts] };
}

export function findFixture(snapshot, selection) {
  const matches = [];
  for (const league of Object.values(snapshot.leagues)) {
    for (const game of league.games) {
      const matched = selection.videoId ? matchesVideo(game, selection.videoId)
        : selection.id ? selection.region === 'vbl' && game.tickerIds.includes(selection.id)
          : game.id === selection.fixture;
      if (matched) {
        matches.push({ league, game });
      }
    }
  }
  return matches.length === 1 && (!selection.videoId || !hasVideoConflict(matches[0].game)) ? matches[0] : null;
}

function announcedVideoId(game) {
  const announcement = game.videoAnnouncement;
  return game.date && announcement?.matchDate === game.date && /^[A-Za-z0-9_-]{11}$/.test(announcement.id || '')
    ? announcement.id : null;
}

function matchesVideo(game, id) {
  return /^[A-Za-z0-9_-]{11}$/.test(id)
    && (game.youtube?.id === id || announcedVideoId(game) === id);
}

function hasVideoConflict(game) {
  const announced = announcedVideoId(game);
  const confirmed = confirmedStreamId(game);
  return game.streamConflict || (announced && confirmed && announced !== confirmed);
}

export function confirmedStreamId(game) {
  const { id } = game.youtube || {};
  return !game.streamConflict && /^[A-Za-z0-9_-]{11}$/.test(id || '') ? id : null;
}

export function applyStreamData(snapshot, streamData) {
  const leagues = Object.fromEntries(Object.entries(snapshot.leagues).map(([division, league]) => [
    division, { ...league, games: league.games.map(game => {
      const { youtube, videoAnnouncement, streamConflict, streamOptions, ...fixture } = game;
      const record = streamData?.matches?.[game.id];
      const identity = { division, season: league.season, home: game.home, away: game.away, date: game.date };
      if (!record?.fixture || Object.keys(identity).some(key => identity[key] !== record.fixture[key])) return fixture;
      return { ...fixture, youtube: record.youtube, videoAnnouncement: record.videoAnnouncement,
        streamConflict: record.streamConflict, streamOptions: record.streamOptions };
    }) },
  ]));
  return { ...snapshot, leagues };
}

export function applySouthFallback(snapshot, fallback) {
  const league = snapshot.leagues.sued;
  if (!league || league.season !== fallback?.season || !stamp(fallback.asOf)) return snapshot;
  const conflicts = new Set(league.conflicts || []);
  const teams = { ...league.teams };
  let usedStandings = false;
  let usedResults = false;
  for (const [id, team] of Object.entries(teams)) {
    const saved = fallback.standings?.[id];
    if (!saved || !['rank', 'played', 'wins', 'points'].every(key => Number.isInteger(saved[key]))) continue;
    if (['rank', 'played', 'wins', 'points'].every(key => Number.isInteger(team[key]))) continue;
    teams[id] = { ...team, ...saved, standingsFallback: true };
    usedStandings = true;
  }
  const games = league.games.map(game => {
    const saved = fallback.results?.[game.id];
    if (!saved || !isFinal(saved.result) || ['date', 'home', 'away', 'number'].some(key => saved[key] !== game[key])) return game;
    if (isFinal(game.result)) {
      if (game.result.join(':') !== saved.result.join(':')) conflicts.add(`Ergebnis bei Spiel ${game.number} laut Volley.de`);
      return game;
    }
    usedResults = true;
    return { ...game, result: saved.result, setScores: saved.setScores, resultFallback: { at: fallback.asOf } };
  });
  return { ...snapshot, leagues: { ...snapshot.leagues, sued: {
    ...league, teams, games, conflicts: [...conflicts],
    fallback: { asOf: fallback.asOf, standingsSource: fallback.standingsSource,
      resultsSource: fallback.resultsSource, usedStandings, usedResults },
  } } };
}

// While the league source is down, a finished SAMS report still proves the result of a league fixture.
function completedGame(game) {
  if (isFinal(game.result)) return game;
  return game.lineup?.finished && isFinal(game.lineup.sets)
    ? { ...game, result: game.lineup.sets, resultFromTicker: true } : null;
}

export function teamSchedule(league, game, team) {
  const matches = league.games.filter(item => item.home === team || item.away === team);
  const completed = matches.map(completedGame).filter(Boolean);
  return {
    past: completed.filter(item => item.date && item.date < game.date).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 5),
    next: matches.filter(item => item.date && game.date && item.date > game.date).sort((a, b) => a.date.localeCompare(b.date)).slice(0, 2),
  };
}

export function airDistance(a, b) {
  const radians = value => value * Math.PI / 180;
  const x = Math.sin(radians(b[0] - a[0]) / 2) ** 2
    + Math.cos(radians(a[0])) * Math.cos(radians(b[0])) * Math.sin(radians(b[1] - a[1]) / 2) ** 2;
  return Math.round(6371 * 2 * Math.asin(Math.sqrt(x)));
}

export function previousTeamLineups(league, game) {
  if (!game.date || game.result) return [];
  const previous = league.games
    .filter(candidate => candidate.date && candidate.date < game.date && candidate.result && candidate.lineup?.teams)
    .sort((a, b) => b.date.localeCompare(a.date));
  return [game.home, game.away].map(team => {
    const source = previous.find(candidate => candidate.home === team || candidate.away === team);
    if (!source) return null;
    const home = source.home === team;
    return {
      squad: source.lineup.teams[home ? 0 : 1],
      opponent: league.teams[home ? source.away : source.home].name,
      date: source.date,
    };
  });
}

export function confirmedHigherAppearances(leagues, stations, cutoff) {
  const appearances = new Map();
  for (const station of stations) {
    for (const league of Object.values(leagues)) {
      if (league.season !== station.season) continue;
      const team = Object.keys(league.teams).find(id => league.teams[id].name === station.team);
      if (!team) continue;
      for (const game of league.games) {
        const date = game.date?.slice(0, 10);
        if (!game.result || !date || date < station.since || date >= cutoff || !game.lineup?.finished) continue;
        const side = game.home === team ? 0 : game.away === team ? 1 : -1;
        const squad = game.lineup.teams?.[side];
        if (!squad) continue;
        const played = squad.court.some(player => player.name === station.player)
          || squad.swaps?.some(change => change.incoming?.name === station.player);
        const url = game.report || (game.tickerIds.length === 1 && `https://www.vbl-ticker.de/detail/${game.tickerIds[0]}`);
        if (!played || !url || (appearances.get(station.player)?.date || '') >= date) continue;
        appearances.set(station.player, {
          player: station.player, date, url,
          label: `${station.player} · ${league.name} für ${station.team} · ${date.split('-').reverse().join('.')}`,
        });
      }
    }
  }
  return [...appearances.values()].sort((a, b) => a.player.localeCompare(b.player, 'de'));
}

const isScore = value => Array.isArray(value) && value.length === 2
  && value.every(n => Number.isInteger(n) && n >= 0);
const isFinal = value => isScore(value) && Math.max(...value) === 3 && Math.min(...value) < 3;
const stamp = value => Number.isFinite(Date.parse(value));
const vbl = 'Offizieller VBL-Spielplan';
const sams = 'Offizieller VBL-Ticker / SAMS Score';
const rosterSignature = players => players.map(player =>
  JSON.stringify([player.number, player.name, Boolean(player.captain), Boolean(player.libero)])).sort().join('|');

export function matchConfirmation(game, fetched, incoming, stored = {}) {
  const identity = JSON.stringify([game.id, game.season, game.home, game.away, game.tickerIds]);
  const old = stored?.identity === identity ? stored : {};
  const newest = (before, next) => {
    if (!next || !stamp(next.at)) return before;
    if (!before || (next.finished && !before.finished)
      || ((!before.finished || next.finished) && Date.parse(next.at) > Date.parse(before.at))) return next;
    return before;
  };
  const entry = game.tickerIds.length === 1 && incoming?.gameId === game.id && stamp(incoming.checked)
    ? incoming : null;
  const reported = newest(old.reported, entry && { ...entry, at: entry.checked });
  const conflicts = new Set(game.conflicts || []);
  const squads = [0, 1].map(side => {
    const previous = old.squads?.[side] || (old.reported?.teams?.[side]?.players?.length
      ? { players: old.reported.teams[side].players, at: old.reported.at } : null);
    const fresh = entry?.teams?.[side]?.players?.length
      ? { players: entry.teams[side].players, at: entry.checked, finished: Boolean(entry.finished) } : null;
    if (previous && fresh && Date.parse(previous.at) === Date.parse(fresh.at)
      && rosterSignature(previous.players) !== rosterSignature(fresh.players)) {
      conflicts.add(side === 0 ? 'Heimkader' : 'Gastkader');
      return previous;
    }
    return newest(previous, fresh);
  });
  const field = game.lineup;
  const tickerField = entry?.lineup;
  const complete = value => value?.teams?.length === 2 && value.teams.every(courtAndBench) ? value : null;
  const lineup = newest(newest(old.lineup, complete(field)), complete(tickerField));
  const fromField = value => value && (isScore(value.sets) || isScore(value.points)) ? {
    at: value.at, finished: Boolean(value.finished), sets: value.sets, points: value.points,
    setNumber: value.setNumber, rows: value.setScores, source: sams,
  } : null;
  const tickerScores = fromField(entry?.score);
  let score = newest(newest(old.score, fromField(field)), tickerScores);

  const verifiedResult = (value, at, source) => isFinal(value) && stamp(at)
    ? { value, at, source, finished: true } : null;
  const official = verifiedResult(game.result, game.resultFallback?.at || fetched,
    game.resultFallback ? 'Volley.de · Ergebnisdienst' : vbl);
  const reportedFinal = (value, at) => value?.finished ? verifiedResult(value.sets, at, sams) : null;
  const tickerFinal = reportedFinal(entry?.score, entry?.score?.at);
  const vblFinal = newest(old.final?.source === official?.source ? old.final : null, official);
  const otherFinal = newest(reportedFinal(field, field?.at), tickerFinal);
  let final = vblFinal || newest(old.final, otherFinal);
  const contradicts = (a, b) => a && b && a.value.join(':') !== b.value.join(':');
  if (contradicts(vblFinal, otherFinal) || contradicts(old.final, final)) {
    conflicts.add('Endergebnis');
    final = old.final || vblFinal;
    if (old.score?.finished) score = old.score;
    else if (score?.finished && score.sets?.join(':') !== final?.value.join(':')) score = null;
  }
  if (final?.source === official?.source && final) {
    const rows = game.setScores;
    if (official?.at === final.at && official.value.join(':') === final.value.join(':')
      && Array.isArray(rows) && rows.length === final.value[0] + final.value[1] && rows.every(isScore)) {
      score = { at: final.at, finished: true, sets: final.value, rows, source: final.source };
    }
  }
  const endedAt = [old.endedAt, final?.at, game.liveStatus === 'SAMS meldete Spielende' ? game.liveChecked : null,
    lineup?.finished ? lineup.at : null, reported?.finished ? reported.at : null]
    .filter(stamp).sort((a, b) => Date.parse(b) - Date.parse(a))[0];
  return { identity, lineup, reported, squads, score, final, endedAt, conflicts: [...conflicts] };
}

function playerId(player) {
  return player.number != null && String(player.number).trim()
    ? `number:${String(player.number).trim()}` : `name:${player.name?.trim().toLowerCase()}`;
}

export function courtAndBench(team) {
  if (!Array.isArray(team?.court) || !Array.isArray(team?.bench)) return null;
  const court = team.court;
  if (court.length !== 6 || !court.every(player => player?.name)
    || new Set(court.map(playerId)).size !== 6) return null;
  const placed = new Set(court.map(playerId));
  const bench = team.bench.filter(player => {
    if (!player?.name || placed.has(playerId(player))) return false;
    placed.add(playerId(player));
    return true;
  });
  return { court, bench };
}

// Geometry of the official detail page, in its own desktop pixels.
export const courtWidth = 380;
const courtHeight = 562;
const benchRowHeight = 93;
const setRowHeight = 28;
const courtOffset = 21;
// Two measured releases differ by 18px in the live header and by one gap below the court.
const headerSlack = 21;
const shortestSet = 15 * 60_000;

// The official bench wraps by name width: usually five or six cards share a row, long names fewer.
function benchRows(count, players = []) {
  let rows = count ? 1 : 0;
  let used = 0;
  for (const { number, name } of players) {
    // The ticker prints the surname only, including particles such as "van der".
    const words = (name || '').split(' ');
    const particle = words.findIndex((word, i) => i && word && word[0] !== word[0].toUpperCase());
    const surname = words.slice(particle > 0 ? particle : -1).join(' ');
    const card = Math.max(30, `${number} ${surname}`.length * 5.5) + 10;
    if (used && used + card > 350) { rows += 1; used = 0; }
    used += card;
  }
  return { fewest: Math.ceil(count / 6), most: Math.max(rows, Math.ceil(count / 5)) };
}

export function confirmedSet({ lineup, score } = {}) {
  return Math.min(5, Math.max(1, score?.setNumber || 0, score?.rows?.length || 0, lineup?.setNumber || 0));
}

/**
 * Crops for a cross-origin page whose current geometry cannot be read. Each new set moves the
 * court down by one row, and so does a bench row that wraps early. The crop covers every set that
 * can have started since the last confirmation, with the fewest and the most bench rows. A set picked by the user counts as a confirmation made at that moment.
 */
export function tickerLayout(game, confirmation, { pickedSet, now = Date.now(), pickedAt = now, kickoff } = {}) {
  const { lineup, reported, score } = confirmation;
  const known = confirmedSet(confirmation);
  const picked = pickedSet >= known ? pickedSet : null;
  const started = Boolean(picked || reported?.started || score || lineup || game?.liveStatus === 'SAMS meldete Spielbeginn');
  const squads = [0, 1].map(side => {
    const field = courtAndBench(lineup?.teams?.[side]);
    return field ? 6 + field.bench.length : reported?.teams?.[side]?.players?.length || 0;
  });
  // An unreported squad has between 7 and 14 players: one or two bench rows during play, two or three before.
  const unreported = playing => ({ fewest: playing ? 1 : 2, most: playing ? 2 : 3 });
  const rows = (playing, limit) => squads.map((size, side) => (size < 6 ? unreported(playing)
    : benchRows(size - (playing ? 6 : 0), playing
      ? courtAndBench(lineup?.teams?.[side])?.bench : reported?.teams?.[side]?.players))[limit]);
  const state = (benchTop, [home, away]) => {
    const courtTop = benchTop + home * benchRowHeight + courtOffset;
    const awayTop = courtTop + courtHeight;
    return { home: [benchTop, benchTop + home * benchRowHeight], court: [courtTop, awayTop],
      away: [awayTop, awayTop + away * benchRowHeight] };
  };
  const states = [];
  let recent = false;
  if (!started) states.push(state(363, rows(false, 'fewest')), state(363, rows(false, 'most')));
  const live = started || now >= kickoff;
  if (live) {
    // Only these reports carry a set number. Without one, the kickoff limits how many sets fit in.
    const reports = [lineup?.at, score?.at].map(Date.parse).filter(Number.isFinite);
    const seen = picked ? pickedAt : reports.length ? Math.max(...reports) : kickoff;
    const first = picked || known;
    const last = Math.min(5, first + 1 + Math.floor(Math.max(0, now - seen) / shortestSet));
    // Within a few minutes of a report at most one more set row can appear. Showing exactly that row keeps
    // everything complete across the change, but ends before the next players' heads.
    recent = Boolean(score) && known === first && now - Date.parse(score.at) < 5 * 60_000;
    // Between sets the ticker moves everyone to the bench until the next lineup is entered.
    const pause = score?.points?.every(points => points === 0) && !(Date.parse(lineup?.at) >= Date.parse(score.at));
    if (pause) states.push(state(404 + first * setRowHeight, rows(false, 'most')));
    states.push(state(404 + first * setRowHeight, rows(true, 'fewest')),
      state(404 + first * setRowHeight, rows(true, 'most')),
      state(404 + last * setRowHeight, rows(true, 'most')));
  }
  const cover = part => {
    const top = Math.min(...states.map(item => item[part][0]));
    const reach = list => Math.max(...list.map(item => item[part][1])) - top;
    const height = reach(states) + (live ? headerSlack : 0);
    return { top, height, visible: recent ? Math.min(height, reach(states.slice(0, -1)) + setRowHeight) : height };
  };
  const court = cover('court');
  const benches = ['home', 'away'].map((part, side) => (rows(started, 'most')[side] ? cover(part) : { height: 0, visible: 0 }));
  return { set: picked || known, courtTop: court.top, height: court.height, visible: court.visible, benches };
}
