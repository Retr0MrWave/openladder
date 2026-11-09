import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { MatchmakingStatusOut, QueueOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { deferred, mockApi, networkError, ok, problem, serverError } from '#lib/testing/api.ts';
import { aQueue, aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import { fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { announcements } from '#lib/ui/announce.svelte.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import QueueCard from './QueueCard.svelte';

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';

const singles = aQueue({ id: 1, name: 'Singles', team_sizes: [1, 1] });
const doubles = aQueueRef({ id: 2, name: 'Doubles' });
const chess = aQueueRef({ id: 9, name: 'Blitz', game: { id: 3, name: 'Chess' } });

const button = (name: string) => page.getByRole('button', { name, exact: true });

const stores: QueueStore[] = [];

type Options = { queue?: QueueOut; offline?: boolean; ongone?: () => void };

/** A started store whose server answers `status`, with one card for `queue`. */
async function mount(status: MatchmakingStatusOut, { queue = singles, ...props }: Options = {}) {
	const server = mockApi();
	const answer = (next: MatchmakingStatusOut) => {
		server.on('get', STATUS, () => ok(next));
		server.on('post', HEARTBEAT, () => ok(next));
	};
	answer(status);
	/** The PUT or DELETE answers `next`, and so does every poll after it. */
	const changesTo = (method: 'put' | 'delete', next: MatchmakingStatusOut) =>
		server.on(method, TICKET, () => {
			answer(next);
			return ok(next);
		});
	const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
	stores.push(store);
	store.start();
	await flush();
	await render(QueueCard, { queue, store, ...props });
	return { server, store, answer, changesTo };
}

afterEach(() => {
	for (const store of stores.splice(0)) store.reset();
	toasts.clear();
	announcements.clear();
});

describe('a queue card', () => {
	it.each([
		[[1, 1], '1 v 1 · 2 players'],
		[[2, 2], '2 v 2 · 4 players'],
		[[1, 1, 1], '1 v 1 v 1 · 3 players'],
		[[1, 2], '1 v 2 · 3 players']
	])('names the queue and its format %j', async (team_sizes, format) => {
		await mount(aStatus('not_searching'), { queue: aQueue({ name: 'Singles', team_sizes }) });
		await expect.element(page.getByRole('heading', { name: 'Singles' })).toBeVisible();
		await expect.element(page.getByText(format)).toBeVisible();
	});
});

describe('the action, by the queue store', () => {
	it('is a placeholder until the status is known', async () => {
		mockApi().on('get', STATUS, deferred<MatchmakingStatusOut>().handler);
		const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		stores.push(store);
		store.start();
		await render(QueueCard, { queue: singles, store });

		await expect.element(page.getByRole('heading', { name: 'Singles' })).toBeVisible();
		await expect.element(page.getByRole('button')).not.toBeInTheDocument();
	});

	it('is Find match when not searching', async () => {
		await mount(aStatus('not_searching'));
		await expect.element(button('Find match')).toBeVisible();
		await expect.element(button('Find match')).not.toHaveAttribute('aria-disabled');
	});

	it('is still Find match during an unfinished match', async () => {
		await mount(aStatus('match_found', { current_match_id: 7 }));
		await expect.element(button('Find match')).toBeVisible();
	});

	it('shows a search in this queue with its timer, and Stop searching', async () => {
		await mount(aStatus('searching', { ticket: aTicket({ waited_seconds: 83 }) }));
		await expect.element(page.getByText('Searching', { exact: true })).toBeVisible();
		await expect.element(page.getByRole('timer')).toHaveTextContent('1:23');
		await expect.element(button('Stop searching')).toBeVisible();
		await expect.element(button('Find match')).not.toBeInTheDocument();
	});

	it('offers Resume and Cancel for a paused search in this queue', async () => {
		await mount(aStatus('paused'));
		await expect.element(button('Resume')).toBeVisible();
		await expect.element(button('Resume')).toHaveAccessibleDescription('Your wait restarts.');
		await expect.element(button('Cancel')).toBeVisible();
		await expect.element(page.getByRole('timer')).not.toBeInTheDocument();
	});

	it.each([
		['searching', 'another queue of the game', doubles],
		['paused', 'another game', chess]
	] as const)('offers to switch from a %s ticket in %s', async (kind, _where, queue) => {
		const ticket = aTicket({ queue, is_active: kind === 'searching' });
		await mount(aStatus(kind, { ticket }));

		const label = `${queue.game.name} · ${queue.name}`;
		await expect
			.element(button('Switch to this queue'))
			.toHaveAccessibleDescription(`You'll leave ${label} and your wait restarts.`);
		await expect.element(button('Find match')).not.toBeInTheDocument();
	});

	it('waits while another action runs elsewhere', async () => {
		const { server, store, answer } = await mount(aStatus('searching'));
		const leaving = deferred<MatchmakingStatusOut>();
		server.on('delete', TICKET, leaving.handler);
		void store.leave(); // the queue bar's Cancel

		await expect.element(button('Stop searching')).toHaveAttribute('aria-disabled', 'true');
		await expect.element(button('Stop searching')).not.toHaveAttribute('aria-busy');
		answer(aStatus('not_searching'));
		leaving.resolve(ok(aStatus('not_searching')));
		await expect.element(button('Find match')).not.toHaveAttribute('aria-disabled');
	});

	it("can't be used offline, and says why", async () => {
		await mount(aStatus('not_searching'), { offline: true });
		await expect.element(button('Find match')).toHaveAttribute('aria-disabled', 'true');
		await expect.element(button('Find match')).toHaveAccessibleDescription("You're offline");
	});
});

describe('searching', () => {
	it('starts in place with one request for a double tap, and moves focus to Stop searching', async () => {
		const { server, answer } = await mount(aStatus('not_searching'));
		const joining = deferred<MatchmakingStatusOut>();
		server.on('put', TICKET, joining.handler);

		const find = button('Find match').element() as HTMLElement;
		find.click();
		await expect.element(button('Joining…')).toHaveAttribute('aria-busy', 'true');
		find.click();
		answer(aStatus('searching'));
		joining.resolve(ok(aStatus('searching')));

		await expect.element(button('Stop searching')).toHaveFocus();
		await expect.element(page.getByText('Searching', { exact: true })).toBeVisible();
		expect(server.calls('put', TICKET)).toHaveLength(1);
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 1 });
		expect(announcements.polite.map((item) => item.text)).toEqual([
			'Searching for Tennis · Singles'
		]);
	});

	it('switches to this queue', async () => {
		const { server, changesTo } = await mount(
			aStatus('searching', { ticket: aTicket({ queue: doubles }) })
		);
		changesTo('put', aStatus('searching'));

		await button('Switch to this queue').click();

		await expect.element(button('Stop searching')).toHaveFocus();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 1 });
	});

	it("resumes a paused search in the ticket's queue", async () => {
		const queue = aQueue({ id: 2, name: 'Doubles', team_sizes: [2, 2] });
		const ticket = aTicket({ queue: doubles, is_active: false });
		const { server, changesTo } = await mount(aStatus('paused', { ticket }), { queue });
		changesTo('put', aStatus('searching', { ticket: aTicket({ queue: doubles }) }));

		await button('Resume').click();

		await expect.element(button('Stop searching')).toHaveFocus();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
		expect(announcements.polite.map((item) => item.text)).toEqual([
			'Searching for Tennis · Doubles'
		]);
	});

	it('stops, and moves focus back to Find match', async () => {
		const { server, changesTo } = await mount(aStatus('searching'));
		changesTo('delete', aStatus('not_searching'));

		await button('Stop searching').click();

		await expect.element(button('Find match')).toHaveFocus();
		expect(server.calls('delete', TICKET)).toHaveLength(1);
		expect(toasts.items.map((item) => item.message)).toEqual(['Search stopped']);
	});

	it('cancels a paused search', async () => {
		const { changesTo } = await mount(aStatus('paused'));
		changesTo('delete', aStatus('not_searching'));
		await button('Cancel').click();
		await expect.element(button('Find match')).toHaveFocus();
	});

	it('leaves the news to the shell when stopping reveals a match', async () => {
		const { changesTo } = await mount(aStatus('searching'));
		changesTo('delete', aStatus('match_found', { current_match_id: 12 }));
		await button('Stop searching').click();
		await expect.element(button('Find match')).toHaveFocus();
		expect(toasts.items).toEqual([]);
	});
});

