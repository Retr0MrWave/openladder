/**
 * Server push (#25): the app's `LiveSource`, a WebSocket per tab to `/ws/v1/live`. Its events tell
 * the stores when to fetch again, so they poll only as a safety net while it is `open`, and as
 * usual while it is `off`. Nothing depends on it: when push is off on the server (no Redis), the
 * socket closes with 4503 and stays off for the page load.
 *
 * It runs while anything listens, which the stores do from `onMount`, and follows the session: it
 * connects only while someone is signed in, closes when the session resets, and opens again for
 * the next user, whose `hello` must name them. Hidden tabs keep their socket: that is how a
 * background tab hears "match found".
 *
 * The protocol and its close codes are in docs/live-updates.md, and its messages' types are
 * generated from the server's (`LiveServerMessage`).
 */
import { untrack } from 'svelte';
import { updated } from '$app/state';
import type { LivePong, LiveServerMessage } from '#lib/api/client.ts';
import { session as appSession, type Session } from '#lib/stores/session.svelte.ts';
import { browserEnv, type LiveEnv } from './env.ts';
import type { LiveEvent, LiveSource, LiveState } from './source.ts';

export const PROTOCOL = 1;

/** The close codes the server sends (`CloseCode` in matchmaking/live/events.py), and ours. */
export const CLOSE = {
	/** Ours: the session ended, or nothing listens any more. */
	normal: 1000,
	/** The socket reached its maximum age: reconnect at once, which checks the session again. */
	reconnect: 4000,
	/** This protocol isn't served any more: a new version of the app is out. */
	protocolRetired: 4400,
	/** Not signed in, or the session ended. */
	unauthorized: 4401,
	/** No such path: a bug. */
	notFound: 4404,
	/** Push is off on this server. */
	pushDisabled: 4503
} as const;

/** Waits between attempts: a random part of `min(max, base × 2^attempt)`, in ms. */
export const BACKOFF = {
	base: 1000,
	max: 30_000,
	/** A socket that stays open this long starts the waits from the beginning again. */
	resetAfter: 60_000
} as const;

/** Without any message for this many ping intervals, the connection is taken for dead. */
export const WATCHDOG_INTERVALS = 2.5;
/** On waking up, a socket silent for this many ping intervals is replaced at once. */
export const STALE_INTERVALS = 2;
/** The server's ping interval until its `hello` says, in seconds. */
const DEFAULT_PING_INTERVAL = 25;

/** The part of a `WebSocket` used here. */
export interface SocketLike {
	onmessage: ((event: MessageEvent) => void) | null;
	onclose: ((event: CloseEvent) => void) | null;
	send(data: string): void;
	close(code?: number): void;
}

export type LiveSocketDeps = {
	session?: Pick<Session, 'status' | 'user' | 'onReset'>;
	env?: LiveEnv;
	/** Opens a socket to `url`. `null`: never connects. */
	open?: ((url: string) => SocketLike) | null;
	url?: () => string;
	/** A number in [0, 1), for the back-off's jitter. */
	random?: () => number;
	/** Asks whether a new version of the app is out, which shows the update bar. */
	checkForUpdate?: () => void;
};

type Listener<T> = (value: T) => void;

/** Why the socket stays off: for the page load, or until the user changes. */
type Block = 'page' | 'user' | null;

export const liveUrl = () =>
	`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/v1/live`;

export class LiveSocket implements LiveSource {
	#state = $state<LiveState>('off');
	#keepalive = $state(false);

	#session: NonNullable<LiveSocketDeps['session']>;
	#env: LiveEnv;
	#open: LiveSocketDeps['open'];
	#url: () => string;
	#random: () => number;
	#checkForUpdate: () => void;

	#events: Listener<LiveEvent>[] = [];
	#states: Listener<LiveState>[] = [];
	#stop: (() => void) | null = null;

