import { isHttpError, isRedirect } from '@sveltejs/kit';
import { describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import type { GameOut, UserStatsOut } from '#lib/api/client.ts';
import { SETTLE_MATCHES } from '#lib/format.ts';
import { deferred, mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { aGame, aGameStats, alice, aStats } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];

const loadStats = () => {
	const depends = vi.fn();
	const outcome = Promise.resolve()
		.then(() =>
			load({ url: new URL('http://localhost/stats'), depends } as unknown as LoadEvent)
		)
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

const show = (stats: UserStatsOut, games: GameOut[]) =>
	render(Page, { data: { user: alice, stats, games }, params: {} });

const tennis = aGame({ id: 1, name: 'Tennis' });
const chess = aGame({ id: 2, name: 'Chess' });
const tennisStats = aGameStats({
	game: { id: 1, name: 'Tennis' },
	rating: 1532,
	rank: 3,
	players_ranked: 12,
	matches_played: 14
});

describe('loading my stats', () => {
	it('asks for my stats and every game, and refreshes with the app', async () => {
		const server = mockApi();
		const stats = aStats({ games: [tennisStats] });
		server.on('get', '/api/v1/me/stats', () => ok(stats));
		server.on('get', '/api/v1/games', () => ok([tennis, chess]));

		const { outcome, depends } = loadStats();

		expect(await outcome).toEqual({ stats, games: [tennis, chess] });
		expect(depends).toHaveBeenCalledWith('app:data');
	});

	it('asks for both at once', async () => {
		const server = mockApi();
		const stats = deferred<UserStatsOut>();
		server.on('get', '/api/v1/me/stats', stats.handler);
		server.on('get', '/api/v1/games', () => ok([tennis]));

		const { outcome } = loadStats();
		await vi.waitFor(() => expect(server.calls('get', '/api/v1/games')).toHaveLength(1));
		stats.resolve(ok(aStats()));
		expect(await outcome).toMatchObject({ games: [tennis] });
	});

	it("shows the error page when the server can't be reached", async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me/stats', () => networkError());
		server.on('get', '/api/v1/games', () => ok([tennis]));
		expect(isHttpError(await loadStats().outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/me/stats', () => problem(401, 'unauthorized'));
		server.on('get', '/api/v1/games', () => problem(401, 'unauthorized'));
		expect(isRedirect(await loadStats().outcome)).toBe(true);
	});
});

describe('Stats', () => {
	it('names the page', async () => {
		await show(aStats({ games: [tennisStats] }), [tennis]);
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Your stats');
		expect(document.title).toBe('Stats · OpenLadder');
	});

	it('shows the tiles and every game', async () => {
		await show(aStats({ games: [tennisStats] }), [tennis, chess]);

		const tiles = page.getByRole('region', { name: 'At a glance' });
		await expect.element(tiles.getByText('Highest rating')).toBeVisible();
		await expect.element(tiles.getByText('Best rank')).toBeVisible();

		const games = page.getByRole('region', { name: 'Games' });
		await expect
			.element(games.getByRole('link', { name: /Tennis/ }))
			.toHaveTextContent('#3 of 12 · 14 matches');
		await expect
			.element(games.getByRole('link', { name: /Chess/ }))
			.toHaveTextContent('Not played yet');
	});

	it('invites me to play before I have stats, and still lists the games', async () => {
		await show(aStats({ games: [] }), [tennis, chess]);

		await expect.element(page.getByText('No stats yet.')).toBeVisible();
		await expect
			.element(
				page.getByText('Finish a match and your rating, rank and history appear here.')
			)
			.toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Find a match' }))
			.toHaveAttribute('href', '/play');
		await expect
			.element(page.getByRole('region', { name: 'At a glance' }))
			.not.toBeInTheDocument();
		await expect
			.element(
				page.getByRole('region', { name: 'Games' }).getByRole('link', { name: /Chess/ })
			)
			.toHaveAttribute('href', '/stats/2');
	});

	it('lists no games when there are none', async () => {
		await show(aStats({ games: [] }), []);
		await expect.element(page.getByText('No stats yet.')).toBeVisible();
		await expect.element(page.getByRole('region', { name: 'Games' })).not.toBeInTheDocument();
	});

	it('explains how ratings work', async () => {
		await show(aStats({ games: [tennisStats] }), [tennis]);
		const explanation = page.getByText(/^Your rating is a cautious estimate/);
		await page.getByText('How ratings work').click();
		await expect
			.element(explanation)
			.toHaveTextContent(
				`It starts at 1500 and settles over your first ${SETTLE_MATCHES} matches. Until then you're provisional: listed on the leaderboard, but not ranked.`
			);
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		const long = 'Extraordinarily long game name';
		await show(
			aStats({
				games: [
					{ ...tennisStats, game: { id: 1, name: long }, provisional: true, rank: null },
					aGameStats({ game: { id: 2, name: 'Chess' }, rank: 1, matches_played: 1234 })
				]
			}),
			[{ ...tennis, name: long }, chess]
		);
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
