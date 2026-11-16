/**
 * One match, kept live while its room is on screen. `MatchRoomView` creates one per match id:
 *
 *     const room = new MatchRoom({ initial: untrack(() => initial), me: user.id });
 *     onMount(() => room.start());
 *     const result = await room.confirm();
 *
 * It polls the match every 2 s while the page is visible and online, until the match concludes or
 * disappears. Its actions answer with the new match, which replaces `match` whole, and a poll
 * never overwrites a mutation's answer. When the match moved on under an action (a 409), the room
 * fetches it again first, then explains in `notice` what changed.
 */
import { untrack } from 'svelte';
import { invalidate } from '$app/navigation';
import { api as appApi, type ApiClient, type MatchOut, type TeamScoreIn } from '#lib/api/client.ts';
import { messages } from '#lib/api/messages.ts';
import { run, type ApiProblem, type ApiResult } from '#lib/api/result.ts';
import { browserEnv, type LiveEnv } from '#lib/live/env.ts';
import { live as appLive } from '#lib/live/index.ts';
import { createLoop } from '#lib/live/loop.ts';
import type { LiveSource } from '#lib/live/source.ts';
import { queue as appQueue } from '#lib/stores/queue.svelte.ts';
import { conflictNotice, type Notice, type RoomAction } from './changes.ts';

/** The wait between polls, in ms. */
export const ROOM_CADENCE = {
	poll: 2000,
	backoff: [2000, 4000, 8000, 10_000],
	/** While push is connected, events say when to fetch, so polls are only a safety net. */
	push: 30_000
} as const;

/** Consecutive poll failures before the room says "Reconnecting…". */
const RETRYING_AFTER = 2;

/** What produced a new version of the match: a poll, the viewer's action, or a refetch after a conflict. */
export type RoomCause = RoomAction | 'poll' | 'refetch';

export type RoomNotice = Notice & {
	/** New for every notice, so the same text shown again still draws the eye. */
	id: number;
};

export type ChangeListener = (prev: MatchOut, next: MatchOut, cause: RoomCause) => void;

export type MatchRoomOptions = {
	initial: MatchOut;
	/** The viewer's user id. */
	me: number;
	api?: ApiClient;
	env?: LiveEnv;
	live?: LiveSource;
	/** Asked to refresh when the match concludes. Default: the app's queue store. */
	queue?: { refresh(): void };
	/** Re-runs the current page's loads when the match concludes. Default: `invalidate('app:data')`. */
	refresh?: () => void;
};

/** What an action answers when it can't run now: callers ignore `aborted`. */
const ignored = (): ApiResult<never> => ({
	ok: false,
	problem: { status: 0, code: 'aborted', detail: messages.aborted, fields: {}, form: [] }
});

const backoff = (failures: number) =>
	ROOM_CADENCE.backoff[Math.min(failures, ROOM_CADENCE.backoff.length) - 1];

const same = (a: MatchOut, b: MatchOut) => JSON.stringify(a) === JSON.stringify(b);

export class MatchRoom {
	/** The last applied version of the match. */
	match: MatchOut;
	busy = $state<RoomAction | null>(null);
	/** The last conflict or remote change worth explaining, until the next action. */
	notice = $state.raw<RoomNotice | null>(null);
	/** `retrying` after 2 poll failures in a row, until one succeeds. */
	connection = $state<'ok' | 'retrying'>('ok');
	/** The match has disappeared: deleted, or not mine any more. */
	gone = $state(false);

	#me: number;
	#api: ApiClient;
	#env: LiveEnv;
	#live: LiveSource;
	#queue: { refresh(): void };
	#refresh: () => void;
	#loop = createLoop({ run: (signal) => this.#poll(signal), delay: (n) => this.#delay(n) });
	#stop: (() => void) | null = null;
	#listeners: ChangeListener[] = [];

	/** Goes up when an action starts and when it ends: a poll that saw it change is stale. */
	#epoch = 0;
	#failures = 0;
	/** The seed has just been loaded, so the first run waits a full interval instead of asking. */
	#fresh = true;
	#noticeId = 0;

	constructor({
		initial,
		me,
		api = appApi,
		env = browserEnv,
		live = appLive,
		queue = appQueue,
		refresh = () => void invalidate('app:data')
	}: MatchRoomOptions) {
		this.match = $state.raw(initial);
		this.#me = me;
		this.#api = api;
		this.#env = env;
		this.#live = live;
		this.#queue = queue;
		this.#refresh = refresh;
	}

	/** The result on screen, as confirm and reject send it; `null` until every team has a score. */
	get result(): TeamScoreIn[] | null {
		const { teams } = this.match;
		if (teams.some((team) => team.score === null)) return null;
		return teams.map((team) => ({ team_index: team.index, score: team.score as number }));
	}

	/** Nothing will change any more, so there is nothing to poll. */
	get settled(): boolean {
		return this.gone || this.match.status === 'concluded';
	}

