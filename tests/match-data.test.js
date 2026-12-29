import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { applySouthFallback, applyStreamData, defaultTeam, findFixture, matchConfirmation, newestSnapshots, parseTickerLink, teamFixtures, teamSchedule, tickerLayout } from '../match-data.js';

const schedule = JSON.parse(readFileSync(new URL('../league-data.json', import.meta.url)));
const streams = JSON.parse(readFileSync(new URL('../stream-data.json', import.meta.url)));
const snapshot = applyStreamData(schedule, streams);
const url = id => `https://www.vbl-ticker.de/detail/${id}`;

test('official ticker links resolve historical fixtures across divisions', () => {
  for (const [id, number, name] of [
    ['620ad730-62b1-4037-a777-732874ef9023', '4543', 'SG Erfurt electronic'],
    ['41bdd8e5-f151-4307-bd2f-ec09522bde59', '4043', 'USC Münster II'],
  ]) {
    const { game, league } = findFixture(snapshot, parseTickerLink(url(id)));
    assert.equal(game.number, number);
    assert.equal(league.teams[game.home].name, name);
    assert.equal(game.season, league.season);
  }
});

test('each division has unique round-trip ticker mappings and verifiable team totals', () => {
  for (const league of Object.values(snapshot.leagues)) {
    assert.ok(league.games.some(game => game.tickerIds.length));
    for (const game of league.games) {
      for (const id of game.tickerIds) {
        assert.equal(findFixture(snapshot, parseTickerLink(url(id)))?.game.id, game.id);
      }
    }
    for (const [team, stats] of Object.entries(league.teams)) {
      const results = league.games.flatMap(game => !game.result ? []
        : game.home === team ? [game.result] : game.away === team ? [[...game.result].reverse()] : []);
      assert.equal(results.length, stats.played);
      assert.equal(results.filter(score => score[0] === 3).length, stats.wins);
      assert.equal([0, 1].map(side => results.reduce((sum, score) => sum + score[side], 0)).join(':'), stats.sets);
    }
  }
});

test('links reject impostors and UUIDs never resolve across federations', () => {
  const id = '620ad730-62b1-4037-a777-732874ef9023';
  for (const address of [`http://www.vbl-ticker.de/detail/${id}`,
    `https://www.vbl-ticker.de.example.org/detail/${id}`, `https://user@www.vbl-ticker.de/detail/${id}`,
    'https://www.vbl-ticker.de/']) assert.throws(() => parseTickerLink(address));
  assert.equal(findFixture(snapshot, parseTickerLink(`https://dvv.sams-ticker.de/detail/${id}`)), null);
});

test('verified mappings reject collisions and prefer newer snapshots per division', () => {
  const current = snapshot.leagues.sued;
  const older = { ...current, fetched: '2000-01-01T10:00:00Z' };
  const joined = newestSnapshots([{version: 2, leagues: {sued: older}}, snapshot]);
  assert.equal(joined.leagues.sued.fetched, current.fetched);
  const fixture = current.games.find(game => game.tickerIds.length);
  assert.equal(findFixture({leagues: {a: current, b: current}}, parseTickerLink(url(fixture.tickerIds[0]))), null);
  const schedule = teamSchedule(current, fixture, fixture.home);
  assert.ok(schedule.past.every(game => game.date < fixture.date && game.result));
  assert.ok(schedule.next.every(game => game.date > fixture.date));
});

test('previous starting lineups belong to each team and precede the selected fixture', async () => {
  const { previousTeamLineups } = await import('../match-data.js');
  const league = snapshot.leagues.sued;
  const game = league.games.find(game => game.number === '4646');
  const earlier = previousTeamLineups(league, { ...game, result: null });
  assert.equal(earlier[0].opponent, 'SSC Freisen');
  assert.equal(earlier[0].squad.court.length, 6);
  assert.ok(earlier[0].date < game.date);
  assert.deepEqual(previousTeamLineups(league, { ...game, result: [3, 0] }), []);
});

