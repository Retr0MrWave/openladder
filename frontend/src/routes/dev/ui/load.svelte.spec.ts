import { isHttpError } from '@sveltejs/kit';
import { describe, expect, it, vi } from 'vitest';
import { load } from './+page.ts';

// The built app: the tests themselves run on a dev server
vi.mock('$app/env', () => ({ browser: true, building: false, dev: false, version: 'test' }));

describe('/dev/ui in the built app', () => {
	it('is a 404', async () => {
		const failure = await Promise.resolve()
			.then(() => load({} as Parameters<typeof load>[0]))
			.catch((caught: unknown) => caught);
		expect(isHttpError(failure, 404)).toBe(true);
	});
});
