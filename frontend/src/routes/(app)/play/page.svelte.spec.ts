import { isHttpError, isRedirect } from '@sveltejs/kit';
import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../layout.css';
import type { GameOut } from '#lib/api/client.ts';
import { queue } from '#lib/stores/queue.svelte.ts';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { aGame, alice, aQueue, aStatus } from '#lib/testing/fixtures.ts';
import Page from './+page.svelte';
import { load } from './+page.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

type LoadEvent = Parameters<typeof load>[0];

const loadPlay = () => {
	const depends = vi.fn();
	const outcome = Promise.resolve()
		.then(() =>
			load({ url: new URL('http://localhost/play'), depends } as unknown as LoadEvent)
		)
		.catch((thrown: unknown) => thrown);
	return { outcome, depends };
};

const show = (games: GameOut[]) => render(Page, { data: { user: alice, games }, params: {} });

const tennis = aGame({
	id: 1,
	name: 'Tennis',
	my_rating: 1532,
	my_rating_provisional: false,
	queues: [aQueue({ id: 1, name: 'Singles' }), aQueue({ id: 2, name: 'Doubles' })]
});
const darts = aGame({
	id: 2,
	name: 'Darts',
	my_rating: 1488,
	my_rating_provisional: true,
	queues: [aQueue({ id: 3, name: 'Cricket' })]
});
const chess = aGame({ id: 3, name: 'Chess', queues: [] });

afterEach(() => queue.reset());

describe('loading the games', () => {
	it('asks for every game in one request, and refreshes with the app', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/games', () => ok([tennis, darts]));

		const { outcome, depends } = loadPlay();

		expect(await outcome).toEqual({ games: [tennis, darts] });
		expect(server.calls()).toHaveLength(1);
		expect(depends).toHaveBeenCalledWith('app:data');
	});

	it("shows the error page when the server can't be reached", async () => {
		mockApi().on('get', '/api/v1/games', () => networkError());
		expect(isHttpError(await loadPlay().outcome, 503)).toBe(true);
	});

	it('goes to the login page when the session has ended', async () => {
		mockApi().on('get', '/api/v1/games', () => problem(401, 'unauthorized'));
		expect(isRedirect(await loadPlay().outcome)).toBe(true);
	});
});

describe('Play', () => {
	it('asks to choose a game, and names the page', async () => {
		await show([tennis, darts]);
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Choose a game');
		expect(document.title).toBe('Play · OpenLadder');
	});

	it('lists the games, linking to their queues', async () => {
		await show([tennis, darts, chess]);

		const items = page.getByRole('listitem');
		await expect.element(items.first()).toHaveTextContent('1532');
		await expect.element(items.first()).toHaveTextContent('Singles · Doubles');
		await expect.element(items.nth(1)).toHaveTextContent('Provisional');
		await expect.element(items.nth(2)).toHaveTextContent('No rating yet');
		await expect.element(items.nth(2)).toHaveTextContent('No queues yet');
		await expect
			.element(page.getByRole('link', { name: /Tennis/ }))
			.toHaveAttribute('href', '/play/1');
		await expect
			.element(page.getByRole('link', { name: /Darts/ }))
			.toHaveAttribute('href', '/play/2');
		// A game without queues has nothing to choose
		await expect.element(page.getByRole('link', { name: /Chess/ })).not.toBeInTheDocument();
	});

	it('marks the game I am searching in', async () => {
		queue.status = aStatus('searching'); // in Tennis · Singles
		await show([tennis, darts]);
		await expect
			.element(page.getByRole('link', { name: /Tennis/ }))
			.toHaveTextContent('Searching');
		await expect
			.element(page.getByRole('link', { name: /Darts/ }))
			.not.toHaveTextContent('Searching');
	});

	it('shows the queues straight away when there is only one game', async () => {
		queue.status = aStatus('not_searching');
		await show([tennis]);

		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Choose a queue for Tennis');
		await expect.element(page.getByRole('heading', { name: 'Singles' })).toBeVisible();
		expect(page.getByRole('button', { name: 'Find match' }).elements()).toHaveLength(2);
		expect(document.title).toBe('Play · OpenLadder');
	});

	it('says when there are no games yet', async () => {
		await show([]);
		await expect.element(page.getByText('No games yet.')).toBeVisible();
		await expect.element(page.getByText('An admin can add games in the admin.')).toBeVisible();
		await expect.element(page.getByRole('link')).not.toBeInTheDocument();
	});

	it('reflows on a narrow phone with large text', async () => {
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		onTestFinished(() => void (document.documentElement.style.fontSize = ''));
		await show([
			aGame({ ...darts, name: 'Extraordinarily long game name' }),
			{ ...tennis, queues: [aQueue({ name: 'A queue with a very long name indeed' })] }
		]);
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