test('Dyn YouTube watch, share and live links resolve by video ID', async () => {
  const { parseMatchLink } = await import('../match-data.js');
  const id = 'TWeuNpsaL7s';
  for (const address of [
    `https://www.youtube.com/watch?v=${id}&t=99`,
    `https://youtu.be/${id}?si=share`,
    `https://www.youtube.com/live/${id}`,
  ]) {
    const selection = parseMatchLink(address);
    assert.deepEqual(selection, { videoId: id });
    assert.equal(findFixture(snapshot, selection)?.game.number, '4175');
  }
  assert.equal(findFixture(snapshot, parseMatchLink('https://youtu.be/00000000000')), null);
  assert.throws(() => parseMatchLink('https://www.youtube.com/@dynvolleyball'));
  assert.throws(() => parseMatchLink(`https://youtu.be.example.com/${id}`));
});

test('official final results outrank stale start or incomplete ticker details', () => {
  const league = snapshot.leagues.sued;
  const game = league.games.find(game => game.number === '4550');
  const stale = { ...game, liveStatus: 'SAMS meldete Spielbeginn' };
  const confirmation = matchConfirmation(stale, league.fetched, null);
  assert.deepEqual(confirmation.final.value, [3, 1]);
  assert.deepEqual(confirmation.score.rows, [[24, 26], [25, 20], [25, 22], [26, 24]]);

  const missing = { ...stale, result: null, lineup: null, setScores: [] };
  const fromTicker = {
    gameId: game.id, checked: league.fetched, finished: true, teams: [],
    score: { at: league.fetched, finished: true, points: [26, 24], sets: [2, 1] },
  };
  const incomplete = matchConfirmation(missing, league.fetched, fromTicker);
  assert.ok(incomplete.endedAt);
  assert.equal(incomplete.final, undefined);
  assert.deepEqual(matchConfirmation(missing, league.fetched, fromTicker, confirmation).final.value, [3, 1]);

  const different = league.games.find(candidate => candidate.id !== game.id);
  const other = { ...missing, id: different.id };
  assert.equal(matchConfirmation(other, league.fetched, fromTicker, confirmation).final, undefined);
});

test('the verified result survives a conflicting refresh and a missing fixture', () => {
  const league = snapshot.leagues.sued;
  const original = league.games.find(game => game.number === '4550');
  const incoming = { ...league, fetched: '2026-12-19T13:00:00Z',
    games: [{ ...original, result: [1, 3] }] };
  const refreshed = newestSnapshots([snapshot, { version: 2, leagues: { sued: incoming } }]);
  assert.deepEqual(findFixture(refreshed, { fixture: original.id }).game.result, [3, 1]);
  assert.ok(findFixture(refreshed, { fixture: '781913345' }));
  assert.ok(refreshed.leagues.sued.conflicts.includes('Ergebnis bei Spiel 4550'));
});

test('Volley.de fills missing South results and flags discrepancies', () => {
  const fallback = JSON.parse(readFileSync(new URL('../sued-fallback.json', import.meta.url)));
  const league = snapshot.leagues.sued;
  assert.equal(Object.keys(fallback.results).length, 67);
  const data = structuredClone(snapshot);
  const missing = data.leagues.sued.games.find(game => game.number === '4550');
  missing.result = null;
  const disagree = data.leagues.sued.games.find(game => game.number === '4646');
  disagree.result = [0, 3];
  const merged = applySouthFallback(data, fallback);
  assert.deepEqual(findFixture(merged, { fixture: missing.id }).game.result, league.games.find(game => game.id === missing.id).result);
  assert.deepEqual(findFixture(merged, { fixture: disagree.id }).game.result, [0, 3]);
  assert.ok(merged.leagues.sued.conflicts.includes('Ergebnis bei Spiel 4646 laut Volley.de'));
  assert.ok(teamFixtures(snapshot, defaultTeam).some(({ game }) => game.id === '781913345'));
});

test('announced Altdorf stream resolves from live and watch links', async () => {
  const { parseMatchLink } = await import('../match-data.js');
  for (const link of [
    'https://www.youtube.com/live/SN9ENJ4qyTM?is=qMHW8g_WHfXMnFbf',
    'https://youtu.be/SN9ENJ4qyTM?si=qMHW8g_WHfXMnFbf',
    'https://www.youtube.com/watch?v=SN9ENJ4qyTM',
  ]) {
    const { game } = findFixture(snapshot, parseMatchLink(link));
    assert.equal(game.id, '781913345');
    assert.equal(game.youtube, undefined);
  }
});

