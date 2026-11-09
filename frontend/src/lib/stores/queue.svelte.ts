/**
 * My matchmaking state, kept live: searching, paused or not, and my current match. The shell starts
 * it, pages read it, and its actions are the only way the app joins or leaves a queue.
 *
 *     onMount(() => queue.start());
 *     const result = await queue.join(queue_id);
 *
 * `phase` describes only the search. The current match is a separate fact, because a search and an
 * unfinished match can coexist, and `match_found` only means "no ticket, and some unfinished
 * match exists". New matches are detected from the match id, never from the status.
 */
import { untrack } from 'svelte';
import {
	api as appApi,
	type ApiClient,
	type MatchmakingStatusOut,
	type QueueRefOut,
	type TicketOut
} from '#lib/api/client.ts';
import { messages } from '#lib/api/messages.ts';
import { run, type ApiResult } from '#lib/api/result.ts';
import { clock } from '#lib/live/clock.svelte.ts';
import { browserEnv, type LiveEnv } from '#lib/live/env.ts';
import { live as appLive } from '#lib/live/index.ts';
import { createLoop } from '#lib/live/loop.ts';
import type { LiveSource } from '#lib/live/source.ts';

export type QueuePhase = 'unknown' | 'idle' | 'searching' | 'paused';

export type QueueEvents = {
	/** A match newer than any this tab has seen. `queue` is the search the matchmaker ended. */
	matched: { matchId: number; queue: QueueRefOut | null; duringLeave: boolean };
	/** The current match changed, in any direction, including to none. */
	'match-changed': { from: number | null; to: number | null };
	paused: { queue: QueueRefOut };
	/** The search ended without a new match, and not by this tab's `leave()`. */
	stopped: { queue: QueueRefOut };
};

/** A new match this tab saw appear, until the user opens it. */
export type FoundMatch = { matchId: number; queue: QueueRefOut | null };

export type QueueDeps = { api?: ApiClient; env?: LiveEnv; live?: LiveSource };

/** The wait between requests, in ms (contract §1.11). */
export const CADENCE = {
	heartbeat: 2000,
	heartbeatBackoff: [2000, 4000, 8000, 10_000],
	status: 5000,
	statusBackoff: [5000, 10_000, 30_000],
	/** While push is connected, events say when to fetch, so polls are only a safety net. */
	pushHeartbeat: 10_000,
	pushStatus: 30_000
} as const;

/** Consecutive background failures before the UI says "Reconnecting…". */
const RETRYING_AFTER = 2;

/** On a re-sync, a timer this far ahead of the server keeps counting instead of stepping back. */
const TIMER_SLACK_S = 2;

const backoff = (steps: readonly number[], failures: number) =>
	steps[Math.min(failures, steps.length) - 1];

export function phaseOf(status: MatchmakingStatusOut | null): QueuePhase {
	if (!status) return 'unknown';
	if (!status.ticket) return 'idle';
	return status.ticket.is_active ? 'searching' : 'paused';
}

/** What an action answers when another one is still running: callers ignore `aborted`. */
const ignored = (): ApiResult<never> => ({
	ok: false,
	problem: { status: 0, code: 'aborted', detail: messages.aborted, fields: {}, form: [] }
});

type Listener<E extends keyof QueueEvents> = (payload: QueueEvents[E]) => void;

export class QueueStore {
	/** The last applied server response; `null` until the first one. */
	status = $state.raw<MatchmakingStatusOut | null>(null);
	busy = $state<null | 'join' | 'leave' | 'resume'>(null);
	/** `retrying` after 2 background failures in a row, until one succeeds. */
	connection = $state<'ok' | 'retrying'>('ok');
	found = $state.raw<FoundMatch | null>(null);

