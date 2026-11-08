import { describe, expect, it } from 'vitest';
import { params } from './params';

/** What Kit gets for a path segment: the param's value, or `undefined` when it doesn't match. */
async function id(segment: string) {
	const result = await params.id['~standard'].validate(segment);
	return result.issues ? undefined : result.value;
}

describe('the id matcher', () => {
	it.each([
		['1', 1],
		['42', 42],
		['2147483647', 2_147_483_647]
	])('matches %s as %d', async (segment, value) => {
		expect(await id(segment)).toBe(value);
	});

	it.each(['0', '01', '-1', '1.5', '1e3', ' 1', 'abc', '', '2147483648', '99999999999'])(
		'rejects %j',
		async (segment) => {
			expect(await id(segment)).toBeUndefined();
		}
	);
});