	/** The user the socket is for: the signed-in one, `null` while nobody is. */
	#userId: number | null = null;
	#socket: SocketLike | null = null;
	#blocked: Block = null;
	/** Failed attempts since the last socket that stayed open long enough. */
	#attempt = 0;
	/** Seconds. */
	#pingInterval = DEFAULT_PING_INTERVAL;
	/** When the socket last heard from the server, a `performance.now()` time. */
	#lastMessageAt = 0;
	#retryTimer: ReturnType<typeof setTimeout> | undefined;
	#watchdog: ReturnType<typeof setTimeout> | undefined;
	#settled: ReturnType<typeof setTimeout> | undefined;

	constructor({
		session = appSession,
		env = browserEnv,
		open = (url) => new WebSocket(url),
		url = liveUrl,
		random = Math.random,
		checkForUpdate = () => void updated.check()
	}: LiveSocketDeps = {}) {
		this.#session = session;
		this.#env = env;
		this.#open = open;
		this.#url = url;
		this.#random = random;
		this.#checkForUpdate = checkForUpdate;
	}

	get state(): LiveState {
		return this.#state;
	}

	/** Never with this release's server: its `hello` says `keepalive: false`. */
	get carriesKeepAlive(): boolean {
		return this.#state === 'open' && this.#keepalive;
	}

