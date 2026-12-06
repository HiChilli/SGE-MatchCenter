import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import { findFixture, newestSnapshots, parseTickerLink, teamSchedule } from '../match-data.js';

const snapshot = JSON.parse(readFileSync(new URL('../league-data.json', import.meta.url)));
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
  assert.equal(joined.leagues.sued, current);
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
