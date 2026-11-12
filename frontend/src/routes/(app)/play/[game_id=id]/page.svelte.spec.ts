import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../../layout.css';
import type { GameOut } from '#lib/api/client.ts';
import { queue } from '#lib/stores/queue.svelte.ts';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { aGame, alice, aQueue, aStatus, aTicket, aQueueRef } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];

const loadGame = (game_id: number) => {
	const depends = vi.fn();
	const url = new URL(`http://localhost/play/${game_id}`);
	const outcome = Promise.resolve()
		.then(() => load({ url, params: { game_id }, depends } as unknown as LoadEvent))
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

const tennis = aGame({
	id: 7,
	name: 'Tennis',
	queues: [
		aQueue({ id: 1, name: 'Singles', team_sizes: [1, 1] }),
		aQueue({ id: 2, name: 'Doubles', team_sizes: [2, 2] })
	]
});

const show = (game: GameOut) =>
	render(Page, { data: { user: alice, game }, params: { game_id: game.id } });

afterEach(() => queue.reset());

describe("loading a game's queues", () => {
	it('asks for the game, and refreshes with the app', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/games/{game_id}', ({ params }) =>
			ok({ ...tennis, id: Number(params.game_id) })
		);

		const { outcome, depends } = loadGame(7);

		expect(await outcome).toEqual({ game: tennis });
		expect(server.calls()[0].path).toBe('/api/v1/games/7');
		expect(depends).toHaveBeenCalledWith('app:data');
	});

	it("shows the game's 404 page for an unknown game", async () => {
		mockApi().on('get', '/api/v1/games/{game_id}', () => problem(404, 'not_found'));
		expect(isHttpError(await loadGame(99).outcome, 404)).toBe(true);
	});

	it("shows the error page when the server can't be reached", async () => {
		mockApi().on('get', '/api/v1/games/{game_id}', () => networkError());
		expect(isHttpError(await loadGame(7).outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		mockApi().on('get', '/api/v1/games/{game_id}', () => problem(401, 'unauthorized'));
		expect(isRedirect(await loadGame(7).outcome)).toBe(true);
	});
});

describe("a game's queues", () => {
	it('asks to choose a queue, and names the page', async () => {
		queue.status = aStatus('not_searching');
		await show(tennis);
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Choose a queue for Tennis');
		await expect
			.element(page.getByRole('link', { name: 'Stats for Tennis' }))
			.toHaveAttribute('href', '/stats/7');
		expect(document.title).toBe('Play Tennis · OpenLadder');
	});

	it('offers each queue from the queue store', async () => {
		const doubles = aQueueRef({ id: 2, name: 'Doubles', game: { id: 7, name: 'Tennis' } });
		queue.status = aStatus('searching', { ticket: aTicket({ queue: doubles }) });
		await show(tennis);
		await expect
			.element(page.getByRole('button', { name: 'Switch to this queue' }))
			.toBeVisible();
		await expect.element(page.getByRole('button', { name: 'Stop searching' })).toBeVisible();
	});

	it('forgets a failure when it shows another game', async () => {
		queue.status = aStatus('not_searching');
		const server = mockApi();
		server.on('put', '/api/v1/matchmaking/ticket', () => networkError());
		server.on('get', '/api/v1/matchmaking/status', () => ok(aStatus('not_searching')));
		const screen = await show(tennis);

		await page.getByRole('button', { name: 'Find match' }).first().click();
		await expect.element(page.getByRole('alert')).toBeVisible();

		await screen.rerender({ data: { user: alice, game: { ...tennis, id: 8, name: 'Darts' } } });
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Choose a queue for Darts');
		await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		queue.status = aStatus('paused', {
			ticket: aTicket({ is_active: false }),
			current_match_id: 4
		});
		await show({
			...tennis,
			name: 'Extraordinarily',
			my_rating: 1500,
			my_rating_provisional: true,
			queues: [aQueue({ id: 1, name: 'A queue with a very long name' }), aQueue({ id: 2 })]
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