	subscribe(listener: Listener<LiveEvent>): () => void {
		this.#events = [...this.#events, listener];
		this.#start();
		return this.#unsubscribe(() => {
			this.#events = this.#events.filter((other) => other !== listener);
		});
	}

	onStateChange(listener: Listener<LiveState>): () => void {
		this.#states = [...this.#states, listener];
		this.#start();
		return this.#unsubscribe(() => {
			this.#states = this.#states.filter((other) => other !== listener);
		});
	}

	/** It runs while anything listens. */
	#unsubscribe(remove: () => void): () => void {
		let done = false;
		return () => {
			if (done) return;
			done = true;
			remove();
			if (this.#events.length === 0 && this.#states.length === 0) this.#stopAll();
		};
	}

	#start() {
		if (this.#stop) return;
		const offs: (() => void)[] = [];
		this.#stop = () => offs.forEach((off) => off());
		offs.push(
			this.#session.onReset(() => this.#reset()),
			this.#env.onWake(() => this.#wake()),
			$effect.root(() => {
				$effect(() => {
					const userId = this.#signedIn();
					untrack(() => this.#follow(userId));
				});
			})
		);
		// The effect runs later: no need to wait for it
		this.#follow(this.#signedIn());
	}

	#stopAll() {
		this.#stop?.();
		this.#stop = null;
		this.#reset();
	}

	#signedIn(): number | null {
		return this.#session.status === 'authenticated' ? (this.#session.user?.id ?? null) : null;
	}

	/** Connects for a newly signed-in user, after closing the previous user's socket. */
	#follow(userId: number | null) {
		if (userId === this.#userId) return;
		this.#reset();
		this.#userId = userId;
		this.#connect();
	}

	/** Closes everything and forgets the user, for a reset of the session. */
	#reset() {
		this.#drop();
		clearTimeout(this.#retryTimer);
		this.#userId = null;
		this.#attempt = 0;
		if (this.#blocked === 'user') this.#blocked = null;
	}

	#connect() {
		clearTimeout(this.#retryTimer);
		if (!this.#stop || !this.#open || this.#socket || this.#blocked) return;
		if (this.#userId === null || !this.#env.online()) return;

		let socket: SocketLike;
		try {
			socket = this.#open(this.#url());
		} catch (error) {
			// Such as a page whose address the browser won't connect to: it would fail every time
			console.warn('Live updates: no socket', error);
			this.#blocked = 'page';
			return;
		}
		this.#socket = socket;
		socket.onmessage = (event) => {
			if (this.#socket === socket) this.#receive(socket, event.data);
		};
		socket.onclose = ({ code }) => {
			if (this.#socket === socket) this.#closed(code);
		};
		this.#lastMessageAt = performance.now();
		this.#armWatchdog();
		this.#setState('connecting');
	}

	#receive(socket: SocketLike, data: unknown) {
		this.#lastMessageAt = performance.now();
		this.#armWatchdog();
		let message: LiveServerMessage;
		try {
			message = JSON.parse(String(data));
		} catch {
			return;
		}
		switch (message?.type) {
			case 'hello':
				this.#hello(message);
				break;
			case 'ping':
				socket.send(JSON.stringify({ type: 'pong' } satisfies LivePong));
				break;
			case 'matchmaking.changed':
				if (this.#state === 'open') this.#emit({ type: 'matchmaking.changed' });
				break;
			case 'match.changed':
				if (this.#state === 'open' && typeof message.match_id === 'number') {
					this.#emit({ type: 'match.changed', match_id: message.match_id });
				}
				break;
			// Newer messages are for newer apps
		}
	}

	#hello(hello: Extract<LiveServerMessage, { type: 'hello' }>) {
		if ((hello.protocol as number) !== PROTOCOL) {
			// A new server, and a new app with it
			this.#drop();
			this.#blocked = 'page';
			this.#checkForUpdate();
			return;
		}
		if (hello.user_id !== this.#userId) {
			// The session cookie belongs to someone else than this tab thinks
			console.warn(
				`Live updates: the server says user ${hello.user_id}, this page says ${this.#userId}`
			);
			this.#drop();
			this.#blocked = 'user';
			return;
		}
		this.#pingInterval = hello.ping_interval > 0 ? hello.ping_interval : DEFAULT_PING_INTERVAL;
		this.#keepalive = hello.keepalive;
		this.#armWatchdog();
		clearTimeout(this.#settled);
		this.#settled = setTimeout(() => (this.#attempt = 0), BACKOFF.resetAfter);
		this.#setState('open');
	}

	#closed(code: number) {
		this.#drop();
		switch (code) {
			case CLOSE.reconnect:
				this.#connect();
				break;
			case CLOSE.unauthorized:
				// Until the session changes. The stores' next fetch gets a 401 too, which ends it
				this.#blocked = 'user';
				break;
			case CLOSE.protocolRetired:
				this.#blocked = 'page';
				this.#checkForUpdate();
				break;
			case CLOSE.notFound:
			case CLOSE.pushDisabled:
				this.#blocked = 'page';
				break;
			default:
				// Going away, the network, a server error or restart
				this.#retryLater();
		}
	}

	#retryLater() {
		const delay = this.#random() * Math.min(BACKOFF.max, BACKOFF.base * 2 ** this.#attempt);
		this.#attempt++;
		clearTimeout(this.#retryTimer);
		this.#retryTimer = setTimeout(() => this.#connect(), delay);
	}

	/** The page woke up or came back online. */
	#wake() {
		if (!this.#socket) {
			// Don't wait for the back-off, or for a retry that came while offline
			this.#connect();
			return;
		}
		// A laptop that slept, or Wi-Fi that changed, leaves a socket that only looks open, and the
		// watchdog's timer may have been throttled meanwhile
		const silentFor = performance.now() - this.#lastMessageAt;
		if (silentFor > STALE_INTERVALS * this.#pingInterval * 1000) {
			this.#drop();
			this.#connect();
		}
	}

	#armWatchdog() {
		clearTimeout(this.#watchdog);
		this.#watchdog = setTimeout(
			() => {
				this.#drop();
				this.#retryLater();
			},
			WATCHDOG_INTERVALS * this.#pingInterval * 1000
		);
	}

	/** Closes the socket without waiting for it, and goes `off`. */
	#drop() {
		clearTimeout(this.#watchdog);
		clearTimeout(this.#settled);
		const socket = this.#socket;
		this.#socket = null;
		if (socket) {
			socket.onmessage = socket.onclose = null;
			socket.close(CLOSE.normal);
		}
		this.#keepalive = false;
		this.#setState('off');
	}

	#setState(next: LiveState) {
		if (this.#state === next) return;
		this.#state = next;
		for (const listener of this.#states) listener(next);
	}

	#emit(event: LiveEvent) {
		for (const listener of this.#events) listener(event);
	}
}

/** The app's socket. Specs build their own with a fake, and the app's never connects in them. */
export const liveSocket = new LiveSocket({
	open: import.meta.env.MODE === 'test' ? null : (url) => new WebSocket(url)
});
