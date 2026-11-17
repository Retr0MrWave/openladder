import { describe, expect, it } from 'vitest';
import type { UserGameStatsOut } from '#lib/api/client.ts';
import { bestRank, matchCount } from './summary';

const entry = (
	id: number,
	rank: number | null,
	rating: number,
	name = `Game ${id}`
): UserGameStatsOut => ({
	game: { id, name },
	rating,
	provisional: rank === null,
	rank,
	players_ranked: 12,
	matches_played: 10
});

describe('bestRank', () => {
	it('picks the lowest rank, whatever the ratings', () => {
		const chess = entry(1, 1, 2124, 'Chess');
		const tennis = entry(2, 3, 2200, 'Tennis');
		expect(bestRank([tennis, chess])).toBe(chess);
	});

	it('ignores provisional games, even with a higher rating', () => {
		const chess = entry(1, 1, 2124, 'Chess');
		const tennis = entry(2, null, 2148, 'Tennis');
		expect(bestRank([tennis, chess])).toBe(chess);
	});

	it('breaks a tie by the higher rating, then the lower game id', () => {
		const low = entry(1, 2, 1600);
		const high = entry(2, 2, 1700);
		expect(bestRank([low, high])).toBe(high);

		const first = entry(3, 2, 1700);
		const second = entry(5, 2, 1700);
		expect(bestRank([second, first])).toBe(first);
		expect(bestRank([first, second])).toBe(first);
	});

	it('is null while every rating is provisional, and without games', () => {
		expect(bestRank([entry(1, null, 1500), entry(2, null, 1600)])).toBeNull();
		expect(bestRank([])).toBeNull();
	});
});

describe('matchCount', () => {
	it.each([
		[0, '0 matches'],
		[1, '1 match'],
		[12, '12 matches']
	])('counts %d as %s', (count, text) => {
		expect(matchCount(count)).toBe(text);
	});
});