test('video lookup rejects stale, ambiguous and conflicting mappings', () => {
  const data = structuredClone(snapshot);
  const games = data.leagues.sued.games;
  const game = games.find(item => item.id === '781913345');
  const videoId = 'SN9ENJ4qyTM';
  const selection = { videoId };
  game.videoAnnouncement.matchDate = '2026-12-01T18:00';
  assert.equal(findFixture(data, selection), null);
  game.videoAnnouncement.matchDate = game.date;
  game.youtube = { id: videoId };
  assert.equal(findFixture(data, selection).game.id, game.id);
  game.youtube.id = 'abcdefghijk';
  assert.equal(findFixture(data, selection), null);
  assert.equal(findFixture(data, { videoId: game.youtube.id }), null);
  delete game.youtube;
  const other = games.find(item => item.id !== game.id);
  other.youtube = { id: videoId };
  assert.equal(findFixture(data, selection), null);
  delete other.youtube;
  other.videoAnnouncement = { id: videoId, matchDate: other.date };
  assert.equal(findFixture(data, selection), null);
  assert.equal(findFixture(data, { videoId: '00000000000' }), null);
});

test('all stored video mappings resolve through each YouTube share format', async () => {
  const { parseMatchLink } = await import('../match-data.js');
  let checked = 0;
  for (const league of Object.values(snapshot.leagues)) {
    for (const game of league.games) {
      assert.equal(findFixture(snapshot, parseMatchLink(game.id))?.game.id, game.id);
      for (const id of new Set([game.youtube?.id, game.videoAnnouncement?.id].filter(Boolean))) {
        for (const link of [
          `https://youtu.be/${id}?si=share`, `https://www.youtube.com/live/${id}?si=share`,
          `https://www.youtube.com/watch?v=${id}&t=20`,
        ]) assert.equal(findFixture(snapshot, parseMatchLink(link))?.game.id, game.id);
        checked++;
      }
    }
  }
  assert.ok(checked > 1);
});

test('a new stream works from data alone and is discarded after rescheduling', () => {
  const match = '781913345';
  const videoId = 'newStream27';
  const record = streams.matches[match];
  const data = { ...streams, matches: { [match]: { fixture: record.fixture,
    videoAnnouncement: { ...record.videoAnnouncement, id: videoId } } } };
  const joined = applyStreamData(schedule, data);
  assert.equal(findFixture(joined, { videoId }).game.id, match);
  assert.equal(findFixture(joined, { fixture: match }).game.videoAnnouncement.id, videoId);
  const moved = structuredClone(schedule);
  findFixture(moved, { fixture: match }).game.date = '2026-12-20T18:00';
  assert.equal(findFixture(applyStreamData(moved, data), { videoId }), null);
});

const players = count => Array.from({ length: count }, (_, i) => ({ number: i + 1, name: `Spielerin ${i + 1}` }));
const squadOf = (total = 14) => ({ court: players(6), bench: players(total).slice(6) });
const minutes = value => value * 60_000;
const officialTop = (set, homeRows, header = 404) => header + set * 28 + homeRows * 93 + 21;

test('form uses five finished league matches and fills outages from the ticker', () => {
  const league = structuredClone(snapshot.leagues.sued);
  const next = league.games.find(game => game.id === '781913352');
  const altdorf = league.games.find(game => game.id === '781913345');
  Object.assign(altdorf, { result: null, setScores: [], lineup: { ...altdorf.lineup, finished: true, sets: [1, 3] } });
  const past = teamSchedule(league, next, '781346192').past;
  assert.equal(past.length, 5);
  assert.deepEqual(past.map(game => game.id).slice(0, 2), ['781913345', '781913278']);
  assert.deepEqual(past[0].result, [1, 3]);
  assert.equal(past[0].resultFromTicker, true);
  assert.equal(past[1].resultFromTicker, undefined);
  altdorf.lineup.finished = false;
  assert.ok(!teamSchedule(league, next, '781346192').past.some(game => game.id === altdorf.id));
  Object.assign(altdorf, { result: [3, 0], lineup: { ...altdorf.lineup, finished: true } });
  assert.deepEqual(teamSchedule(league, next, '781346192').past[0].result, [3, 0]);
});

