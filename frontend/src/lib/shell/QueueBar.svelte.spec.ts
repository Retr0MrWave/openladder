import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../../routes/layout.css';
import type { MatchmakingStatusOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { deferred, mockApi, networkError, ok } from '#lib/testing/api.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import { fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { announcements } from '#lib/ui/announce.svelte.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import QueueBar from './QueueBar.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';

const doubles = aQueueRef({ id: 2, name: 'Doubles' });
const bar = () => page.getByRole('region', { name: 'Matchmaking' });
const cancel = () => page.getByRole('button', { name: 'Cancel search' });

const stores: QueueStore[] = [];

/** A started store whose server answers `status`, rendered in the bar. */
async function mount(status: MatchmakingStatusOut) {
	const server = mockApi();
	const answer = (next: MatchmakingStatusOut) => {
		server.on('get', STATUS, () => ok(next));
		server.on('post', HEARTBEAT, () => ok(next));
	};
	answer(status);
	/** Stopping the search answers `next`, and so does every poll after it. */
	const leavesTo = (next: MatchmakingStatusOut) =>
		server.on('delete', TICKET, () => {
			answer(next);
			return ok(next);
		});
	const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
	stores.push(store);
	store.start();
	await flush();
	await render(QueueBar, { store });
	return { server, store, answer, leavesTo };
}

/** The page's heading, where focus goes when the bar disappears. */
function addHeading() {
	const heading = document.createElement('h1');
	heading.tabIndex = -1;
	heading.textContent = 'Home';
	document.body.prepend(heading);
	return heading;
}

afterEach(() => {
	for (const store of stores.splice(0)) store.reset();
	document.querySelectorAll('body > h1').forEach((heading) => heading.remove());
	toasts.clear();
	announcements.clear();
	resetAppState();
});

describe('QueueBar', () => {
	it('shows nothing before the first answer', async () => {
		mockApi().on('get', STATUS, deferred<MatchmakingStatusOut>().handler);
		const store = new QueueStore({ env: fakeEnv(), live: fakeSource() });
		stores.push(store);
		store.start();
		await render(QueueBar, { store });
		await expect.element(bar()).not.toBeInTheDocument();
	});

	it('shows nothing without a search or a match', async () => {
		await mount(aStatus('not_searching'));
		await expect.element(bar()).not.toBeInTheDocument();
	});

	it('shows a search with its queue and a timer that is never read out by itself', async () => {
		await mount(
			aStatus('searching', { ticket: aTicket({ queue: doubles, waited_seconds: 83 }) })
		);

		await expect.element(bar()).toHaveTextContent('Searching · Tennis · Doubles');
		const timer = page.getByRole('timer');
		await expect.element(timer).toHaveTextContent('1:23');
		await expect.element(timer).toHaveAccessibleName('Waiting time 1 minute 23 seconds');
		expect(timer.element().closest('[aria-live], [role="status"], [role="alert"]')).toBeNull();
		await expect.element(cancel()).toBeVisible();
	});

	it('stops the search on Cancel, then says so and moves focus to the heading', async () => {
		const { server, leavesTo } = await mount(aStatus('searching'));
		leavesTo(aStatus('not_searching'));
		const heading = addHeading();

		await cancel().click();

		await expect.element(bar()).not.toBeInTheDocument();
		expect(server.calls('delete', TICKET)).toHaveLength(1);
		expect(toasts.items.map((item) => item.message)).toEqual(['Search stopped']);
		expect(document.activeElement).toBe(heading);
	});

	it('moves focus to the unfinished match after Cancel, when it keeps the bar open', async () => {
		const { leavesTo } = await mount(aStatus('searching', { current_match_id: 7 }));
		leavesTo(aStatus('match_found', { current_match_id: 7 }));

		await cancel().click();

		const open = page.getByRole('link', { name: 'Open your unfinished match' });
		await expect.element(open).toHaveFocus();
		await expect.element(cancel()).not.toBeInTheDocument();
	});

	it('turns into "Match found" when Cancel reveals a new match, without "Search stopped"', async () => {
		const { leavesTo } = await mount(aStatus('searching'));
		leavesTo(aStatus('match_found', { current_match_id: 12 }));

		await cancel().click();

		const open = page.getByRole('link', { name: 'Open match' });
		await expect.element(open).toHaveFocus();
		await expect.element(bar()).toHaveTextContent('Match found! · Tennis · Singles');
		expect(toasts.items).toEqual([]);
	});

	it('keeps the search when Cancel fails, and says so', async () => {
		const { server } = await mount(aStatus('searching'));
		server.on('delete', TICKET, () => networkError());

		await cancel().click();

		await vi.waitFor(() =>
			expect(toasts.items.map((item) => item.message)).toEqual([
				"Couldn't stop searching. Try again."
			])
		);
		await expect.element(bar()).toHaveTextContent('Searching');
	});

	it('shows a paused search, and resumes it in the same queue', async () => {
		const paused = aStatus('paused', { ticket: aTicket({ queue: doubles, is_active: false }) });
		const { server, answer } = await mount(paused);
		const searching = aStatus('searching', { ticket: aTicket({ queue: doubles }) });
		server.on('put', TICKET, () => ok(searching));

		await expect.element(bar()).toHaveTextContent('Search paused · Tennis · Doubles');
		await expect.element(bar()).toHaveTextContent('Resuming restarts your wait.');
		answer(searching);
		await page.getByRole('button', { name: 'Resume' }).click();

		await expect.element(cancel()).toHaveFocus();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
		await expect.element(bar()).toHaveTextContent('Searching · Tennis · Doubles');
	});

	it('cancels a paused search too', async () => {
		const { leavesTo } = await mount(aStatus('paused'));
		leavesTo(aStatus('not_searching'));
		await cancel().click();
		await expect.element(bar()).not.toBeInTheDocument();
	});

	it('shows an unfinished match quietly, with a link to its room', async () => {
		await mount(aStatus('match_found', { current_match_id: 7 }));

		await expect.element(bar()).toHaveTextContent('Unfinished match');
		await expect
			.element(page.getByRole('link', { name: 'Open your unfinished match' }))
			.toHaveAttribute('href', '/matches/7');
		expect(announcements.assertive).toEqual([]);
		expect(announcements.polite).toEqual([]);
	});

	it('shows a new match loudly', async () => {
		const { store, answer } = await mount(aStatus('searching'));
		answer(aStatus('match_found', { current_match_id: 12 }));
		store.refresh();
		await flush();

		await expect.element(bar()).toHaveTextContent('Match found! · Tennis · Singles');
		await expect
			.element(page.getByRole('link', { name: 'Open match' }))
			.toHaveAttribute('href', '/matches/12');
	});

	it("shows a new match without names when the search wasn't this tab's", async () => {
		const { store, answer } = await mount(aStatus('not_searching'));
		answer(aStatus('match_found', { current_match_id: 12 }));
		store.refresh();
		await flush();
		await expect.element(bar()).toHaveTextContent(/^Match found!\s*Open match$/);
	});

	it("hides the match on the match's own room, but not the search", async () => {
		setPage({ url: new URL('http://localhost/matches/7') });
		await mount(aStatus('searching', { current_match_id: 7 }));

		await expect.element(page.getByRole('link', { name: /Open/ })).not.toBeInTheDocument();
		await expect.element(bar()).toHaveTextContent('Searching');
	});

	it('hides itself entirely on the room when there is no search', async () => {
		setPage({ url: new URL('http://localhost/matches/7') });
		await mount(aStatus('match_found', { current_match_id: 7 }));
		await expect.element(bar()).not.toBeInTheDocument();
	});

	it('says when it is reconnecting', async () => {
		const { store } = await mount(aStatus('searching'));
		store.connection = 'retrying';
		await expect.element(bar()).toHaveTextContent('Reconnecting…');
	});

	it('keeps its buttons big enough to tap', async () => {
		await mount(aStatus('paused', { current_match_id: 7 }));
		for (const name of ['Resume', 'Cancel search']) {
			const box = page.getByRole('button', { name }).element().getBoundingClientRect();
			expect(box.height).toBeGreaterThanOrEqual(44);
		}
	});
});
