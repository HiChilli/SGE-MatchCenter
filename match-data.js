export const uuidPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i;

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
      if (validLeague(league) && (!leagues[key] || Date.parse(league.fetched) > Date.parse(leagues[key].fetched))) {
        leagues[key] = league;
      }
    }
  }
  return { version: 2, leagues };
}

export function findFixture(snapshot, selection) {
  const matches = [];
  for (const league of Object.values(snapshot.leagues)) {
    for (const game of league.games) {
      const matched = selection.videoId ? game.youtube?.id === selection.videoId
        : selection.id ? selection.region === 'vbl' && game.tickerIds.includes(selection.id)
          : game.id === selection.fixture;
      if (matched) {
        matches.push({ league, game });
      }
    }
  }
  return matches.length === 1 ? matches[0] : null;
}

export function teamSchedule(league, game, team) {
  const matches = league.games.filter(item => item.home === team || item.away === team);
  const completed = matches.filter(item => item.result);
  const record = side => {
    const results = completed.filter(item => item[side] === team);
    const wins = results.filter(item => item.result[side === 'home' ? 0 : 1] === 3).length;
    return `${wins} S / ${results.length - wins} N`;
  };
  return {
    home: record('home'), away: record('away'),
    past: completed.filter(item => item.date && item.date < game.date).sort((a, b) => b.date.localeCompare(a.date)).slice(0, 3),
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