describe('failures', () => {
	it.each([
		['network', networkError],
		['server', serverError]
	])(
		'says a %s failure under the card, and asks the server where things stand',
		async (_kind, failure) => {
			const { server } = await mount(aStatus('not_searching'));
			server.on('put', TICKET, () => failure());
			const polls = server.calls('get', STATUS).length;

			await button('Find match').click();

			await expect
				.element(page.getByRole('alert'))
				.toHaveTextContent("Couldn't start searching. Try again.");
			await expect.element(button('Find match')).not.toHaveAttribute('aria-disabled');
			await flush();
			expect(server.calls('get', STATUS).length).toBeGreaterThan(polls);
		}
	);

	it('says when stopping fails', async () => {
		const { server } = await mount(aStatus('searching'));
		server.on('delete', TICKET, () => networkError());
		await button('Stop searching').click();
		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't stop searching. Try again.");
	});

	it('hands a deleted queue to the picker, without an alert of its own', async () => {
		const ongone = vi.fn();
		const { server } = await mount(aStatus('not_searching'), { ongone });
		server.on('put', TICKET, () =>
			problem(422, 'validation_error', {
				errors: [
					{
						loc: ['body', 'payload', 'queue_id'],
						msg: 'Queue not found',
						type: 'does_not_exist'
					}
				]
			})
		);

		await button('Find match').click();

		await expect.poll(() => ongone).toHaveBeenCalledOnce();
		await expect.element(page.getByRole('alert')).not.toBeInTheDocument();
	});
});
