import { isHttpError } from '@sveltejs/kit';
import { describe, expect, it } from 'vitest';
import { messages } from '#lib/api/messages.ts';
import { load } from './+page.ts';

type LoadEvent = Parameters<typeof load>[0];

const loadAt = (path: string) =>
	Promise.resolve()
		.then(() => load({ url: new URL(path, location.origin) } as LoadEvent))
		.catch((thrown: unknown) => thrown);

describe('a path that is no page', () => {
	it.each(['/no/such/page', '/matches/abc'])('is a 404 inside the shell (%s)', async (path) => {
		const outcome = await loadAt(path);
		expect(isHttpError(outcome, 404)).toBe(true);
		expect(outcome).toMatchObject({
			body: { message: messages.not_found, code: 'not_found' }
		});
	});
});
