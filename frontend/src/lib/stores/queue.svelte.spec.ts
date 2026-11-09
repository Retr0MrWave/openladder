import { flushSync } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { MatchmakingStatusOut } from '#lib/api/client.ts';
import {
	deferred,
	mockApi,
	networkError,
	ok,
	sequence,
	serverError,
	type MockResponse
} from '#lib/testing/api.ts';
import { aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import { advance, fakeEnv, fakeSource, flush } from '#lib/testing/live.ts';
import { QueueStore, type QueueEvents } from './queue.svelte.ts';

const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';

const doubles = aQueueRef({ id: 2, name: 'Doubles' });

type Reply =
	| MockResponse<MatchmakingStatusOut>
	| (() => MockResponse<MatchmakingStatusOut> | Promise<MockResponse<MatchmakingStatusOut>>);

/** A store on a fake server: `status` answers the first poll, and later ones unless replaced. */
function setup(status: Reply = ok(aStatus('not_searching'))) {
	const server = mockApi();
	const env = fakeEnv();
	const live = fakeSource();
	const reply = (r: Reply) => (typeof r === 'function' ? r : () => r);
	server.on('get', STATUS, reply(status));
	server.on('post', HEARTBEAT, reply(status));

	const store = new QueueStore({ env, live });
	const events: [keyof QueueEvents, unknown][] = [];
	for (const name of ['matched', 'match-changed', 'paused', 'stopped'] as const) {
		store.on(name, (payload) => events.push([name, payload]));
	}
	stores.push(store);

	return {
		server,
		env,
		live,
		store,
		events,
		/** The event names fired so far, then forgets them. */
		fired() {
			const names = events.map(([name]) => name);
			events.length = 0;
			return names;
		},
		statuses: () => server.calls('get', STATUS).length,
		heartbeats: () => server.calls('post', HEARTBEAT).length,
		/** Starts the store and lets its first answer arrive. */
		async start() {
			store.start();
			await flush();
		},
		/** Makes every later poll and heartbeat answer `next`. */
		answer(next: Reply) {
			server.on('get', STATUS, reply(next));
			server.on('post', HEARTBEAT, reply(next));
		}
	};
}

const stores: QueueStore[] = [];

beforeEach(() => void vi.useFakeTimers());
afterEach(() => {
	for (const store of stores.splice(0)) store.reset();
	vi.useRealTimers();
});

describe('polling while not searching', () => {
	it('asks for the status at once, then every 5 s', async () => {
		const { store, start, statuses, heartbeats } = setup();
		await start();
		expect(statuses()).toBe(1);
		expect(store.phase).toBe('idle');

		await advance(4900);
		expect(statuses()).toBe(1);
		await advance(100);
		expect(statuses()).toBe(2);
		await advance(5000);
		expect(statuses()).toBe(3);
		expect(heartbeats()).toBe(0);
	});

	it('is unknown until the first answer', async () => {
		const { store, server } = setup();
		const first = deferred<MatchmakingStatusOut>();
		server.on('get', STATUS, first.handler);
		store.start();
		await flush();
		expect(store.phase).toBe('unknown');
		expect(store.status).toBeNull();

		first.resolve(ok(aStatus('not_searching')));
		await flush();
		expect(store.phase).toBe('idle');
	});

	it('sends nothing while the tab is hidden, and asks at once when it shows again', async () => {
		const { env, start, statuses } = setup();
		await start();
		await advance(1000);
		env.hide();
		await advance(60_000);
		expect(statuses()).toBe(1);

		env.show();
		await flush();
		expect(statuses()).toBe(2);
		await advance(5000);
		expect(statuses()).toBe(3);
	});

	it('asks at once when the window gets focus, and restarts the wait', async () => {
		const { env, start, statuses } = setup();
		await start();
		await advance(3000);
		env.focus();
		await flush();
		expect(statuses()).toBe(2);
		await advance(4900);
		expect(statuses()).toBe(2);
		await advance(100);
		expect(statuses()).toBe(3);
	});

	it('also polls while paused, never heartbeating', async () => {
		const { store, start, statuses, heartbeats } = setup(ok(aStatus('paused')));
		await start();
		expect(store.phase).toBe('paused');
		await advance(10_000);
		expect(statuses()).toBe(3);
		expect(heartbeats()).toBe(0);
	});
});

describe('searching', () => {
	it('joins with the queue id, then heartbeats every 2 s, using their answers', async () => {
		const { server, store, start, heartbeats, answer } = setup();
		server.on('put', TICKET, () => ok(aStatus('searching')));
		await start();
		answer(ok(aStatus('searching', { ticket: aTicket({ queue: doubles }) })));

		const result = await store.join(2);
		expect(result.ok).toBe(true);
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
		expect(store.phase).toBe('searching');

		await flush();
		expect(heartbeats()).toBe(1); // the join pokes the loop: the mode switches at once
		await advance(10_000);
		expect(heartbeats()).toBe(6);
		expect(store.ticket?.queue.name).toBe('Doubles');
	});

	it('stops heartbeating once a heartbeat says the search paused, and polls every 5 s', async () => {
		const { store, start, statuses, heartbeats, answer, fired } = setup(
			ok(aStatus('searching'))
		);
		await start();
		expect(statuses()).toBe(1);

		answer(ok(aStatus('paused')));
		await advance(2000);
		expect(heartbeats()).toBe(1);
		expect(store.phase).toBe('paused');
		expect(fired()).toEqual(['paused']);

		await advance(10_000);
		expect(heartbeats()).toBe(1);
		expect(statuses()).toBe(3);
	});

	it('keeps heartbeating in a hidden tab, and heartbeats at once when it shows again', async () => {
		const { env, start, heartbeats } = setup(ok(aStatus('searching')));
		await start();
		env.hide();
		await advance(10_000);
		expect(heartbeats()).toBe(5);

		await advance(500);
		env.show();
		await flush();
		expect(heartbeats()).toBe(6);
	});

	it('resumes with the paused queue', async () => {
		const { server, store, start } = setup(
			ok(aStatus('paused', { ticket: aTicket({ queue: doubles, is_active: false }) }))
		);
		server.on('put', TICKET, () => ok(aStatus('searching')));
		await start();

		await store.resume();
		expect(server.calls('put', TICKET)[0].body).toEqual({ queue_id: 2 });
		expect(store.phase).toBe('searching');
	});

	it('sends one request for a double tap', async () => {
		const { server, store, start } = setup();
		const put = deferred<MatchmakingStatusOut>();
		server.on('put', TICKET, put.handler);
		await start();

		const first = store.join(1);
		const second = store.join(1);
		expect(store.busy).toBe('join');
		expect(await second).toMatchObject({ ok: false, problem: { code: 'aborted' } });

		put.resolve(ok(aStatus('searching')));
		expect((await first).ok).toBe(true);
		expect(server.calls('put', TICKET)).toHaveLength(1);
		expect(store.busy).toBeNull();
	});

	it('reports a failed join and keeps the state', async () => {
		const { server, store, start } = setup();
		server.on('put', TICKET, () => serverError());
		await start();

		const result = await store.join(1);
		expect(result).toMatchObject({ ok: false, problem: { code: 'server' } });
		expect(store.phase).toBe('idle');
		expect(store.busy).toBeNull();
		expect(store.connection).toBe('ok');
	});
});

describe('the timer', () => {
	it('counts on from the server', async () => {
		const ticket = aTicket({ waited_seconds: 95 });
		const { store, start } = setup(ok(aStatus('searching', { ticket })));
		await start();
		expect(store.waitedSeconds).toBe(95);

		await vi.advanceTimersByTimeAsync(1999); // between heartbeats, and still within the second
		expect(store.waitedSeconds).toBe(96);
	});

	it('never steps back on a re-sync, and restarts for a new wait', async () => {
		const ticket = aTicket({ waited_seconds: 95 });
		const { store, start, answer } = setup(ok(aStatus('searching', { ticket })));
		await start();

		answer(ok(aStatus('searching', { ticket: { ...ticket, waited_seconds: 97 } })));
		await advance(1000);
		await vi.advanceTimersByTimeAsync(1000);
		expect(store.waitedSeconds).toBe(97); // 95 + 2 s
		await flush(); // the heartbeat at 2 s answered 97
		await vi.advanceTimersByTimeAsync(1000);
		expect(store.waitedSeconds).toBe(98); // 95 + 3 s, not 97 + 1 s: no step back

		const resumed = { ...ticket, queued_at: '2026-01-01T12:05:00Z', waited_seconds: 0 };
		answer(ok(aStatus('searching', { ticket: resumed })));
		await advance(1000);
		expect(store.waitedSeconds).toBe(0);
	});

	it('follows the server when it is ahead', async () => {
		const ticket = aTicket({ waited_seconds: 10 });
		const { store, start, answer } = setup(ok(aStatus('searching', { ticket })));
		await start();
		answer(ok(aStatus('searching', { ticket: { ...ticket, waited_seconds: 20 } })));
		await advance(2000);
		expect(store.waitedSeconds).toBe(20);
	});

	it('is null without a search', async () => {
		const { store, start } = setup();
		await start();
		expect(store.waitedSeconds).toBeNull();
	});
});

describe('the order of answers', () => {
	it('drops a heartbeat that was in flight when leave() started', async () => {
		const { server, store, start, answer } = setup(ok(aStatus('searching')));
		server.on('delete', TICKET, () => ok(aStatus('not_searching')));
		await start();

		const beat = deferred<MatchmakingStatusOut>();
		answer(beat.handler);
		await advance(2000);
		expect(server.calls('post', HEARTBEAT)).toHaveLength(1);

		await store.leave();
		expect(store.phase).toBe('idle');
		answer(ok(aStatus('not_searching'))); // for the poll that follows the mutation
		beat.resolve(ok(aStatus('searching')));
		await flush();
		expect(store.phase).toBe('idle');
	});

	it('drops a poll that was sent during leave(), whichever answers first', async () => {
		const { server, store, start, answer } = setup(ok(aStatus('searching')));
		const leaving = deferred<MatchmakingStatusOut>();
		server.on('delete', TICKET, leaving.handler);
		await start();

		// The server handled this heartbeat before the DELETE, so it still says "searching"
		const beat = deferred<MatchmakingStatusOut>();
		answer(beat.handler);
		const left = store.leave();
		await advance(2000);
		expect(server.calls('post', HEARTBEAT)).toHaveLength(1);

		answer(ok(aStatus('not_searching'))); // for the poll that follows the mutation
		leaving.resolve(ok(aStatus('not_searching')));
		await left;
		beat.resolve(ok(aStatus('searching')));
		await flush();
		expect(store.phase).toBe('idle');
	});

	it('drops a poll that answers while a mutation is in flight', async () => {
		const { server, store, start, answer, heartbeats } = setup(ok(aStatus('searching')));
		const leaving = deferred<MatchmakingStatusOut>();
		server.on('delete', TICKET, leaving.handler);
		await start();

		const left = store.leave();
		await advance(2000); // a heartbeat answers "searching" while the DELETE is pending
		expect(heartbeats()).toBe(1);
		expect(store.phase).toBe('searching');

		answer(ok(aStatus('not_searching')));
		leaving.resolve(ok(aStatus('not_searching')));
		await left;
		await flush();
		expect(store.phase).toBe('idle');
	});
});

describe('new matches', () => {
	it('stay quiet for a match that existed at boot', async () => {
		const { store, start, fired } = setup(ok(aStatus('match_found', { current_match_id: 7 })));
		await start();
		expect(store.currentMatchId).toBe(7);
		expect(store.foundMatchId).toBeNull();

		await advance(5000);
		expect(fired()).toEqual([]);
		expect(store.foundMatchId).toBeNull();
	});

	it('stay quiet when my own cancel answers with an old match', async () => {
		const { server, store, start, fired } = setup(
			ok(aStatus('searching', { current_match_id: 7 }))
		);
		server.on('delete', TICKET, () => ok(aStatus('match_found', { current_match_id: 7 })));
		await start();

		const result = await store.leave();
		expect(result).toEqual({ ok: true, data: { newMatchId: null } });
		expect(fired()).toEqual([]);
		expect(store.phase).toBe('idle');
		expect(store.foundMatchId).toBeNull();
	});

	it('say "stopped" when another tab cancels', async () => {
		const { store, start, answer, events } = setup(
			ok(aStatus('searching', { current_match_id: 7 }))
		);
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 7 })));
		await advance(2000);
		expect(events).toEqual([['stopped', { queue: aQueueRef() }]]);
		expect(store.phase).toBe('idle');
	});

	it('announce a real match, with the queue it was found in', async () => {
		const { store, start, answer, events } = setup(ok(aStatus('searching')));
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 12 })));
		await advance(2000);

		expect(events).toEqual([
			['matched', { matchId: 12, queue: aQueueRef(), duringLeave: false }],
			['match-changed', { from: null, to: 12 }]
		]);
		expect(store.foundMatchId).toBe(12);
		expect(store.found).toEqual({ matchId: 12, queue: aQueueRef() });
	});

	it('announce a match revealed by my own cancel', async () => {
		const { server, store, start, events } = setup(
			ok(aStatus('searching', { current_match_id: 7 }))
		);
		server.on('delete', TICKET, () => ok(aStatus('match_found', { current_match_id: 12 })));
		await start();

		const result = await store.leave();
		expect(result).toEqual({ ok: true, data: { newMatchId: 12 } });
		expect(events).toEqual([
			['matched', { matchId: 12, queue: aQueueRef(), duringLeave: true }],
			['match-changed', { from: 7, to: 12 }]
		]);
	});

	it('only change the current match when an older one is current again', async () => {
		const { store, start, answer, events } = setup(
			ok(aStatus('match_found', { current_match_id: 12 }))
		);
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 7 })));
		await advance(5000);
		expect(events).toEqual([['match-changed', { from: 12, to: 7 }]]);
		expect(store.foundMatchId).toBeNull();
	});

	it('keep the search going when the current match concludes', async () => {
		const { store, start, answer, events } = setup(
			ok(aStatus('searching', { current_match_id: 12 }))
		);
		await start();
		answer(ok(aStatus('searching', { current_match_id: null })));
		await advance(2000);
		expect(events).toEqual([['match-changed', { from: 12, to: null }]]);
		expect(store.phase).toBe('searching');
	});

	it('are announced when found while not searching here', async () => {
		const { store, start, answer, events } = setup();
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 3 })));
		await advance(5000);
		expect(events[0]).toEqual(['matched', { matchId: 3, queue: null, duringLeave: false }]);
		expect(store.foundMatchId).toBe(3);
	});

	it('stop being news once acknowledged, or once the current match moves on', async () => {
		const { store, start, answer } = setup(ok(aStatus('searching')));
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 12 })));
		await advance(2000);

		store.acknowledge(7);
		expect(store.foundMatchId).toBe(12);
		store.acknowledge(12);
		expect(store.foundMatchId).toBeNull();

		answer(ok(aStatus('match_found', { current_match_id: 13 })));
		await advance(5000);
		expect(store.foundMatchId).toBe(13);
		answer(ok(aStatus('not_searching')));
		await advance(5000);
		expect(store.foundMatchId).toBeNull();
	});

	it('are seeded again after a reset, so the next first answer is quiet', async () => {
		const { store, start, answer, fired } = setup(ok(aStatus('searching')));
		await start();
		answer(ok(aStatus('match_found', { current_match_id: 12 })));
		await advance(2000);
		expect(fired()).toContain('matched');

		store.reset();
		expect(store.foundMatchId).toBeNull();
		answer(ok(aStatus('match_found', { current_match_id: 14 })));
		await start();
		expect(store.currentMatchId).toBe(14);
		expect(fired()).toEqual([]);
		expect(store.foundMatchId).toBeNull();
	});
});

