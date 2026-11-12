import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import { invalidate } from '$app/navigation';
import type { GameOut, MatchmakingStatusOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { deferred, mockApi, ok, problem } from '#lib/testing/api.ts';
import { aGame, aQueue, aStatus } from '#lib/testing/fixtures.ts';
import { fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import QueuePicker from './QueuePicker.svelte';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';

const singles = aQueue({ id: 1, name: 'Singles', team_sizes: [1, 1] });
const doubles = aQueue({ id: 2, name: 'Doubles', team_sizes: [2, 2] });
const tennis = aGame({ id: 1, name: 'Tennis', queues: [singles, doubles] });

const card = (name: string) => page.getByRole('listitem').filter({ hasText: name });
const notice = () => page.getByText('You have an unfinished match.', { exact: false });

const stores: QueueStore[] = [];

/** A started store whose server answers `status`, in a picker for `game`. */
async function mount(status: MatchmakingStatusOut, game: GameOut = tennis) {
	const server = mockApi();
	const answer = (next: MatchmakingStatusOut) => {
		server.on('get', STATUS, () => ok(next));
		server.on('post', HEARTBEAT, () => ok(next));
	};
	answer(status);
	const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
	stores.push(store);
	store.start();
	await flush();
	const screen = await render(QueuePicker, { game, store });
	return { server, store, screen, answer };
}

afterEach(() => {
	for (const store of stores.splice(0)) store.reset();
	vi.clearAllMocks();
});

describe('the header', () => {
	it('names the game, with my rating and a link to its stats', async () => {
		await mount(
			aStatus('not_searching'),
			aGame({ id: 4, name: 'Darts', my_rating: 1532, my_rating_provisional: true })
		);
		await expect
			.element(page.getByRole('heading', { level: 1 }))
			.toHaveTextContent('Choose a queue for Darts');
		await expect.element(page.getByText('Your rating')).toBeVisible();
		await expect.element(page.getByText('1532')).toBeVisible();
		await expect.element(page.getByText('Provisional', { exact: false })).toBeVisible();
		await expect
			.element(page.getByRole('link', { name: 'Stats for Darts' }))
			.toHaveAttribute('href', '/stats/4');
	});

	it("says when I haven't got a rating yet", async () => {
		await mount(aStatus('not_searching'));
		await expect.element(page.getByText('No rating yet')).toBeVisible();
		await expect.element(page.getByText('Your rating')).not.toBeInTheDocument();
	});
});

describe('the queues', () => {
	it('shows a card for each queue, in order', async () => {
		await mount(aStatus('not_searching'));
		const headings = page.getByRole('heading', { level: 2 });
		await expect.element(headings.first()).toHaveTextContent('Singles');
		await expect.element(headings.nth(1)).toHaveTextContent('Doubles');
		await expect.element(card('Doubles')).toHaveTextContent('2 v 2 · 4 players');
		expect(page.getByRole('button', { name: 'Find match' }).elements()).toHaveLength(2);
	});

	it('says when the game has no queues', async () => {
		await mount(aStatus('not_searching'), aGame({ queues: [] }));
		await expect.element(page.getByText('This game has no queues yet.')).toBeVisible();
		await expect.element(page.getByRole('button')).not.toBeInTheDocument();
	});

	it('spins only the clicked button, and makes the others wait', async () => {
		const { server, answer } = await mount(aStatus('not_searching'));
		const joining = deferred<MatchmakingStatusOut>();
		server.on('put', TICKET, joining.handler);

		await card('Singles').getByRole('button', { name: 'Find match' }).click();

		await expect
			.element(card('Singles').getByRole('button', { name: 'Joining…' }))
			.toHaveAttribute('aria-busy', 'true');
		const other = card('Doubles').getByRole('button', { name: 'Find match' });
		await expect.element(other).toHaveAttribute('aria-disabled', 'true');
		await expect.element(other).not.toHaveAttribute('aria-busy');
		(other.element() as HTMLElement).click(); // a real tap: a locator click would wait for it
		answer(aStatus('searching'));
		joining.resolve(ok(aStatus('searching')));

		await expect
			.element(card('Singles').getByRole('button', { name: 'Stop searching' }))
			.toBeVisible();
		await expect
			.element(card('Doubles').getByRole('button', { name: 'Switch to this queue' }))
			.toBeVisible();
		expect(server.calls('put', TICKET)).toHaveLength(1);
	});
});

describe('an unfinished match', () => {
	it('is pointed out, without stopping a search', async () => {
		await mount(aStatus('match_found', { current_match_id: 7 }));
		await expect.element(notice()).toHaveTextContent('Report it so your rating updates.');
		await expect
			.element(page.getByRole('link', { name: 'Open match' }))
			.toHaveAttribute('href', '/matches/7');
		await expect
			.element(card('Singles').getByRole('button', { name: 'Find match' }))
			.toBeVisible();
	});

	it('is not mentioned without one', async () => {
		await mount(aStatus('not_searching'));
		await expect.element(page.getByRole('heading', { level: 1 })).toBeVisible();
		await expect.element(notice()).not.toBeInTheDocument();
	});
});

describe('a queue deleted after the page loaded', () => {
	const gone = () =>
		problem(422, 'validation_error', {
			errors: [
				{
					loc: ['body', 'payload', 'queue_id'],
					msg: 'Queue not found',
					type: 'does_not_exist'
				}
			]
		});

	it('is explained, and the page reloads', async () => {
		const { server } = await mount(aStatus('not_searching'));
		server.on('put', TICKET, gone);

		await card('Doubles').getByRole('button', { name: 'Find match' }).click();

		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent('That queue no longer exists.');
		expect(invalidate).toHaveBeenCalledExactlyOnceWith('app:data');
	});

	it('takes focus to the heading when the reload removes its card', async () => {
		const { server, screen } = await mount(aStatus('not_searching'));
		server.on('put', TICKET, gone);
		vi.mocked(invalidate).mockImplementationOnce(async () => {
			await screen.rerender({ game: { ...tennis, queues: [singles] } });
		});

		await card('Doubles').getByRole('button', { name: 'Find match' }).click();

		await expect.element(page.getByRole('heading', { level: 1 })).toHaveFocus();
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent('That queue no longer exists.');
		await expect.element(card('Doubles')).not.toBeInTheDocument();
	});
});