	rename(name: string): Promise<ApiResult<MatchOut>> {
		return this.#mutate('rename', () =>
			run(
				this.#api.PUT('/api/v1/matches/{match_id}/team-name', {
					...this.#path,
					body: { name }
				})
			)
		);
	}

	/** Reports every team's score, which counts as my confirmation. */
	report(scores: TeamScoreIn[]): Promise<ApiResult<MatchOut>> {
		return this.#mutate(
			'report',
			() =>
				run(
					this.#api.POST('/api/v1/matches/{match_id}/scores', {
						...this.#path,
						body: { scores }
					})
				),
			scores
		);
	}

	/** Confirms the result on screen. If it has changed meanwhile, nothing is confirmed. */
	confirm(): Promise<ApiResult<MatchOut>> {
		const scores = this.result;
		if (!scores) return Promise.resolve(ignored());
		return this.#mutate(
			'confirm',
			() =>
				run(
					this.#api.POST('/api/v1/matches/{match_id}/scores/confirm', {
						...this.#path,
						body: { scores }
					})
				),
			scores
		);
	}

	/**
	 * Clears the result for everyone, if it is still `seen`: by default the one on screen, or the
	 * one a confirmation dialog quoted.
	 */
	reject(seen: TeamScoreIn[] | null = this.result): Promise<ApiResult<MatchOut>> {
		if (!seen) return Promise.resolve(ignored());
		// A 409 then quotes the change from `seen`, even if a poll has shown it meanwhile
		return this.#mutate(
			'reject',
			() =>
				run(
					this.#api.POST('/api/v1/matches/{match_id}/scores/reject', {
						...this.#path,
						body: { scores: seen }
					})
				),
			seen
		);
	}

	/** Shows a notice of the view's own, such as a report that overtook the draft. */
	say(notice: Notice | null) {
		this.notice = notice && { ...notice, id: ++this.#noticeId };
	}

	/** Every applied change, with what caused it. A version equal to the last one isn't a change. */
	onChange(fn: ChangeListener): () => void {
		this.#listeners = [...this.#listeners, fn];
		return () => {
			this.#listeners = this.#listeners.filter((other) => other !== fn);
		};
	}

	/**
	 * Starts polling and returns what stops it. Call it from `onMount`, never from `$effect`: it
	 * reads state to pick a cadence, and an effect tracking that would restart the loop, with a
	 * request, on every answer. The body runs untracked anyway.
	 */
	start(): () => void {
		return untrack(() => {
			if (this.#stop) return this.#stop;
			const poke = () => {
				if (this.settled) return;
				this.#fresh = false;
				this.#loop.poke();
			};
			const offs = [
				this.#env.onWake(poke),
				this.#env.onHide(() => this.#loop.reschedule()),
				this.#live.subscribe((event) => {
					if (event.type === 'match.changed' && event.match_id === this.match.id) poke();
				}),
				// Events may have been missed while connecting, and `off` returns to polling at once
				this.#live.onStateChange((state) => {
					if (state !== 'connecting') poke();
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

	get #path() {
		return { params: { path: { match_id: this.match.id } } };
	}

	async #mutate(
		action: RoomAction,
		request: () => Promise<ApiResult<MatchOut>>,
		sent?: TeamScoreIn[]
	): Promise<ApiResult<MatchOut>> {
		if (this.busy || this.gone) return ignored();
		this.busy = action;
		this.notice = null;
		this.#epoch++;
		const before = this.match;
		try {
			const result = await request();
			if (result.ok) this.#apply(result.data, action);
			else await this.#recover(action, result.problem, before, sent);
			return result;
		} finally {
			this.#epoch++;
			this.busy = null;
			// The answer may change the cadence: a concluded match parks the loop
			this.#loop.reschedule();
		}
	}

	/** After a failed action: a 409 means the match moved on, so fetch it and say what changed. */
	async #recover(
		action: RoomAction,
		problem: ApiProblem,
		before: MatchOut,
		sent?: TeamScoreIn[]
	) {
		if (problem.status === 404) {
			this.gone = true;
			return;
		}
		// A score action that doesn't fit the teams can only come from a stale page
		const stale = problem.code === 'validation_error' && action !== 'rename';
		if (problem.status !== 409 && !stale) return;

		const after = await this.#refetch();
		if (this.gone) return;
		this.say(
			conflictNotice(action, problem.code, {
				before,
				after: after ?? before,
				sent,
				me: this.#me
			})
		);
	}

	async #refetch(): Promise<MatchOut | null> {
		const result = await run(this.#api.GET('/api/v1/matches/{match_id}', this.#path));
		if (result.ok) {
			this.#apply(result.data, 'refetch');
			return result.data;
		}
		if (result.problem.status === 404) this.gone = true;
		return null;
	}

	async #poll(signal: AbortSignal): Promise<boolean> {
		if (this.#fresh) {
			this.#fresh = false;
			return true;
		}
		if (this.settled) return true;

		const epoch = this.#epoch;
		const result = await run(
			this.#api.GET('/api/v1/matches/{match_id}', { ...this.#path, signal })
		);
		if (epoch !== this.#epoch || this.busy) return true; // an action overtook it

		if (!result.ok) {
			if (result.problem.code === 'aborted') return false;
			if (result.problem.status === 404) {
				this.gone = true;
				return true;
			}
			this.#failures++;
			if (this.#failures >= RETRYING_AFTER) this.connection = 'retrying';
			return false;
		}
		this.#failures = 0;
		this.connection = 'ok';
		this.#apply(result.data, 'poll');
		return true;
	}

	#delay(failures: number): number | null {
		if (this.settled || !this.#env.online() || !this.#env.visible()) return null;
		if (failures > 0) return backoff(failures);
		return this.#live.state === 'open' ? ROOM_CADENCE.push : ROOM_CADENCE.poll;
	}

	#apply(next: MatchOut, cause: RoomCause) {
		const prev = this.match;
		if (same(prev, next)) return;
		this.match = next;
		// A notice explains the state it was given in; news from elsewhere replaces it
		if (cause === 'poll' && prev.status !== next.status) this.notice = null;
		for (const fn of this.#listeners) fn(prev, next, cause);
		if (prev.status !== 'concluded' && next.status === 'concluded') {
			this.#queue.refresh();
			this.#refresh();
		}
	}
}
