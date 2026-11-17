import { describe, expect, it } from 'vitest';
import { gameParam, pageParam } from './query';

const url = (search: string) => new URL(`http://localhost/history${search}`);

describe('pageParam', () => {
	it.each([
		['?page=1', 1],
		['?page=2', 2],
		['?page=2147483647', 2_147_483_647],
		['?game=3&page=4', 4]
	])('reads %s as page %d', (search, page) => {
		expect(pageParam(url(search))).toBe(page);
	});

	it.each([
		'',
		'?page=',
		'?page=0',
		'?page=-1',
		'?page=abc',
		'?page=1.5',
		'?page=01',
		'?page=2147483648'
	])('falls back to the first page for %j', (search) => {
		expect(pageParam(url(search))).toBe(1);
	});
});

describe('gameParam', () => {
	it('reads a game id', () => {
		expect(gameParam(url('?game=7'))).toBe(7);
		expect(gameParam(url('?page=2&game=12'))).toBe(12);
	});

	it.each(['', '?game=', '?game=0', '?game=abc', '?game=-3', '?game=99999999999'])(
		'drops %j',
		(search) => {
			expect(gameParam(url(search))).toBeUndefined();
		}
	);
});
