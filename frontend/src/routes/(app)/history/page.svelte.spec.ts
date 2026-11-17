import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import { goto } from '$app/navigation';
import type { GameOut, MatchHistoryPageOut } from '#lib/api/client.ts';
import { deferred, mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { resetAppState, setNavigating, setPage } from '#lib/testing/app-state.svelte.ts';
import { aGame, aHistoryPage, alice, aMatchSummary, aQueueRef } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];

const tennis = aGame({ id: 1, name: 'Tennis' });
const chess = aGame({ id: 2, name: 'Chess' });

const singles = aQueueRef({ id: 1, name: 'Singles', game: { id: 1, name: 'Tennis' } });
const blitz = aQueueRef({ id: 5, name: 'Blitz', game: { id: 2, name: 'Chess' } });
const history = aHistoryPage({
	items: [
		aMatchSummary({ id: 12, queue: blitz, rating_after: 1520, rating_delta: 20 }),
		aMatchSummary({ id: 11, queue: singles, rating_after: 1488, rating_delta: -12 })
	]
});

const loadHistory = (search = '') => {
	const depends = vi.fn();
	const url = new URL(`http://localhost/history${search}`);
	const outcome = Promise.resolve()
		.then(() => load({ url, depends } as unknown as LoadEvent))
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

/** A fake backend for the page's two requests. */
function serve() {
	const server = mockApi();
	server.on('get', '/api/v1/me/matches', () => ok(history));
	server.on('get', '/api/v1/games', () => ok([tennis, chess]));
	return server;
}

const matchesQuery = (server: ReturnType<typeof mockApi>) =>
	Object.fromEntries(server.calls('get', '/api/v1/me/matches')[0].query);

const show = (
	matches: MatchHistoryPageOut = history,
	games: GameOut[] = [tennis, chess],
	game: number | null = null
) => render(Page, { data: { user: alice, history: matches, games, game }, params: {} });

const filter = () => page.getByRole('combobox', { name: 'Game' });

afterEach(() => {
	resetAppState();
	vi.mocked(goto).mockClear();
});

describe('loading my match history', () => {
	it('asks for the first page of my matches in every game, and refreshes with the app', async () => {
		const server = serve();
		const { outcome, depends } = loadHistory();

		expect(await outcome).toEqual({ history, games: [tennis, chess], game: null });
		expect(matchesQuery(server)).toEqual({ page: '1', page_size: '20' });
		expect(depends).toHaveBeenCalledWith('app:data');
	});

	it('asks for the game and page in the address', async () => {
		const server = serve();
		const { outcome } = loadHistory('?game=2&page=3');

		expect(await outcome).toMatchObject({ game: 2 });
		expect(matchesQuery(server)).toEqual({ page: '3', page_size: '20', game_id: '2' });
	});

	it.each(['?page=abc', '?page=0', '?page=1.5'])(
		'asks for the first page for %s',
		async (search) => {
			const server = serve();
			await loadHistory(search).outcome;
			expect(matchesQuery(server).page).toBe('1');
		}
	);

	it.each(['?game=abc', '?game=0', '?game='])('shows every game for %s', async (search) => {
		const server = serve();
		expect(await loadHistory(search).outcome).toMatchObject({ game: null });
		expect(matchesQuery(server)).not.toHaveProperty('game_id');
	});

	it('asks for both at once', async () => {
		const server = serve();
		const matches = deferred<MatchHistoryPageOut>();
		server.on('get', '/api/v1/me/matches', matches.handler);

		const { outcome } = loadHistory();
		await vi.waitFor(() => expect(server.calls('get', '/api/v1/games')).toHaveLength(1));
		matches.resolve(ok(history));
		expect(await outcome).toMatchObject({ history });
	});

	it("shows the error page when the server can't be reached", async () => {
		const server = serve();
		server.on('get', '/api/v1/me/matches', () => networkError());
		expect(isHttpError(await loadHistory().outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		const server = serve();
		server.on('get', '/api/v1/me/matches', () => problem(401, 'unauthorized'));
		server.on('get', '/api/v1/games', () => problem(401, 'unauthorized'));
		expect(isRedirect(await loadHistory().outcome)).toBe(true);
	});
});

describe('Match history', () => {
	it('names the page, and lists my matches', async () => {
		await show();
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Match history');
		expect(document.title).toBe('History · OpenLadder');
		await expect
			.element(page.getByRole('link', { name: /Chess · Blitz/ }))
			.toHaveAttribute('href', '/matches/12');
		await expect
			.element(page.getByRole('link', { name: /Tennis · Singles/ }))
			.toHaveAttribute('href', '/matches/11');
	});

	it('filters by game, back on the first page, keeping focus and scroll', async () => {
		await show(aHistoryPage({ ...history, page: 2, num_pages: 3, count: 50 }));
		await expect.element(filter()).toHaveValue('');
		expect(
			filter()
				.getByRole('option')
				.elements()
				.map((option) => option.textContent)
		).toEqual(['All games', 'Tennis', 'Chess']);

		await filter().selectOptions('Chess');
		expect(goto).toHaveBeenCalledWith('/history?game=2', { reset: false });
	});

	it('shows the chosen game, and goes back to every game', async () => {
		await show(aHistoryPage({ items: [history.items[0]] }), [tennis, chess], 2);
		await expect.element(filter()).toHaveValue('2');

		await filter().selectOptions('All games');
		expect(goto).toHaveBeenCalledWith('/history', { reset: false });
	});

	it('has no filter with only one game to choose', async () => {
		await show(history, [tennis]);
		await expect.element(page.getByRole('list')).toBeVisible();
		await expect.element(filter()).not.toBeInTheDocument();
	});

	it('keeps the filter when the chosen game is the only one', async () => {
		await show(aHistoryPage({ items: [] }), [tennis], 1);
		await expect.element(filter()).toHaveValue('1');
	});

	it('names the game when it has no matches', async () => {
		await show(aHistoryPage({ items: [] }), [tennis, chess], 2);
		await expect.element(page.getByText('No Chess matches yet.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Show all games' }))
			.toHaveAttribute('href', '/history');
	});

	it('invites me to play before my first match', async () => {
		await show(aHistoryPage({ items: [] }));
		await expect.element(page.getByText('No matches yet.')).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Find a match' }))
			.toHaveAttribute('href', '/play');
	});

	it('links to the other pages, keeping the filter', async () => {
		await show(aHistoryPage({ ...history, page: 2, num_pages: 3, count: 50 }), undefined, 2);
		await expect
			.element(page.getByRole('link', { name: /Next/ }))
			.toHaveAttribute('href', '/history?game=2&page=3');
		await expect
			.element(page.getByRole('link', { name: /Previous/ }))
			.toHaveAttribute('href', '/history?game=2');
	});

	it('dims the list while another page or game loads', async () => {
		setPage({ url: new URL('http://localhost/history') });
		await show();
		const list = page.getByRole('list');
		const busy = () => list.element().closest('[aria-busy]');
		expect(busy()).toBeNull();

		setNavigating({ to: { url: new URL('http://localhost/history?game=2') } });
		await vi.waitFor(() => expect(busy()?.getAttribute('aria-busy')).toBe('true'));
	});

	it("doesn't dim the list while leaving the page", async () => {
		setPage({ url: new URL('http://localhost/history') });
		await show();
		setNavigating({ to: { url: new URL('http://localhost/matches/12') } });
		await expect.element(page.getByRole('list')).toBeVisible();
		expect(page.getByRole('list').element().closest('[aria-busy]')).toBeNull();
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		const long = aQueueRef({
			name: 'A queue with a very long name',
			game: { id: 1, name: 'Extraordinarily long game name' }
		});
		await show(
			aHistoryPage({
				items: [
					aMatchSummary({ id: 3, queue: long, provisional: true }),
					aMatchSummary({
						id: 2,
						queue: long,
						status: 'awaiting_confirmation',
						needs_my_confirmation: true,
						concluded_at: null,
						rating_after: null,
						provisional: null,
						rating_delta: null
					})
				],
				page: 2,
				num_pages: 5,
				count: 90
			}),
			[{ ...tennis, name: 'Extraordinarily long game name' }, chess]
		);
		const wide = [...document.body.querySelectorAll('*')]
			.filter((el) => el.getBoundingClientRect().right > 321)
			.map(
				(el) =>
					`${el.tagName}.${el.getAttribute('class')} ${Math.round(el.getBoundingClientRect().right)}`
			);
		expect(wide).toEqual([]);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	});
});
