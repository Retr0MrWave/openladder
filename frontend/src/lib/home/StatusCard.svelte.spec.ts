import { afterEach, describe, expect, it, onTestFinished, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { MatchmakingStatusOut, MatchSummaryOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { deferred, mockApi, networkError, ok } from '#lib/testing/api.ts';
import { aMatchSummary, aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import { advance, fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import StatusCard from './StatusCard.svelte';

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';

const doubles = aQueueRef({ id: 2, name: 'Doubles' });
const card = () => page.getByRole('region', { name: 'Your status' });
const button = (name: string) => page.getByRole('button', { name, exact: true });
const link = (name: string) => page.getByRole('link', { name, exact: true });

const stores: QueueStore[] = [];

type Options = { recent?: MatchSummaryOut[]; canKeepScreenOn?: boolean };

/** A started store whose server answers `status`, in the card. */
async function mount(status: MatchmakingStatusOut, { recent = [], canKeepScreenOn }: Options = {}) {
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
	await render(StatusCard, { recent, store, canKeepScreenOn });
	return { server, store, answer, changesTo };
}

afterEach(() => {
	for (const store of stores.splice(0)) store.reset();
	toasts.clear();
});

describe('the match part', () => {
	it('shouts about a new match', async () => {
		const { store, answer } = await mount(aStatus('searching'));
		answer(aStatus('match_found', { current_match_id: 12 }));
		store.refresh();
		await flush();

		await expect.element(page.getByRole('heading', { name: 'Match found!' })).toBeVisible();
		await expect.element(card()).toHaveTextContent('Tennis · Singles');
		await expect.element(link('Open match')).toHaveAttribute('href', '/matches/12');
		await expect.element(button('Cancel search')).not.toBeInTheDocument();
	});

	it.each([
		['awaiting_scores', false, 'Report score', 'Report score'],
		['awaiting_confirmation', true, 'Confirm result', 'Confirm result'],
		['awaiting_confirmation', false, 'Open match', 'Waiting for others']
	] as const)(
		'names an unfinished %s match by what it needs (mine to confirm: %s)',
		async (status, needs, action, badge) => {
			const current = aMatchSummary({
				id: 7,
				queue: doubles,
				status,
				needs_my_confirmation: needs,
				rating_after: null,
				rating_delta: null,
				concluded_at: null
			});
			await mount(aStatus('match_found', { current_match_id: 7 }), {
				recent: [current, aMatchSummary({ id: 3 })]
			});

			await expect
				.element(page.getByRole('heading', { level: 2 }).first())
				.toHaveTextContent('Your match · Tennis · Doubles');
			await expect.element(card()).toHaveTextContent(badge);
			await expect.element(link(action)).toHaveAttribute('href', '/matches/7');
		}
	);

	it('says only "Unfinished match" when the match isn\'t among the recent ones', async () => {
		await mount(aStatus('match_found', { current_match_id: 7 }), {
			recent: [aMatchSummary({ id: 3 })]
		});
		await expect.element(page.getByRole('heading', { name: 'Unfinished match' })).toBeVisible();
		await expect.element(link('Open match')).toHaveAttribute('href', '/matches/7');
	});
});

describe('the search part', () => {
	it('shows a placeholder until the status is known', async () => {
		mockApi().on('get', STATUS, deferred<MatchmakingStatusOut>().handler);
		const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		stores.push(store);
		store.start();
		await render(StatusCard, { recent: [], store });

		await expect.element(card()).toBeInTheDocument();
		await expect.element(page.getByRole('button')).not.toBeInTheDocument();
		await expect.element(page.getByRole('link')).not.toBeInTheDocument();
		await expect.element(page.getByText('Reconnecting…')).not.toBeInTheDocument();
	});

	it("says it is reconnecting when the status can't be fetched", async () => {
		vi.useFakeTimers();
		onTestFinished(() => void vi.useRealTimers());
		mockApi().on('get', STATUS, () => networkError());
		const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		stores.push(store);
		store.start();
		await render(StatusCard, { recent: [], store });

		await advance(4000);
		expect(card().element().textContent).not.toContain('Reconnecting…');
		await advance(1000); // the second failure in a row
		expect(card().element().textContent).toContain('Reconnecting…');
	});

	it('offers a match, and the last queue again', async () => {
		await mount(aStatus('not_searching'), { recent: [aMatchSummary({ queue: doubles })] });

		await expect.element(page.getByRole('heading', { name: 'Ready to play?' })).toBeVisible();
		await expect.element(link('Find a match')).toHaveAttribute('href', '/play');
		await expect.element(button('Play again: Tennis · Doubles')).toBeVisible();
	});

	it('only offers to find a match without a recent one', async () => {
		await mount(aStatus('not_searching'));
		await expect.element(link('Find a match')).toBeVisible();
		await expect.element(page.getByRole('button')).not.toBeInTheDocument();
	});

	it('plays again in the same queue, in place, and moves focus to Cancel search', async () => {
		const { server, changesTo } = await mount(aStatus('not_searching'), {
			recent: [aMatchSummary({ queue: doubles })]
		});
		changesTo('put', aStatus('searching', { ticket: aTicket({ queue: doubles }) }));

		await button('Play again: Tennis · Doubles').click();

		await expect.element(button('Cancel search')).toHaveFocus();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
		await expect.element(card()).toHaveTextContent('Searching for Tennis · Doubles');
	});

	it('sends one request for a double tap on Play again', async () => {
		const { server, answer } = await mount(aStatus('not_searching'), {
			recent: [aMatchSummary()]
		});
		const joining = deferred<MatchmakingStatusOut>();
		server.on('put', TICKET, joining.handler);

		const again = button('Play again: Tennis · Singles').element() as HTMLElement;
		again.click();
		await expect.element(button('Joining…')).toHaveAttribute('aria-busy', 'true');
		again.click();
		answer(aStatus('searching'));
		joining.resolve(ok(aStatus('searching')));

		await expect.element(button('Cancel search')).toBeVisible();
		expect(server.calls('put', TICKET)).toHaveLength(1);
	});

	it('says when Play again fails, next to it', async () => {
		const { server } = await mount(aStatus('not_searching'), { recent: [aMatchSummary()] });
		server.on('put', TICKET, () => networkError());

		await button('Play again: Tennis · Singles').click();

		await expect
			.element(page.getByRole('alert'))
			.toHaveTextContent("Couldn't start searching. Try again.");
		await expect.element(link('Find a match')).toBeVisible();
	});

	it('shows a search with a big timer, and cancels it', async () => {
		const { server, changesTo } = await mount(
			aStatus('searching', { ticket: aTicket({ waited_seconds: 65 }) })
		);
		changesTo('delete', aStatus('not_searching'));

		await expect.element(page.getByRole('timer')).toHaveTextContent('1:05');
		await expect.element(card()).toHaveTextContent('Searching for Tennis · Singles');
		await button('Cancel search').click();

		await expect.element(link('Find a match')).toHaveFocus();
		expect(server.calls('delete', TICKET)).toHaveLength(1);
		expect(toasts.items.map((item) => item.message)).toEqual(['Search stopped']);
	});

	it.each([
		[true, 'Keep this screen open. Your match shows up here.'],
		[false, 'Keep the app open. Searches pause if your phone locks for 30 seconds.']
	])('explains how to keep searching (screen can stay on: %s)', async (canKeepScreenOn, hint) => {
		await mount(aStatus('searching'), { canKeepScreenOn });
		await expect.element(card()).toHaveTextContent(hint);
	});

	it('says why a search paused, and resumes it', async () => {
		const paused = aStatus('paused', { ticket: aTicket({ queue: doubles, is_active: false }) });
		const { server, changesTo } = await mount(paused);
		changesTo('put', aStatus('searching', { ticket: aTicket({ queue: doubles }) }));

		await expect.element(page.getByRole('heading', { name: 'Search paused' })).toBeVisible();
		await expect
			.element(card())
			.toHaveTextContent(
				'Your search for Tennis · Doubles paused because this page stopped checking in.'
			);
		await button('Resume').click();

		await expect.element(button('Cancel search')).toHaveFocus();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
	});

	it('cancels a paused search, and moves focus to Find a match', async () => {
		const { changesTo } = await mount(aStatus('paused'));
		changesTo('delete', aStatus('not_searching'));
		await button('Cancel').click();
		await expect.element(link('Find a match')).toHaveFocus();
	});

	it('still offers a search, more quietly, during an unfinished match', async () => {
		await mount(aStatus('match_found', { current_match_id: 7 }), { recent: [aMatchSummary()] });
		await expect.element(link('Find a match')).toBeVisible();
		await expect
			.element(page.getByRole('heading', { name: 'Ready to play?' }))
			.not.toBeInTheDocument();
		await expect.element(button('Play again: Tennis · Singles')).not.toBeInTheDocument();
	});

	it('shows a search and an unfinished match together', async () => {
		await mount(aStatus('searching', { current_match_id: 7 }));
		await expect.element(page.getByRole('heading', { name: 'Unfinished match' })).toBeVisible();
		await expect.element(button('Cancel search')).toBeVisible();
	});
});
