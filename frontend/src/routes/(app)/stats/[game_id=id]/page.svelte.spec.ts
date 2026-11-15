import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, beforeEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../../layout.css';
import { invalidate } from '$app/navigation';
import type { GameOut, LeaderboardPageOut, RatingHistoryOut } from '#lib/api/client.ts';
import type { ApiResult } from '#lib/api/result.ts';
import { deferred, mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { resetAppState, setNavigating, setPage } from '#lib/testing/app-state.svelte.ts';
import {
	aGame,
	aLeaderboardEntry,
	aLeaderboardPage,
	alice,
	aRatingHistory,
	bob
} from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];
type History = Promise<ApiResult<RatingHistoryOut>>;
type Loaded = { game: GameOut; leaderboard: LeaderboardPageOut; history: History };

const tennis = aGame({ id: 7, name: 'Tennis', my_rating: 1532, my_rating_provisional: false });
const darts = aGame({ id: 8, name: 'Darts', my_rating: null, my_rating_provisional: null });

const mine = aLeaderboardEntry({ rank: 2, user: alice, rating: 1532 });
const leaderboard = aLeaderboardPage({
	items: [aLeaderboardEntry({ rank: 1, user: bob, rating: 1600 }), mine],
	me: mine
});

const loadGame = (search = '', game_id = 7) => {
	const depends = vi.fn();
	const url = new URL(`http://localhost/stats/${game_id}${search}`);
	const outcome = Promise.resolve()
		.then(() => load({ url, params: { game_id }, depends } as unknown as LoadEvent))
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

/** A fake backend for the page's three requests, each replaceable. */
function serve() {
	const server = mockApi();
	server.on('get', '/api/v1/games/{game_id}', () => ok(tennis));
	server.on('get', '/api/v1/games/{game_id}/leaderboard', () => ok(leaderboard));
	server.on('get', '/api/v1/me/games/{game_id}/rating-history', () => ok(aRatingHistory(3)));
	return server;
}

const loaded = (points: number): History =>
	Promise.resolve({ ok: true, data: aRatingHistory(points) });
const failed = (): History =>
	Promise.resolve({
		ok: false,
		problem: { status: 0, code: 'network', detail: 'Offline', fields: {}, form: [] }
	});
/** A history that settles when the test says so. */
function pending() {
	let settle!: (result: ApiResult<RatingHistoryOut>) => void;
	const promise: History = new Promise((resolve) => (settle = resolve));
	return { promise, settle };
}

const pageData = (
	history: History,
	game: GameOut = tennis,
	board: LeaderboardPageOut = leaderboard
) => ({ user: alice, game, leaderboard: board, history });

const show = (history: History, game: GameOut = tennis, board?: LeaderboardPageOut) =>
	render(Page, { data: pageData(history, game, board), params: { game_id: game.id } });

const graph = () => page.getByRole('region', { name: 'Your rating over time' });
/** The skeleton that stands in for the graph until its first result. */
const skeleton = () => graph().element().querySelector(':scope > [aria-hidden="true"]');
const figure = () => page.getByRole('figure');
const tableToggle = () => page.getByText('Show as table');

beforeEach(async () => {
	await page.viewport(414, 800);
});

afterEach(() => {
	resetAppState();
	vi.mocked(invalidate).mockClear();
});

describe("loading a game's stats", () => {
	it('asks for the game, its leaderboard and my rating history, and refreshes with the app', async () => {
		const server = serve();
		const { outcome, depends } = loadGame();

		const data = (await outcome) as Loaded;
		expect(data).toMatchObject({ game: tennis, leaderboard });
		expect(await data.history).toEqual({ ok: true, data: aRatingHistory(3) });
		expect(depends).toHaveBeenCalledWith('app:data');

		expect(server.calls('get', '/api/v1/games/{game_id}')[0].path).toBe('/api/v1/games/7');
		const [board] = server.calls('get', '/api/v1/games/{game_id}/leaderboard');
		expect(board.path).toBe('/api/v1/games/7/leaderboard');
		expect(Object.fromEntries(board.query)).toEqual({ page: '1', page_size: '50' });
		const [history] = server.calls('get', '/api/v1/me/games/{game_id}/rating-history');
		expect(history.path).toBe('/api/v1/me/games/7/rating-history');
	});

	it('asks for the page in the address', async () => {
		const server = serve();
		await loadGame('?page=3').outcome;
		const [board] = server.calls('get', '/api/v1/games/{game_id}/leaderboard');
		expect(board.query.get('page')).toBe('3');
	});

	it.each(['?page=abc', '?page=0', '?page=-2'])(
		'asks for the first page for %s',
		async (search) => {
			const server = serve();
			await loadGame(search).outcome;
			const [board] = server.calls('get', '/api/v1/games/{game_id}/leaderboard');
			expect(board.query.get('page')).toBe('1');
		}
	);

	it('asks for everything at once', async () => {
		const server = serve();
		const board = deferred<LeaderboardPageOut>();
		server.on('get', '/api/v1/games/{game_id}/leaderboard', board.handler);

		const { outcome } = loadGame();
		await vi.waitFor(() => {
			expect(server.calls('get', '/api/v1/games/{game_id}')).toHaveLength(1);
			expect(server.calls('get', '/api/v1/me/games/{game_id}/rating-history')).toHaveLength(
				1
			);
		});
		board.resolve(ok(leaderboard));
		expect(await outcome).toMatchObject({ leaderboard });
	});

	it("doesn't wait for the rating history", async () => {
		const server = serve();
		const history = deferred<RatingHistoryOut>();
		server.on('get', '/api/v1/me/games/{game_id}/rating-history', history.handler);

		const data = (await loadGame().outcome) as Loaded;
		expect(data).toMatchObject({ game: tennis, leaderboard });

		history.resolve(ok(aRatingHistory(2)));
		expect(await data.history).toEqual({ ok: true, data: aRatingHistory(2) });
	});

	it("still shows the page when the rating history fails, and the failure isn't thrown", async () => {
		const server = serve();
		server.on('get', '/api/v1/me/games/{game_id}/rating-history', () => networkError());

		const data = (await loadGame().outcome) as Loaded;
		expect(data).toMatchObject({ game: tennis, leaderboard });
		expect(await data.history).toMatchObject({ ok: false, problem: { code: 'network' } });
	});

	it("shows the 404 page for a game that doesn't exist", async () => {
		const server = serve();
		server.on('get', '/api/v1/games/{game_id}', () => problem(404, 'not_found'));
		server.on('get', '/api/v1/games/{game_id}/leaderboard', () => problem(404, 'not_found'));
		server.on('get', '/api/v1/me/games/{game_id}/rating-history', () =>
			problem(404, 'not_found')
		);
		expect(isHttpError(await loadGame('', 99).outcome, 404)).toBe(true);
	});

	it("shows the error page when the server can't be reached", async () => {
		const server = serve();
		server.on('get', '/api/v1/games/{game_id}/leaderboard', () => networkError());
		expect(isHttpError(await loadGame().outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		const server = serve();
		server.on('get', '/api/v1/games/{game_id}', () => problem(401, 'unauthorized'));
		expect(isRedirect(await loadGame().outcome)).toBe(true);
	});
});

describe("a game's stats", () => {
	it('names the page after the game', async () => {
		await show(loaded(3));
		await expect.element(page.getByRole('heading', { level: 1 })).toHaveTextContent('Tennis');
		expect(document.title).toBe('Tennis stats · OpenLadder');
	});

	it('shows my rating and rank, with a way to play', async () => {
		await show(loaded(3));
		const position = page.getByRole('region', { name: 'Your position' });
		await expect.element(position.getByText('1532')).toBeVisible();
		await expect.element(position.getByText('#2, silver')).toBeVisible();
		await expect
			.element(position.getByRole('link', { name: 'Play Tennis' }))
			.toHaveAttribute('href', '/play/7');
	});

	it("says when I'm provisional, without a rank", async () => {
		const settling = aLeaderboardEntry({ rank: null, provisional: true, rating: 1490 });
		await show(
			loaded(3),
			{ ...tennis, my_rating: 1490, my_rating_provisional: true },
			aLeaderboardPage({ items: [settling], me: settling })
		);
		const position = page.getByRole('region', { name: 'Your position' });
		await expect.element(position.getByText('1490')).toBeVisible();
		await expect.element(position.getByText(/^Provisional/)).toBeVisible();
		await expect.element(position.getByText('Not ranked yet')).toBeVisible();
	});

	it("says when I'm not rated in the game", async () => {
		await show(loaded(0), darts, aLeaderboardPage({ items: [], me: null }));
		const position = page.getByRole('region', { name: 'Your position' });
		await expect.element(position.getByText('No rating yet')).toBeVisible();
		await expect.element(position.getByText('Not rated yet')).toBeVisible();
		await expect
			.element(page.getByText('Play a match in Darts to start your graph.'))
			.toBeVisible();
		await expect.element(page.getByText('Nobody has a rating in Darts yet.')).toBeVisible();
	});

	it('lists the leaderboard, with my row', async () => {
		await show(loaded(3));
		const table = page.getByRole('table', { name: 'Leaderboard for Tennis' });
		await expect.element(table).toBeVisible();
		await expect
			.element(table.getByRole('row', { name: /alice \(you\)/ }))
			.toHaveAttribute('aria-current', 'true');
	});

	it('dims the leaderboard while another page of it loads', async () => {
		setPage({ url: new URL('http://localhost/stats/7') });
		await show(loaded(3));
		const board = page.getByRole('table', { name: 'Leaderboard for Tennis' });
		const busy = () => board.element().closest('[aria-busy]');
		expect(busy()).toBeNull();

		setNavigating({ to: { url: new URL('http://localhost/stats/7?page=2') } });
		await vi.waitFor(() => expect(busy()?.getAttribute('aria-busy')).toBe('true'));
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		const long = 'Extraordinarily';
		const settling = aLeaderboardEntry({
			rank: null,
			provisional: true,
			rating: 1490,
			user: { id: 9, username: 'someone_with_a_long_username' }
		});
		await show(
			loaded(40),
			{ ...tennis, name: long, my_rating: 1490, my_rating_provisional: true },
			aLeaderboardPage({
				items: [...leaderboard.items, settling],
				me: mine,
				count: 120,
				num_pages: 3
			})
		);
		await expect.element(figure()).toBeVisible();
		await tableToggle().click();
		// The graph's data table may scroll sideways inside its own box (RatingChart's spec)
		const scrollBox = figure().element().querySelector('details table')!.parentElement!;
		const wide = [...document.body.querySelectorAll('*')]
			.filter((el) => !scrollBox.contains(el) || el === scrollBox)
			.filter((el) => el.getBoundingClientRect().right > 321)
			.map(
				(el) =>
					`${el.tagName}.${el.getAttribute('class')} ${Math.round(el.getBoundingClientRect().right)}`
			);
		expect(wide).toEqual([]);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);
	});
});

describe("the game's rating graph", () => {
	it('shows a skeleton until the history arrives, then the graph', async () => {
		const history = pending();
		await show(history.promise);

		await expect.element(graph()).toBeVisible();
		expect(skeleton()).not.toBeNull();
		expect(skeleton()?.getBoundingClientRect().height).toBe(240);
		await expect.element(figure()).not.toBeInTheDocument();
		// The leaderboard doesn't wait for it
		await expect
			.element(page.getByRole('table', { name: 'Leaderboard for Tennis' }))
			.toBeVisible();

		history.settle({ ok: true, data: aRatingHistory(5) });
		await expect.element(figure()).toHaveAccessibleName(/^Your last 5 rated matches in Tennis/);
		expect(skeleton()).toBeNull();
	});

	it('keeps the graph and its open table while a refresh loads, then shows the new points', async () => {
		const screen = await show(loaded(4));
		await expect.element(figure()).toHaveAccessibleName(/^Your last 4 rated matches/);
		await tableToggle().click();
		const details = tableToggle().element().closest('details')!;
		expect(details.open).toBe(true);

		const refresh = pending();
		await screen.rerender({ data: pageData(refresh.promise) });
		expect(skeleton()).toBeNull();
		await expect.element(figure()).toHaveAccessibleName(/^Your last 4 rated matches/);

		refresh.settle({ ok: true, data: aRatingHistory(6) });
		await expect.element(figure()).toHaveAccessibleName(/^Your last 6 rated matches/);
		// The same table, still open, with a row per point
		expect(tableToggle().element().closest('details')).toBe(details);
		expect(details.open).toBe(true);
		expect(details.querySelectorAll('tbody tr')).toHaveLength(6);
	});

	it('keeps the last points when a refresh fails', async () => {
		const screen = await show(loaded(4));
		await expect.element(figure()).toHaveAccessibleName(/^Your last 4 rated matches/);

		await screen.rerender({ data: pageData(failed()) });
		await new Promise((resolve) => setTimeout(resolve, 50));
		await expect.element(figure()).toHaveAccessibleName(/^Your last 4 rated matches/);
		await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
	});

	it('ignores a refresh that a newer one overtook', async () => {
		const screen = await show(loaded(2));
		const slow = pending();
		await screen.rerender({ data: pageData(slow.promise) });
		await screen.rerender({ data: pageData(loaded(5)) });
		await expect.element(figure()).toHaveAccessibleName(/^Your last 5 rated matches/);

		slow.settle({ ok: true, data: aRatingHistory(3) });
		await new Promise((resolve) => setTimeout(resolve, 50));
		await expect.element(figure()).toHaveAccessibleName(/^Your last 5 rated matches/);
	});

	it("offers Retry when the history doesn't load, and keeps the leaderboard", async () => {
		const screen = await show(failed());
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't load your rating history.");
		await expect
			.element(page.getByRole('table', { name: 'Leaderboard for Tennis' }))
			.toBeVisible();

		vi.mocked(invalidate).mockImplementationOnce(async () => {
			await screen.rerender({ data: pageData(loaded(3)) });
		});
		await page.getByRole('button', { name: 'Retry' }).click();

		expect(invalidate).toHaveBeenCalledWith('app:data');
		await expect.element(figure()).toHaveAccessibleName(/^Your last 3 rated matches/);
		await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
		// The button went away with the alert, so the focus moves to the graph's heading
		await expect
			.element(page.getByRole('heading', { name: 'Your rating over time' }))
			.toHaveFocus();
	});

	it('keeps offering Retry while the history keeps failing', async () => {
		const screen = await show(failed());
		vi.mocked(invalidate).mockImplementationOnce(async () => {
			await screen.rerender({ data: pageData(failed()) });
		});
		const retry = page.getByRole('button', { name: 'Retry' });
		await retry.click();

		expect(invalidate).toHaveBeenCalledTimes(1);
		await expect.element(retry).toBeVisible();
		await expect.element(retry).not.toHaveAttribute('aria-busy');
	});

	it("never shows one game's points under another's name", async () => {
		const screen = await show(loaded(4));
		await expect.element(figure()).toHaveAccessibleName(/rated matches in Tennis/);

		const next = pending();
		await screen.rerender({
			data: pageData(next.promise, darts, aLeaderboardPage({ items: [], me: null }))
		});
		await expect.element(page.getByRole('heading', { level: 1 })).toHaveTextContent('Darts');
		await expect.element(figure()).not.toBeInTheDocument();
		expect(skeleton()).not.toBeNull();

		next.settle({ ok: true, data: aRatingHistory(2) });
		await expect.element(figure()).toHaveAccessibleName(/rated matches in Darts/);
	});
});