describe('failures', () => {
	it('say "retrying" after two in a row, back off, and recover', async () => {
		const { store, server, start, statuses } = setup();
		await start();
		server.on(
			'get',
			STATUS,
			sequence(networkError(), serverError(), ok(aStatus('not_searching')))
		);

		await advance(5000);
		expect(statuses()).toBe(2);
		expect(store.connection).toBe('ok');

		await advance(5000); // the first retry, 5 s later
		expect(statuses()).toBe(3);
		expect(store.connection).toBe('retrying');

		await advance(9900); // then 10 s
		expect(statuses()).toBe(3);
		await advance(100);
		expect(statuses()).toBe(4);
		expect(store.connection).toBe('ok');
		expect(store.phase).toBe('idle');
	});

	it('back off heartbeats from 2 s to 10 s', async () => {
		const { start, answer, heartbeats } = setup(ok(aStatus('searching')));
		await start();
		answer(networkError());

		const at: number[] = [];
		for (let t = 0; t < 40_000; t += 500) {
			const before = heartbeats();
			await advance(500);
			if (heartbeats() > before) at.push(t + 500);
		}
		// 2 s, then 2, 4, 8 and 10 s apart
		expect(at.slice(0, 6)).toEqual([2000, 4000, 8000, 16_000, 26_000, 36_000]);
	});

	it('park while offline, and ask at once when back online', async () => {
		const { env, start, server, statuses } = setup();
		await start();
		env.goOffline();
		server.on('get', STATUS, () => networkError());
		await advance(5000);
		await advance(60_000);
		expect(statuses()).toBe(2);

		server.on('get', STATUS, () => ok(aStatus('not_searching')));
		env.goOnline();
		await flush();
		expect(statuses()).toBe(3);
	});
});

