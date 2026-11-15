import { isHttpError, isRedirect } from '@sveltejs/kit';
import { describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../../layout.css';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { aMatch, alice } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const CURRENT = '/api/v1/matches/current';

type LoadEvent = Parameters<typeof load>[0];

const loadCurrent = () =>
	Promise.resolve()
		.then(() =>
			load({ url: new URL('http://localhost/matches/current') } as unknown as LoadEvent)
		)
		.catch((thrown: unknown) => thrown);

describe('loading my current match', () => {
	it('goes to the room of my current match', async () => {
		mockApi().on('get', CURRENT, () => ok(aMatch({ id: 4 })));
		const outcome = await loadCurrent();
		expect(isRedirect(outcome)).toBe(true);
		expect(outcome).toMatchObject({ status: 307, location: '/matches/4' });
	});

	it('stays here when I have no match', async () => {
		mockApi().on('get', CURRENT, () => problem(404, 'no_current_match'));
		expect(await loadCurrent()).toEqual({ match: null });
	});

	it("shows the error page when the server can't be reached", async () => {
		mockApi().on('get', CURRENT, () => networkError());
		expect(isHttpError(await loadCurrent(), 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		mockApi().on('get', CURRENT, () => problem(401, 'unauthorized'));
		const outcome = await loadCurrent();
		expect(isRedirect(outcome)).toBe(true);
		expect(outcome).toMatchObject({
			location: '/login?next=%2Fmatches%2Fcurrent&reason=expired'
		});
	});
});

describe('with no current match', () => {
	it('says so, and offers to find one', async () => {
		await render(Page, { data: { user: alice, match: null }, params: {} });
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Your match');
		await expect.element(page.getByText("You're not in a match right now.")).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Find a match' }))
			.toHaveAttribute('href', '/play');
		expect(document.title).toBe('Your match · OpenLadder');
	});
});