test('an old confirmation keeps the large court inside the crop for every later set', () => {
  const at = '2026-12-19T17:30:00Z';
  const confirmation = { lineup: { at, setNumber: 1, teams: [squadOf(), squadOf()] },
    score: { at, setNumber: 1, points: [3, 2] } };
  for (const [age, lastSet] of [[1, 2], [35, 4], [90, 5]]) {
    const layout = tickerLayout({}, confirmation, { now: Date.parse(at) + minutes(age), kickoff: 0 });
    assert.ok(layout.height < 740, `${layout.height}px`);
    for (let set = 1; set <= lastSet; set++) {
      for (const header of [404, 422]) {
        const top = officialTop(set, 2, header);
        assert.ok(layout.courtTop <= top && layout.courtTop + layout.height >= top + 562, `Satz ${set} nach ${age} Minuten`);
        const [home, away] = layout.benches;
        assert.ok(home.top <= top - 207 && home.top + home.height >= top - 21);
        assert.ok(away.top <= top + 562 && away.top + away.height >= top + 562 + 186);
      }
    }
  }
});

test('the picked set narrows the crop until a newer set is confirmed', () => {
  const at = '2026-12-19T17:30:00Z';
  const now = Date.parse(at) + minutes(60);
  const confirmation = { lineup: { at, setNumber: 2, teams: [squadOf(), squadOf()] } };
  const automatic = tickerLayout({}, confirmation, { now, kickoff: 0 });
  const picked = tickerLayout({}, confirmation, { now, kickoff: 0, pickedSet: 4 });
  assert.equal(picked.set, 4);
  assert.ok(picked.height < automatic.height);
  for (const set of [4, 5]) {
    assert.ok(picked.courtTop <= officialTop(set, 2) && picked.courtTop + picked.height >= officialTop(set, 2) + 562);
  }
  assert.equal(tickerLayout({}, confirmation, { now, kickoff: 0, pickedSet: 1 }).set, 2);
  confirmation.lineup.setNumber = 5;
  assert.equal(tickerLayout({}, confirmation, { now, kickoff: 0, pickedSet: 4 }).set, 5);
});

test('reported squads place the court before and after kickoff, missing squads keep it large', () => {
  const reported = { at: '2026-12-19T16:30:00Z', started: false, teams: [{ players: players(14) }, { players: players(14) }] };
  const now = Date.parse('2026-12-19T17:10:00Z');
  const before = tickerLayout({}, { reported }, { now, kickoff: Infinity });
  assert.deepEqual([before.courtTop, before.height], [363 + 3 * 93 + 21, 562]);
  assert.deepEqual(before.benches.map(bench => bench.height), [279, 279]);
  const after = tickerLayout({}, { reported }, { now, kickoff: 0 });
  for (const top of [before.courtTop, officialTop(1, 2), officialTop(5, 2)]) {
    assert.ok(after.courtTop <= top && after.courtTop + after.height >= top + 562);
  }
  // Shortly after a report the crop covers this set and the next one, but not the heads below the court.
  const squad = Array.from({ length: 14 }, (_, i) => ({ number: i + 1, name: `Name ${i}` }));
  const fresh = tickerLayout({}, { reported: { started: true, teams: [{ players: squad }, { players: squad }] },
    score: { at: new Date(now - 60_000).toISOString(), setNumber: 2, points: [24, 23] } }, { now, kickoff: now - 40 * 60_000 });
  const bottom = fresh.courtTop + fresh.visible;
  assert.equal(bottom, officialTop(3, 2) + 562);
  assert.ok(fresh.height > fresh.visible);
  // Between sets the ticker moves everyone to the bench until the next lineup is entered.
  const pause = at => tickerLayout({}, { reported: { started: true, teams: [{ players: squad }, { players: squad }] },
    lineup: { at, teams: [0, 1].map(() => ({ court: squad.slice(0, 6), bench: squad.slice(6) })) },
    score: { at: new Date(now - 60_000).toISOString(), setNumber: 3, points: [0, 0] } }, { now, kickoff: now - 60 * 60_000 });
  const resting = pause(new Date(now - 120_000).toISOString());
  assert.ok(resting.courtTop + resting.visible >= officialTop(3, 3) + 562);
  assert.ok(resting.benches[0].top + resting.benches[0].visible >= 404 + 3 * 28 + 3 * 93);
  const lined = pause(new Date(now - 60_000).toISOString());
  assert.ok(lined.courtTop + lined.visible < officialTop(3, 3) + 562);
  // Without any squad of our own the court stays large and complete, including both benches.
  const unknown = tickerLayout({}, {}, { now, kickoff: now - 40 * 60_000 });
  for (const set of [1, 2, 3]) {
    for (const rows of [1, 2]) {
      const top = officialTop(set, rows);
      assert.ok(unknown.courtTop <= top && unknown.courtTop + unknown.height >= top + 562);
      assert.ok(unknown.benches[0].top <= 404 + set * 28);
      assert.ok(unknown.benches[1].top + unknown.benches[1].height >= top + 562 + rows * 93);
    }
  }
  assert.ok(unknown.height < 900);
});

