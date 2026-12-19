import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { applySouthFallback, applyStreamData, defaultTeam, findFixture, matchConfirmation, newestSnapshots, parseTickerLink, teamFixtures, teamSchedule } from '../match-data.js';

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
