import { isHttpError, isRedirect } from '@sveltejs/kit';
import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../../layout.css';
import type { MatchOut } from '#lib/api/client.ts';
import { queue } from '#lib/stores/queue.svelte.ts';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { resetAppState } from '#lib/testing/app-state.svelte.ts';
import { aMatch, alice, aQueueRef } from '#lib/testing/fixtures.ts';
import { advance } from '#lib/testing/live.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const MATCH = '/api/v1/matches/{match_id}';

type LoadEvent = Parameters<typeof load>[0];

const loadMatch = (match_id: number) =>
	Promise.resolve()
		.then(() =>
			load({
				url: new URL(`http://localhost/matches/${match_id}`),
				params: { match_id }
			} as unknown as LoadEvent)
		)
		.catch((thrown: unknown) => thrown);

const singles = aMatch({ id: 4 });
const doubles = aMatch({
	id: 5,
	queue: aQueueRef({ id: 2, name: 'Doubles' })
});

const props = (match: MatchOut) => ({
	data: { user: alice, match },
	params: { match_id: match.id }
});

afterEach(() => {
	queue.reset();
	resetAppState();
	vi.clearAllMocks();
	vi.useRealTimers();
});

describe('loading a match', () => {
	it('asks for the match by its id', async () => {
		const server = mockApi();
		server.on('get', MATCH, () => ok(singles));
		expect(await loadMatch(4)).toEqual({ match: singles });
		expect(server.calls()[0].path).toBe('/api/v1/matches/4');
	});

	it("shows the match's 404 page for a match that isn't mine", async () => {
		mockApi().on('get', MATCH, () => problem(404, 'not_found'));
		const outcome = await loadMatch(99);
		expect(isHttpError(outcome, 404)).toBe(true);
		expect(outcome).toMatchObject({ body: { code: 'not_found' } });
	});

	it("shows the error page when the server can't be reached", async () => {
		mockApi().on('get', MATCH, () => networkError());
		expect(isHttpError(await loadMatch(4), 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		mockApi().on('get', MATCH, () => problem(401, 'unauthorized'));
		const outcome = await loadMatch(4);
		expect(isRedirect(outcome)).toBe(true);
		expect(outcome).toMatchObject({ location: '/login?next=%2Fmatches%2F4&reason=expired' });
	});
});

describe('the match page', () => {
	it('shows the room, and names the page after what it needs', async () => {
		mockApi().on('get', MATCH, () => ok(singles));
		await render(Page, props(singles));
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Tennis · Singles');
		await expect
			.element(page.getByRole('heading', { name: 'Report the result' }))
			.toBeVisible();
		expect(document.title).toBe('Report score · Tennis · OpenLadder');
	});

	it('starts over for another match id, and polls only that match', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		server.on('get', MATCH, ({ params }) =>
			ok(Number(params.match_id) === doubles.id ? doubles : singles)
		);
		const acknowledge = vi.spyOn(queue, 'acknowledge');
		const screen = render(Page, props(singles));
		flushSync();
		await advance(2000);
		expect(server.calls('get', MATCH).map(({ path }) => path)).toEqual(['/api/v1/matches/4']);
		expect(acknowledge).toHaveBeenLastCalledWith(4);

		// Kit keeps the page component and only hands it new data
		await screen.rerender(props(doubles));
		const before = server.calls('get', MATCH).length;
		await advance(10_000);

		const after = server.calls('get', MATCH).slice(before);
		expect(after.map(({ path }) => path)).toEqual(Array(5).fill('/api/v1/matches/5'));
		expect(acknowledge).toHaveBeenLastCalledWith(5);
		expect(page.getByRole('heading', { level: 1 }).element().textContent).toContain(
			'Tennis · Doubles'
		);
	});
});
