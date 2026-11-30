import { flushSync } from 'svelte';
import { afterEach, beforeEach, describe, expect, expectTypeOf, it, vi } from 'vitest';
import type { CurrentUserOut, LiveServerMessage, UserOut } from '#lib/api/client.ts';
import { Session } from '#lib/stores/session.svelte.ts';
import { alice, bob } from '#lib/testing/fixtures.ts';
import { fakeEnv } from '#lib/testing/live.ts';
import {
	BACKOFF,
	CLOSE,
	LiveSocket,
	STALE_INTERVALS,
	WATCHDOG_INTERVALS,
	type SocketLike
} from './socket.svelte.ts';
import type { LiveEvent, LiveState } from './source.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

/** A WebSocket whose server the spec plays. */
class FakeSocket implements SocketLike {
	onmessage: ((event: MessageEvent) => void) | null = null;
	onclose: ((event: CloseEvent) => void) | null = null;
	/** What the app sent, parsed. */
	sent: unknown[] = [];
	/** The code the app closed it with, if it did. */
	closedWith: number | null = null;

	constructor(readonly url: string) {}

	send(data: string) {
		this.sent.push(JSON.parse(data));
	}

	close(code = 1000) {
		this.closedWith = code;
	}

	/** The server sends `message`, as JSON unless it is a string already. */
	receive(message: unknown) {
		const data = typeof message === 'string' ? message : JSON.stringify(message);
		this.onmessage?.(new MessageEvent('message', { data }));
	}

	/** The server, or the network, closes the socket. */
	drop(code: number) {
		this.onclose?.(new CloseEvent('close', { code }));
	}

	hello(user: UserOut, { pingInterval = 25, keepalive = false, protocol = 1 } = {}) {
		this.receive({
			type: 'hello',
			protocol,
			user_id: user.id,
			ping_interval: pingInterval,
			keepalive
		});
	}
}

const URL = 'ws://localhost/ws/v1/live';
const offs: (() => void)[] = [];

type SetupOptions = { user?: CurrentUserOut | null; random?: () => number };

function setup({ user = alice, random = () => 0.5 }: SetupOptions = {}) {
	const session = new Session();
	if (user) session.signedIn(user);
	const env = fakeEnv();
	const sockets: FakeSocket[] = [];
	const checkForUpdate = vi.fn();
	const live = new LiveSocket({
		session,
		env,
		open: (url) => {
			const socket = new FakeSocket(url);
			sockets.push(socket);
			return socket;
		},
		url: () => URL,
		random,
		checkForUpdate
	});
	const events: LiveEvent[] = [];
	const states: LiveState[] = [];

	return {
		session,
		env,
		live,
		sockets,
		checkForUpdate,
		events,
		states,
		/** The newest socket. */
		get socket() {
			const socket = sockets.at(-1);
			if (!socket) throw new Error('No socket was opened');
			return socket;
		},
		/** Listens the way the stores do, which starts the socket. */
		listen() {
			const off = [
				live.onStateChange((state) => states.push(state)),
				live.subscribe((event) => events.push(event))
			];
			const stop = () => off.forEach((fn) => fn());
			offs.push(stop);
			return stop;
		}
	};
}

/** A socket that is open for `user`. */
function opened(options: SetupOptions = {}) {
	const t = setup(options);
	t.listen();
	t.socket.hello(options.user ?? alice);
	expect(t.live.state).toBe('open');
	return t;
}

beforeEach(() => void vi.useFakeTimers());
afterEach(() => {
	for (const stop of offs.splice(0)) stop();
	vi.useRealTimers();
	vi.restoreAllMocks();
});

describe('the protocol', () => {
	it('matches the server’s event types', () => {
		// A change to the server's events breaks `pnpm check` here
		expectTypeOf<LiveEvent>().toEqualTypeOf<
			Extract<LiveServerMessage, { type: 'matchmaking.changed' | 'match.changed' }>
		>();
		expect(CLOSE.pushDisabled).toBe(4503);
	});
});