test('several matching streams are offered and never chosen automatically', () => {
  const match = '781913345';
  const fixture = streams.matches[match].fixture;
  const streamOptions = ['newStream27', 'newStream28'].map(id => ({ id, title: id, start: '2026-12-19T17:50+01:00' }));
  const joined = applyStreamData(schedule, { ...streams, matches: { [match]: { fixture, streamConflict: true, streamOptions } } });
  const { game } = findFixture(joined, { fixture: match });
  assert.deepEqual(game.streamOptions, streamOptions);
  assert.equal(game.youtube, undefined);
  assert.equal(findFixture(joined, { videoId: 'newStream27' }), null);
});

test('a forgotten set button keeps making room for the sets that follow', () => {
  const players = Array.from({ length: 13 }, (_, i) => ({ number: i + 1, name: `Test ${i}` }));
  const confirmation = { reported: { started: true, teams: [{ players }, { players }] } };
  const now = Date.parse('2026-12-29T19:00:00Z');
  const layout = minutes => tickerLayout({}, confirmation,
    { pickedSet: 2, pickedAt: now, now: now + minutes * 60_000, kickoff: 0 });
  const bottom = crop => crop.courtTop + crop.height;
  const courtEnd = set => 404 + set * 28 + 186 + 21 + 562;
  assert.ok(bottom(layout(0)) >= courtEnd(3));
  assert.ok(bottom(layout(0)) < courtEnd(5));
  assert.ok(bottom(layout(20)) >= courtEnd(4));
  assert.ok(bottom(layout(50)) >= courtEnd(5));
  assert.equal(layout(50).courtTop, layout(0).courtTop);
});

test('bench rows that wrap after five names stay inside every crop', () => {
  const squad = (count, name = 'Vorname Mustermann') => ({
    players: Array.from({ length: count }, (_, i) => ({ number: 10 + i, name })) });
  // Measured on the official page on 2026-12-29: twelve players filled three rows, nine filled two.
  const before = tickerLayout({}, { reported: { started: false, teams: [squad(12), squad(9)] } },
    { now: 0, kickoff: Infinity });
  const court = 363 + 3 * 93 + 21;
  assert.ok(before.benches[0].top <= 363 && before.benches[0].top + before.benches[0].height >= 363 + 3 * 93);
  assert.ok(before.courtTop <= 363 + 2 * 93 + 21 && before.courtTop + before.height >= court + 562);
  assert.ok(before.benches[1].top + before.benches[1].height >= court + 562 + 2 * 93);
  // Six on the bench may fill one row or two while the match is running.
  const live = tickerLayout({}, { reported: { started: true, teams: [squad(12), squad(13)] } },
    { now: 0, pickedSet: 1, kickoff: 0 });
  assert.ok(live.courtTop <= 432 + 93 + 21 && live.courtTop + live.height >= 460 + 186 + 21 + 562);
  // Very long names leave room for only four in a row.
  const long = tickerLayout({}, { reported: { started: false, teams: [squad(9, 'A Mavrommatis-Schoenherr'), squad(9)] } },
    { now: 0, kickoff: Infinity });
  assert.ok(long.benches[0].height >= 3 * 93);
});
