import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../layout.css';
import type { GameOut, MatchSummaryOut } from '#lib/api/client.ts';
import { queue } from '#lib/stores/queue.svelte.ts';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import {
	aGame,
	aHistoryPage,
	alice,
	aMatchSummary,
	aQueueRef,
	aStatus
} from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];

const loadHome = () => {
	const depends = vi.fn();
	const outcome = Promise.resolve()
		.then(() => load({ url: new URL('http://localhost/'), depends } as unknown as LoadEvent))
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

function show({
	games = [aGame()],
	recent = []
}: {
	games?: GameOut[];
	recent?: MatchSummaryOut[];
}) {
	return render(Page, { data: { user: alice, games, recent }, params: {} });
}

afterEach(() => queue.reset());

describe('loading Home', () => {
	it('asks for the games and my 5 latest matches, and refreshes with the app', async () => {
		const server = mockApi();
		const games = [aGame()];
		const recent = [aMatchSummary()];
		server.on('get', '/api/v1/games', () => ok(games));
		server.on('get', '/api/v1/me/matches', () => ok(aHistoryPage({ items: recent })));

		const { outcome, depends } = loadHome();

		expect(await outcome).toEqual({ games, recent });
		expect(server.calls('get', '/api/v1/me/matches')[0].query.get('page_size')).toBe('5');
		expect(depends).toHaveBeenCalledWith('app:data');
	});

	it("shows the error page when the server can't be reached", async () => {
		const server = mockApi();
		server.on('get', '/api/v1/games', () => networkError());
		server.on('get', '/api/v1/me/matches', () => ok(aHistoryPage()));
		const outcome = await loadHome().outcome;
		expect(isHttpError(outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/games', () => problem(401, 'unauthorized'));
		server.on('get', '/api/v1/me/matches', () => problem(401, 'unauthorized'));
		const outcome = await loadHome().outcome;
		expect(isRedirect(outcome)).toBe(true);
	});
});

describe('Home', () => {
	it('greets the user, and names the page', async () => {
		await show({});
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Welcome back, alice!');
		expect(document.title).toBe('Home · OpenLadder');
	});

	it('shows the status card', async () => {
		queue.status = aStatus('not_searching');
		await show({});
		await expect.element(page.getByRole('region', { name: 'Your status' })).toBeVisible();
		await expect.element(page.getByRole('heading', { name: 'Ready to play?' })).toBeVisible();
	});

	it('lists the games I have a rating in, linking to their stats', async () => {
		const games = [
			aGame({ id: 1, name: 'Tennis', my_rating: 1532, my_rating_provisional: false }),
			aGame({ id: 2, name: 'Chess', my_rating: null }),
			aGame({ id: 3, name: 'Darts', my_rating: 1488, my_rating_provisional: true })
		];
		await show({ games });

		const list = page.getByRole('region', { name: 'Your games' }).getByRole('listitem');
		await expect.element(list.first()).toHaveTextContent('Tennis');
		await expect.element(list.first()).toHaveTextContent('1532');
		await expect.element(list.nth(1)).toHaveTextContent('Darts');
		await expect.element(list.nth(1)).toHaveTextContent('Provisional');
		expect(list.elements()).toHaveLength(2);
		await expect
			.element(page.getByRole('link', { name: /Tennis/ }))
			.toHaveAttribute('href', '/stats/1');
	});

	it("says when I haven't played yet", async () => {
		await show({ games: [aGame({ my_rating: null })] });
		const games = page.getByRole('region', { name: 'Your games' });
		await expect.element(games).toHaveTextContent("You haven't played yet.");
		await expect
			.element(games.getByRole('link', { name: 'Find a match' }))
			.toHaveAttribute('href', '/play');
	});

	it('lists my recent matches, with a link to all of them', async () => {
		const recent = [
			aMatchSummary({ id: 9, rating_delta: 12 }),
			aMatchSummary({ id: 8, queue: aQueueRef({ name: 'Doubles' }), rating_delta: -8 })
		];
		await show({ recent });

		const matches = page.getByRole('region', { name: 'Recent matches' });
		await expect.element(matches.getByRole('listitem').first()).toHaveTextContent('up 12');
		await expect.element(matches.getByRole('listitem').nth(1)).toHaveTextContent('Doubles');
		await expect
			.element(matches.getByRole('link', { name: 'See all matches' }))
			.toHaveAttribute('href', '/history');
		await expect
			.element(matches.getByRole('link', { name: /Singles/ }))
			.toHaveAttribute('href', '/matches/9');
	});

	it('says when there are no matches yet', async () => {
		await show({ recent: [] });
		const matches = page.getByRole('region', { name: 'Recent matches' });
		await expect.element(matches).toHaveTextContent('No matches yet.');
		await expect.element(matches).toHaveTextContent('Your matches will show up here.');
		await expect.element(matches.getByRole('link')).not.toBeInTheDocument();
	});

	it('links to the other sections', async () => {
		await show({});
		const explore = page.getByRole('region', { name: 'Explore' });
		for (const [name, href] of [
			['Play', '/play'],
			['Stats', '/stats'],
			['History', '/history']
		]) {
			await expect
				.element(explore.getByRole('link', { name: new RegExp(`^${name}`) }))
				.toHaveAttribute('href', href);
		}
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		await show({
			games: [aGame({ name: 'Extraordinarily long game name', my_rating: 1500 })],
			recent: [aMatchSummary()]
		});
		const wide = [...document.body.querySelectorAll('*')]
			.filter((el) => el.getBoundingClientRect().right > 321)
			.map(
				(el) =>
					`${el.tagName}.${el.className} ${Math.round(el.getBoundingClientRect().right)}`
			);
		expect(wide).toEqual([]);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	});
});