describe('connecting', () => {
	it('connects once something listens, while someone is signed in', () => {
		const t = setup();
		expect(t.sockets).toHaveLength(0);

		t.listen();

		expect(t.sockets).toHaveLength(1);
		expect(t.socket.url).toBe(URL);
		expect(t.live.state).toBe('connecting');
	});

	it('waits for someone to sign in', () => {
		const t = setup({ user: null });
		t.listen();
		vi.advanceTimersByTime(60_000);
		expect(t.sockets).toHaveLength(0);

		t.session.signedIn(alice);
		flushSync();

		expect(t.sockets).toHaveLength(1);
	});

	it('opens only on a valid hello', () => {
		const t = setup();
		t.listen();
		t.socket.receive({ type: 'ping' });
		expect(t.live.state).toBe('connecting');

		t.socket.hello(alice);

		expect(t.live.state).toBe('open');
		expect(t.states).toEqual(['connecting', 'open']);
	});

	it('stays off for the page load after a hello of another protocol', () => {
		const t = setup();
		t.listen();

		t.socket.hello(alice, { protocol: 2 });

		expect(t.live.state).toBe('off');
		expect(t.socket.closedWith).toBe(CLOSE.normal);
		expect(t.checkForUpdate).toHaveBeenCalledOnce();
		vi.advanceTimersByTime(10 * 60_000);
		t.env.focus();
		expect(t.sockets).toHaveLength(1);
	});

	it('stays off until the user changes after a hello for someone else', () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const t = setup();
		t.listen();

		t.socket.hello(bob);

		expect(t.live.state).toBe('off');
		expect(t.socket.closedWith).toBe(CLOSE.normal);
		expect(warn).toHaveBeenCalledOnce();
		vi.advanceTimersByTime(10 * 60_000);
		t.env.focus();
		expect(t.sockets).toHaveLength(1);

		t.session.signedIn(bob);
		flushSync();
		expect(t.sockets).toHaveLength(2);
		t.socket.hello(bob);
		expect(t.live.state).toBe('open');
	});

	it('stays off for the page load when the browser won’t open a socket', () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const session = new Session();
		session.signedIn(alice);
		const env = fakeEnv();
		const open = vi.fn(() => {
			throw new DOMException('Not here', 'SecurityError');
		});
		const live = new LiveSocket({ session, env, open, url: () => URL });
		offs.push(live.subscribe(() => {}));

		expect(live.state).toBe('off');
		expect(warn).toHaveBeenCalledOnce();
		vi.advanceTimersByTime(10 * 60_000);
		env.focus();
		expect(open).toHaveBeenCalledOnce();
	});

	it('stops when nothing listens any more, and starts again', () => {
		const t = setup();
		const stop = t.listen();
		const first = t.socket;
		first.hello(alice);

		stop();

		expect(first.closedWith).toBe(CLOSE.normal);
		expect(t.live.state).toBe('off');
		vi.advanceTimersByTime(60_000);
		expect(t.sockets).toHaveLength(1);

		t.listen();
		expect(t.sockets).toHaveLength(2);
	});
});

describe('following the session', () => {
	it('closes the socket when the session resets', () => {
		const t = opened();

		t.session.signedOut();

		expect(t.socket.closedWith).toBe(CLOSE.normal);
		expect(t.live.state).toBe('off');
		vi.advanceTimersByTime(60_000);
		expect(t.sockets).toHaveLength(1);
	});

	it('opens a new socket for the next user, after signing out', () => {
		const t = opened();
		const first = t.socket;

		t.session.signedOut();
		expect(t.live.state).toBe('off');
		t.session.signedIn(bob);
		flushSync();

		expect(first.closedWith).toBe(CLOSE.normal);
		expect(t.sockets).toHaveLength(2);
		// Off until the new socket opens: never a socket of the previous user
		expect(t.live.state).toBe('connecting');
		t.socket.hello(bob);
		expect(t.live.state).toBe('open');
		expect(t.states).toEqual(['connecting', 'open', 'off', 'connecting', 'open']);
	});

	it('refuses a hello for the previous user on the new socket', () => {
		vi.spyOn(console, 'warn').mockImplementation(() => {});
		const t = opened();

		t.session.signedIn(bob);
		flushSync();
		t.socket.hello(alice);

		expect(t.live.state).toBe('off');
	});

	it('switches sockets when another user signs in directly', () => {
		const t = opened();
		const first = t.socket;

		t.session.signedIn(bob);
		expect(first.closedWith).toBe(CLOSE.normal);
		expect(t.live.state).toBe('off');
		flushSync();

		expect(t.sockets).toHaveLength(2);
		t.socket.hello(bob);
		expect(t.live.state).toBe('open');
	});

	it('ignores a sign-in of the same user', () => {
		const t = opened();

		t.session.signedIn(alice);
		flushSync();

		expect(t.sockets).toHaveLength(1);
		expect(t.live.state).toBe('open');
	});
});