describe('reset', () => {
	it('stops the loop and forgets everything', async () => {
		const { store, start, statuses } = setup(ok(aStatus('searching', { current_match_id: 7 })));
		await start();
		store.reset();

		expect(store.status).toBeNull();
		expect(store.phase).toBe('unknown');
		expect(store.currentMatchId).toBeNull();
		expect(store.waitedSeconds).toBeNull();
		await advance(30_000);
		expect(statuses()).toBe(1);
	});

	it('ignores the answer of an action that was running', async () => {
		const { server, store, start } = setup();
		const put = deferred<MatchmakingStatusOut>();
		server.on('put', TICKET, put.handler);
		await start();

		const joining = store.join(1);
		store.reset();
		put.resolve(ok(aStatus('searching')));
		await joining;
		expect(store.status).toBeNull();
		expect(store.busy).toBeNull();
	});

	it('detaches from the page and the push source', async () => {
		const { store, env, live, start } = setup();
		await start();
		expect(env.listeners).toBeGreaterThan(0);
		expect(live.listeners).toBeGreaterThan(0);
		store.reset();
		expect(env.listeners).toBe(0);
		expect(live.listeners).toBe(0);
	});
});

describe('start', () => {
	it('is idempotent', async () => {
		const { store, statuses } = setup();
		const stop = store.start();
		expect(store.start()).toBe(stop);
		await flush();
		expect(statuses()).toBe(1);
		stop();
	});

	it('subscribes its caller to nothing, so an effect around it never restarts it', async () => {
		const { store, statuses, heartbeats, answer } = setup();
		let runs = 0;
		const cleanup = $effect.root(() => {
			$effect(() => {
				runs++;
				return store.start();
			});
		});
		await flush();
		answer(ok(aStatus('searching')));
		await advance(10_000);
		flushSync();
		// Each answer changed the state, and the loop kept its cadence: polls at 0 and 5 s, then
		// heartbeats at 7 and 9 s
		expect(runs).toBe(1);
		expect(statuses()).toBe(2);
		expect(heartbeats()).toBe(2);
		cleanup();
	});
});

