import { describe, expect, it } from 'vitest';
import { errorCopy } from './error-copy';

describe('errorCopy', () => {
	it.each([
		['/(app)/play/[game_id=id]', "We couldn't find that game", 'All games', 'play'],
		['/(app)/stats/[game_id=id]', "We couldn't find that game", 'All stats', 'stats'],
		['/(app)/matches/[match_id=id]', "We couldn't find that match", 'Match history', 'history']
	])('has its own 404 for %s', (routeId, title, label, to) => {
		const copy = errorCopy({ status: 404, code: 'not_found', routeId });
		expect(copy).toMatchObject({ title, back: { label, to }, retry: false });
	});

	it('says why a match may be missing', () => {
		const copy = errorCopy({ status: 404, routeId: '/(app)/matches/[match_id=id]' });
		expect(copy.text).toBe("It doesn't exist, or you're not playing in it.");
	});

	it.each(['/(app)/[...rest]', '/(app)/history', null])('has a generic 404 for %s', (routeId) => {
		expect(errorCopy({ status: 404, code: 'not_found', routeId })).toEqual({
			title: "We couldn't find that page",
			text: null,
			back: null,
			retry: false
		});
	});

	it.each(['network', 'timeout'] as const)('offers to try again for %s', (code) => {
		expect(errorCopy({ status: 503, code })).toMatchObject({
			title: "Can't reach OpenLadder",
			text: 'Check your connection.',
			retry: true
		});
	});

	it.each([
		[500, 'server'],
		[500, undefined],
		[403, 'forbidden']
	] as const)('is generic for anything else (%d, %s)', (status, code) => {
		expect(errorCopy({ status, code })).toMatchObject({
			title: 'Something went wrong',
			back: null,
			retry: true
		});
	});
});