describe('closing and reconnecting', () => {
	it.each([1001, 1006, 1011, 1012])('retries after %i, within the back-off', (code) => {
		const t = opened({ random: () => 0.999 });

		t.socket.drop(code);

		expect(t.live.state).toBe('off');
		vi.advanceTimersByTime(998);
		expect(t.sockets).toHaveLength(1);
		vi.advanceTimersByTime(1);
		expect(t.sockets).toHaveLength(2);
	});

	it('waits up to twice as long after each failure, up to 30 s', () => {
		const t = setup({ random: () => 0.999 });
		t.listen();

		for (const limit of [1000, 2000, 4000, 8000, 16_000, 30_000, 30_000]) {
			t.socket.drop(1006);
			const before = t.sockets.length;
			vi.advanceTimersByTime(limit * 0.999 - 1);
			expect(t.sockets).toHaveLength(before);
			vi.advanceTimersByTime(1);
			expect(t.sockets).toHaveLength(before + 1);
		}
	});

	it('waits a random part of the limit', () => {
		const t = opened({ random: () => 0.25 });

		t.socket.drop(1006);

		vi.advanceTimersByTime(249);
		expect(t.sockets).toHaveLength(1);
		vi.advanceTimersByTime(1);
		expect(t.sockets).toHaveLength(2);
	});

	it('starts the back-off again once a socket stayed open for a minute', () => {
		const t = setup({ random: () => 0.999 });
		t.listen();
		for (let i = 0; i < 4; i++) {
			t.socket.drop(1006);
			vi.advanceTimersByTime(BACKOFF.max);
		}
		t.socket.hello(alice);
		t.socket.receive({ type: 'ping' }); // keeps the watchdog quiet
		vi.advanceTimersByTime(BACKOFF.resetAfter);
		t.socket.receive({ type: 'ping' });

		t.socket.drop(1006);

		const before = t.sockets.length;
		vi.advanceTimersByTime(999);
		expect(t.sockets).toHaveLength(before + 1);
	});

	it('keeps counting failures after a socket that closed soon after opening', () => {
		const t = setup({ random: () => 0.999 });
		t.listen();
		t.socket.drop(1006); // attempt 1: up to 1 s
		vi.advanceTimersByTime(1000);
		t.socket.hello(alice);
		t.socket.drop(1011); // attempt 2: up to 2 s

		const before = t.sockets.length;
		vi.advanceTimersByTime(1500);
		expect(t.sockets).toHaveLength(before);
		vi.advanceTimersByTime(500);
		expect(t.sockets).toHaveLength(before + 1);
	});

	it('reconnects at once at the maximum age, without counting it as a failure', () => {
		const t = opened({ random: () => 0.999 });

		t.socket.drop(CLOSE.reconnect);

		expect(t.sockets).toHaveLength(2);
		expect(t.live.state).toBe('connecting');
		t.socket.drop(1006);
		vi.advanceTimersByTime(999);
		expect(t.sockets).toHaveLength(3);
	});

	it.each([CLOSE.unauthorized, CLOSE.notFound, CLOSE.pushDisabled])(
		'stays off after %i',
		(code) => {
			const t = setup();
			t.listen();

			t.socket.drop(code);

			expect(t.live.state).toBe('off');
			vi.advanceTimersByTime(10 * 60_000);
			t.env.focus();
			t.env.goOffline();
			t.env.goOnline();
			expect(t.sockets).toHaveLength(1);
			expect(t.checkForUpdate).not.toHaveBeenCalled();
		}
	);

	it('looks for a new version of the app when the protocol is retired', () => {
		const t = opened();

		t.socket.drop(CLOSE.protocolRetired);

		expect(t.checkForUpdate).toHaveBeenCalledOnce();
		vi.advanceTimersByTime(10 * 60_000);
		expect(t.sockets).toHaveLength(1);
	});

	it('connects again for a new session after 4401', () => {
		const t = opened();
		t.socket.drop(CLOSE.unauthorized);

		// The stores' next request gets 401 too, which ends the session
		t.session.signedOut();
		t.session.signedIn(alice);
		flushSync();

		expect(t.sockets).toHaveLength(2);
	});

	it('makes no attempt while offline, and one at once when back online', () => {
		const t = opened({ random: () => 0 });
		t.env.goOffline();

		t.socket.drop(1006);
		vi.advanceTimersByTime(60_000);
		expect(t.sockets).toHaveLength(1);

		t.env.goOnline();
		expect(t.sockets).toHaveLength(2);
	});

	it('doesn’t connect while offline', () => {
		const t = setup();
		t.env.goOffline();
		t.listen();
		expect(t.sockets).toHaveLength(0);

		t.env.goOnline();
		expect(t.sockets).toHaveLength(1);
	});

	it('tries at once on waking up instead of waiting for the back-off', () => {
		const t = opened({ random: () => 0.999 });
		for (let i = 0; i < 5; i++) {
			t.socket.drop(1006);
			vi.advanceTimersByTime(BACKOFF.max);
		}
		t.socket.drop(1006);
		const before = t.sockets.length;

		t.env.show();

		expect(t.sockets).toHaveLength(before + 1);
		// The scheduled attempt doesn't come on top of it
		vi.advanceTimersByTime(BACKOFF.max);
		expect(t.sockets).toHaveLength(before + 1);
	});
});