	#api: ApiClient;
	#env: LiveEnv;
	#live: LiveSource;
	#loop = createLoop({ run: (signal) => this.#poll(signal), delay: (n) => this.#delay(n) });
	#stop: (() => void) | null = null;
	#listeners: Record<keyof QueueEvents, Listener<never>[]> = {
		matched: [],
		'match-changed': [],
		paused: [],
		stopped: []
	};

	/** Goes up when a mutation starts, when it ends, and on reset: a poll that saw it change is stale. */
	#epoch = 0;
	#failures = 0;
	/** Whether the first response, which only records the state, has been applied. */
	#seeded = false;
	#maxSeenMatchId = 0;
	/** The timer's base: the server's wait at `at`, a `performance.now()` time. */
	#wait = $state.raw<{ queuedAt: string; seconds: number; at: number } | null>(null);

	constructor({ api = appApi, env = browserEnv, live = appLive }: QueueDeps = {}) {
		this.#api = api;
		this.#env = env;
		this.#live = live;
	}

	get phase(): QueuePhase {
		return phaseOf(this.status);
	}

	get ticket(): TicketOut | null {
		return this.status?.ticket ?? null;
	}

	/** My newest unfinished match, whether or not I'm searching. */
	get currentMatchId(): number | null {
		return this.status?.current_match_id ?? null;
	}

	get foundMatchId(): number | null {
		return this.found?.matchId ?? null;
	}

	/** Whole seconds of the current wait, counted on from the server's figure. */
	get waitedSeconds(): number | null {
		const wait = this.#wait;
		if (!wait || !this.status?.ticket) return null;
		return wait.seconds + Math.max(0, Math.floor((clock.now - wait.at) / 1000));
	}

	/** Starts searching in a queue, or switches to it. */
	join(queueId: number): Promise<ApiResult<MatchmakingStatusOut>> {
		return this.#put('join', queueId);
	}

	/** Resumes a paused search. The wait starts again. */
	resume(): Promise<ApiResult<MatchmakingStatusOut>> {
		const queueId = this.ticket?.queue.id;
		return queueId === undefined ? Promise.resolve(ignored()) : this.#put('resume', queueId);
	}

	/**
	 * Stops searching. `newMatchId` is set when the answer revealed a new match: the matchmaker
	 * matched me just before. It doesn't fire `stopped`: the caller says "Search stopped" itself.
	 */
	async leave(): Promise<ApiResult<{ newMatchId: number | null }>> {
		if (this.busy) return ignored();
		const outcome = await this.#mutate('leave', () =>
			run(this.#api.DELETE('/api/v1/matchmaking/ticket'))
		);
		if (!outcome.result.ok) return outcome.result;
		return { ok: true, data: { newMatchId: outcome.newMatchId } };
	}

	/** Asks the server now. */
	refresh() {
		this.#loop.poke();
	}

	/** The room for `matchId` was opened: it is no longer news. */
	acknowledge(matchId: number) {
		if (this.found?.matchId === matchId) this.found = null;
	}

	on<E extends keyof QueueEvents>(event: E, fn: Listener<E>): () => void {
		const added = fn as Listener<never>;
		this.#listeners[event] = [...this.#listeners[event], added];
		return () => {
			this.#listeners[event] = this.#listeners[event].filter((other) => other !== added);
		};
	}

	/**
	 * Starts the loop and returns what stops it. Call it from `onMount`, never from `$effect`: it
	 * reads state to pick a request, and an effect tracking that would restart the loop, with a
	 * request, on every response. The body runs untracked anyway.
	 */
	start(): () => void {
		return untrack(() => {
			if (this.#stop) return this.#stop;
			const offs = [
				this.#env.onWake(() => this.#loop.poke()),
				this.#env.onHide(() => this.#loop.reschedule()),
				this.#live.subscribe((event) => {
					if (event.type === 'matchmaking.changed') this.#loop.poke();
				}),
				// Events may have been missed while connecting, and `off` returns to polling at once
				this.#live.onStateChange((state) => {
					if (state !== 'connecting') this.#loop.poke();
				})
			];
			const stop = () => {
				if (this.#stop !== stop) return;
				this.#stop = null;
				offs.forEach((off) => off());
				this.#loop.stop();
			};
			this.#stop = stop;
			this.#loop.start();
			return stop;
		});
	}

	/** Stops the loop until the next `start()` and forgets everything, for sign-out. */
	reset() {
		this.#stop?.();
		this.#epoch++;
		this.#failures = 0;
		this.#seeded = false;
		this.#maxSeenMatchId = 0;
		this.#wait = null;
		this.status = null;
		this.busy = null;
		this.connection = 'ok';
		this.found = null;
	}

	async #put(kind: 'join' | 'resume', queue_id: number) {
		if (this.busy) return ignored();
		const { result } = await this.#mutate(kind, () =>
			run(this.#api.PUT('/api/v1/matchmaking/ticket', { body: { queue_id } }))
		);
		return result;
	}

	/** Runs a mutation, applies its answer, and wakes the loop so its cadence follows. */
	async #mutate(
		kind: 'join' | 'leave' | 'resume',
		request: () => Promise<ApiResult<MatchmakingStatusOut>>
	) {
		this.busy = kind;
		const epoch = ++this.#epoch;
		let newMatchId: number | null = null;
		try {
			const result = await request();
			if (result.ok && epoch === this.#epoch) {
				newMatchId = this.#apply(result.data, { fromLeave: kind === 'leave' });
			}
			return { result, newMatchId };
		} finally {
			// Unless a reset came first: it has cleared everything already
			if (epoch === this.#epoch) {
				this.#epoch++;
				this.busy = null;
				this.#loop.poke();
			}
		}
	}

	/** Heartbeats keep a search alive, unless push does that. */
	#heartbeats() {
		return (
			this.phase === 'searching' &&
			!(this.#live.state === 'open' && this.#live.carriesKeepAlive)
		);
	}

	async #poll(signal: AbortSignal): Promise<boolean> {
		const epoch = this.#epoch;
		const result = this.#heartbeats()
			? await run(this.#api.POST('/api/v1/matchmaking/heartbeat', { signal }))
			: await run(this.#api.GET('/api/v1/matchmaking/status', { signal }));
		if (epoch !== this.#epoch) return true; // a mutation or a reset overtook it

		if (!result.ok) {
			if (result.problem.code === 'aborted') return false;
			this.#failures++;
			if (this.#failures >= RETRYING_AFTER) this.connection = 'retrying';
			return false;
		}
		this.#failures = 0;
		this.connection = 'ok';
		// A mutation in flight answers for itself
		if (!this.busy) this.#apply(result.data);
		return true;
	}

	#delay(failures: number): number | null {
		if (!this.#env.online()) return null;
		const pushing = this.#live.state === 'open';
		if (this.#heartbeats()) {
			if (failures > 0) return backoff(CADENCE.heartbeatBackoff, failures);
			return pushing ? CADENCE.pushHeartbeat : CADENCE.heartbeat;
		}
		// Only a heartbeat must go on in a hidden tab: it keeps the search alive
		if (!this.#env.visible()) return null;
		if (failures > 0) return backoff(CADENCE.statusBackoff, failures);
		return pushing ? CADENCE.pushStatus : CADENCE.status;
	}

	/**
	 * Applies a server answer and publishes what changed since the previous one. The first answer
	 * only records the state: booting or signing in never announces what already existed.
	 * Returns the id of a match this answer revealed, if any.
	 */
	#apply(next: MatchmakingStatusOut, { fromLeave = false } = {}): number | null {
		const previous = this.status;
		this.#syncWait(next.ticket, performance.now());
		this.status = next;

		const to = next.current_match_id;
		if (!this.#seeded) {
			this.#seeded = true;
			this.#maxSeenMatchId = to ?? 0;
			return null;
		}

		// Match ids only grow, and the newest unfinished match is always the current one, so a
		// bigger id is a new match, and a smaller one is an older match that is current again
		let newMatchId: number | null = null;
		if (to !== null && to > this.#maxSeenMatchId) {
			this.#maxSeenMatchId = newMatchId = to;
			this.found = { matchId: to, queue: previous?.ticket?.queue ?? null };
		} else if (this.found && this.found.matchId !== to) {
			this.found = null;
		}

		const from = previous?.current_match_id ?? null;
		const before = phaseOf(previous);
		const after = phaseOf(next);
		if (newMatchId !== null) {
			this.#emit('matched', {
				matchId: newMatchId,
				queue: previous?.ticket?.queue ?? null,
				duringLeave: fromLeave
			});
		}
		if (from !== to) this.#emit('match-changed', { from, to });
		if (before === 'searching' && after === 'paused' && next.ticket) {
			this.#emit('paused', { queue: next.ticket.queue });
		}
		if (previous?.ticket && after === 'idle' && newMatchId === null && !fromLeave) {
			this.#emit('stopped', { queue: previous.ticket.queue });
		}
		return newMatchId;
	}

	/**
	 * The timer counts on from the server's `waited_seconds`, so the client's clock never matters.
	 * A re-sync of the same wait never steps it back by a second or two; a new wait resets it.
	 */
	#syncWait(ticket: TicketOut | null, now: number) {
		if (!ticket) {
			this.#wait = null;
			return;
		}
		const current = this.#wait;
		if (current?.queuedAt === ticket.queued_at) {
			const shown = current.seconds + Math.floor((now - current.at) / 1000);
			const ahead = shown - ticket.waited_seconds;
			if (ahead >= 0 && ahead <= TIMER_SLACK_S) return;
		}
		this.#wait = { queuedAt: ticket.queued_at, seconds: ticket.waited_seconds, at: now };
	}

	#emit<E extends keyof QueueEvents>(event: E, payload: QueueEvents[E]) {
		for (const fn of this.#listeners[event]) (fn as Listener<E>)(payload);
	}
}

/** The app's queue store. Specs build their own with fakes. */
export const queue = new QueueStore();