describe('with push', () => {
	it('polls the status every 30 s while connected, and asks once on connecting', async () => {
		const { live, start, statuses } = setup();
		await start();
		live.open();
		await flush();
		expect(statuses()).toBe(2);

		await advance(29_900);
		expect(statuses()).toBe(2);
		await advance(100);
		expect(statuses()).toBe(3);
	});

	it('heartbeats every 10 s while connected', async () => {
		const { live, start, heartbeats } = setup(ok(aStatus('searching')));
		await start();
		live.open();
		await flush();
		expect(heartbeats()).toBe(1);
		await advance(20_000);
		expect(heartbeats()).toBe(3);
	});

	it('stops heartbeating when the connection keeps the search alive', async () => {
		const server = mockApi();
		const live = fakeSource({ carriesKeepAlive: true });
		server.on('get', STATUS, () => ok(aStatus('searching')));
		server.on('post', HEARTBEAT, () => ok(aStatus('searching')));
		const store = new QueueStore({ env: fakeEnv(), live });
		stores.push(store);
		store.start();
		await flush();
		live.open();
		await advance(60_000);
		expect(server.calls('post', HEARTBEAT)).toHaveLength(0);
		expect(server.calls('get', STATUS)).toHaveLength(4);
	});

	it('asks at once on "matchmaking.changed"', async () => {
		const { live, start, statuses } = setup();
		await start();
		live.open();
		await flush();
		live.emit({ type: 'matchmaking.changed' });
		await flush();
		expect(statuses()).toBe(3);
		live.emit({ type: 'match.changed', match_id: 7 });
		await flush();
		expect(statuses()).toBe(3);
	});

	it('returns to the normal cadence when disconnected', async () => {
		const { live, start, statuses } = setup();
		await start();
		live.open();
		await advance(1000);
		live.close();
		await flush();
		expect(statuses()).toBe(3);
		await advance(5000);
		expect(statuses()).toBe(4);
	});
});