describe('liveness', () => {
	it('answers every ping', () => {
		const t = opened();

		t.socket.receive({ type: 'ping' });
		t.socket.receive({ type: 'ping' });

		expect(t.socket.sent).toEqual([{ type: 'pong' }, { type: 'pong' }]);
	});

	it('keeps a socket that hears from the server', () => {
		const t = opened();

		for (let i = 0; i < 10; i++) {
			vi.advanceTimersByTime(25_000);
			t.socket.receive({ type: 'ping' });
		}

		expect(t.sockets).toHaveLength(1);
		expect(t.live.state).toBe('open');
	});

	it('replaces a socket that went silent', () => {
		const t = opened({ random: () => 0 });
		const silent = WATCHDOG_INTERVALS * 25_000;

		vi.advanceTimersByTime(silent - 1);
		expect(t.socket.closedWith).toBeNull();
		vi.advanceTimersByTime(1);

		expect(t.sockets[0].closedWith).toBe(CLOSE.normal);
		expect(t.live.state).toBe('off');
		// Then the back-off, as after any other failure
		vi.advanceTimersByTime(1);
		expect(t.sockets).toHaveLength(2);
		expect(t.live.state).toBe('connecting');
	});

	it('keeps its own ping interval when the server’s makes no sense', () => {
		const t = setup({ random: () => 0 });
		t.listen();
		t.socket.hello(alice, { pingInterval: 0 });

		vi.advanceTimersByTime(WATCHDOG_INTERVALS * 25_000 - 1);

		expect(t.socket.closedWith).toBeNull();
		expect(t.live.state).toBe('open');
	});

	it('times the watchdog with the server’s ping interval', () => {
		const t = setup({ random: () => 0 });
		t.listen();
		t.socket.hello(alice, { pingInterval: 2 });

		vi.advanceTimersByTime(WATCHDOG_INTERVALS * 2000);

		expect(t.sockets[0].closedWith).toBe(CLOSE.normal);
	});

	it('replaces a stale socket at once on waking up', () => {
		const t = opened();
		const stale = STALE_INTERVALS * 25_000;

		vi.advanceTimersByTime(stale);
		t.env.focus();
		expect(t.sockets).toHaveLength(1);

		vi.advanceTimersByTime(1);
		t.env.show();

		expect(t.sockets[0].closedWith).toBe(CLOSE.normal);
		expect(t.sockets).toHaveLength(2);
		expect(t.live.state).toBe('connecting');
	});

	it('keeps its socket while the page is hidden', () => {
		const t = opened();

		t.env.hide();
		t.socket.receive({ type: 'matchmaking.changed' });

		expect(t.socket.closedWith).toBeNull();
		expect(t.events).toEqual([{ type: 'matchmaking.changed' }]);
	});
});

describe('events', () => {
	it('passes the server’s events on', () => {
		const t = opened();

		t.socket.receive({ type: 'matchmaking.changed' });
		t.socket.receive({ type: 'match.changed', match_id: 7, extra: 'ignored' });

		expect(t.events).toEqual([
			{ type: 'matchmaking.changed' },
			{ type: 'match.changed', match_id: 7 }
		]);
	});

	it('ignores what it doesn’t know', () => {
		const t = opened();

		t.socket.receive({ type: 'match.started', match_id: 7 });
		t.socket.receive({ type: 'match.changed' });
		t.socket.receive('not JSON');
		t.socket.receive('null');
		t.socket.receive('42');

		expect(t.events).toEqual([]);
		expect(t.live.state).toBe('open');
	});

	it('passes nothing on before the hello', () => {
		const t = setup();
		t.listen();

		t.socket.receive({ type: 'matchmaking.changed' });

		expect(t.events).toEqual([]);
	});

	it('stops listening to a socket it closed', () => {
		const t = opened();
		const first = t.socket;
		t.session.signedOut();

		first.receive({ type: 'matchmaking.changed' });
		first.drop(1006);

		expect(t.events).toEqual([]);
		vi.advanceTimersByTime(60_000);
		expect(t.sockets).toHaveLength(1);
	});
});

describe('carriesKeepAlive', () => {
	it('is false with this release’s server', () => {
		const t = opened();
		expect(t.live.carriesKeepAlive).toBe(false);
	});

	it('follows the hello, and drops with the socket', () => {
		const t = setup();
		t.listen();
		t.socket.hello(alice, { keepalive: true });
		expect(t.live.carriesKeepAlive).toBe(true);

		t.socket.drop(1006);

		expect(t.live.carriesKeepAlive).toBe(false);
	});
});
