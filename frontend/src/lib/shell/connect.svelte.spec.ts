import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MatchmakingStatusOut } from '#lib/api/client.ts';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { Session } from '#lib/stores/session.svelte.ts';
import { mockApi, ok, type MockResponse } from '#lib/testing/api.ts';
import { aQueueRef, aStatus, alice } from '#lib/testing/fixtures.ts';
import { advance, fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { announcements } from '#lib/ui/announce.svelte.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import { connectShell, matchedMessage, PAUSE_EXPLAINED, WAKE_REFRESH_MS } from './connect.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';

function setup(first: MatchmakingStatusOut = aStatus('not_searching')) {
	const server = mockApi();
	const answer = (status: MatchmakingStatusOut) => {
		const reply = (): MockResponse<MatchmakingStatusOut> => ok(status);
		server.on('get', STATUS, reply);
		server.on('post', HEARTBEAT, reply);
	};
	answer(first);
	const env = fakeEnv();
	const live = fakeSource();
	const queue = new QueueStore({ env, live });
	const session = new Session();
	session.signedIn(alice);
	const refresh = vi.fn();
	const wakeLock = { request: vi.fn(() => new Promise<never>(() => {})) };
	const disconnect = connectShell({ queue, session, env, live, refresh, wakeLock });
	cleanups.push(() => {
		disconnect();
		queue.reset();
	});
	return { server, env, live, queue, session, refresh, wakeLock, answer, disconnect };
}

const cleanups: (() => void)[] = [];

beforeEach(() => {
	vi.useFakeTimers();
	announcements.clear();
	toasts.clear();
});
afterEach(() => {
	for (const cleanup of cleanups.splice(0)) cleanup();
	toasts.clear();
	vi.useRealTimers();
});

const said = () => [
	...announcements.polite.map(({ text }) => ['polite', text]),
	...announcements.assertive.map(({ text }) => ['assertive', text])
];

describe('connectShell', () => {
	it('starts the queue store', async () => {
		const { server } = setup();
		await flush();
		expect(server.calls('get', STATUS)).toHaveLength(1);
	});

	it('announces a new match at once, and refreshes the page', async () => {
		const { answer, refresh } = setup(aStatus('searching'));
		await flush();
		answer(aStatus('match_found', { current_match_id: 12 }));
		await advance(2000);

		expect(said()).toEqual([
			['assertive', 'Match found in Tennis · Singles. Open the match room.']
		]);
		expect(refresh).toHaveBeenCalledOnce();
	});

	it('says nothing about a match that already existed', async () => {
		const { refresh } = setup(aStatus('match_found', { current_match_id: 7 }));
		await advance(10_000);
		expect(said()).toEqual([]);
		expect(refresh).not.toHaveBeenCalled();
	});

	it('refreshes the page whenever the current match changes', async () => {
		const { answer, refresh } = setup(aStatus('match_found', { current_match_id: 12 }));
		await flush();
		answer(aStatus('not_searching'));
		await advance(5000);
		expect(refresh).toHaveBeenCalledOnce();
		expect(said()).toEqual([]);
	});

	it('explains the first pause with a toast, and later ones only briefly', async () => {
		const { queue, answer } = setup(aStatus('searching'));
		await flush();
		answer(aStatus('paused'));
		await advance(2000);
		expect(said()).toContainEqual(['polite', 'Your search for Tennis · Singles paused.']);
		expect(toasts.items.map((item) => item.message)).toEqual([PAUSE_EXPLAINED]);

		toasts.clear();
		answer(aStatus('searching'));
		await queue.refresh();
		await flush();
		answer(aStatus('paused'));
		await advance(2000);
		expect(toasts.items).toEqual([]);
	});

	it('says when another tab stopped the search', async () => {
		const { answer } = setup(aStatus('searching'));
		await flush();
		answer(aStatus('not_searching'));
		await advance(2000);
		expect(said()).toEqual([['polite', 'Search stopped.']]);
	});

	it('refreshes on wake, at most every 10 s', async () => {
		const { env, refresh } = setup();
		await flush();
		env.focus();
		expect(refresh).not.toHaveBeenCalled(); // the page has just loaded

		await advance(WAKE_REFRESH_MS);
		env.focus();
		env.show();
		expect(refresh).toHaveBeenCalledOnce();
		await advance(WAKE_REFRESH_MS);
		env.focus();
		expect(refresh).toHaveBeenCalledTimes(2);
	});

	it('refreshes when back online, not on a wake while offline', async () => {
		const { env, refresh } = setup();
		await advance(WAKE_REFRESH_MS);
		env.goOffline();
		env.focus();
		expect(refresh).not.toHaveBeenCalled();

		await advance(500);
		env.goOnline();
		expect(refresh).toHaveBeenCalledOnce();
	});

	it('refreshes when push says the current match changed, and only then', async () => {
		const { live, refresh } = setup(aStatus('match_found', { current_match_id: 12 }));
		await flush();
		live.emit({ type: 'match.changed', match_id: 7 });
		expect(refresh).not.toHaveBeenCalled();
		live.emit({ type: 'match.changed', match_id: 12 });
		expect(refresh).toHaveBeenCalledOnce();
	});

	it('resets the queue store when the session ends', async () => {
		const { queue, session } = setup(aStatus('searching'));
		await flush();
		session.signedOut();
		expect(queue.status).toBeNull();
	});

	it('keeps the screen on while searching', async () => {
		const { wakeLock, answer } = setup();
		await flush();
		expect(wakeLock.request).not.toHaveBeenCalled();
		answer(aStatus('searching'));
		await advance(5000);
		expect(wakeLock.request).toHaveBeenCalledWith('screen');
	});

	it('undoes everything when disconnected', async () => {
		const { env, live, disconnect, server, refresh } = setup();
		await flush();
		disconnect();
		expect(env.listeners).toBe(0);
		expect(live.listeners).toBe(0);
		await advance(30_000);
		expect(server.calls('get', STATUS)).toHaveLength(1);
		live.emit({ type: 'match.changed', match_id: 1 });
		expect(refresh).not.toHaveBeenCalled();
	});
});

describe('matchedMessage', () => {
	it('names the queue when it is known', () => {
		expect(matchedMessage({ matchId: 1, queue: aQueueRef(), duringLeave: false })).toBe(
			'Match found in Tennis · Singles. Open the match room.'
		);
		expect(matchedMessage({ matchId: 1, queue: null, duringLeave: false })).toBe(
			'Match found. Open the match room.'
		);
	});

	it('explains a match found while stopping', () => {
		expect(matchedMessage({ matchId: 1, queue: null, duringLeave: true })).toBe(
			'Match found. Open the match room. You were matched just before you stopped searching.'
		);
	});
});
