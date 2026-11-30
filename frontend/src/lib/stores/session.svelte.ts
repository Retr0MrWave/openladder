/**
 * Who is signed in. The guards ask `ensure()`, the auth pages report `signedIn()`, and any 401
 * calls `expire()`, which resets every store and sends the user to the login page.
 *
 * (app) components read the user from `data.user`, which the guard returns, never from here: it
 * stays the same until the layout unmounts, while this clears as soon as the session ends.
 */
import { goto } from '$app/navigation';
import { page } from '$app/state';
import { api as appApi, type ApiClient, type CurrentUserOut } from '#lib/api/client.ts';
import { run, type ApiProblem, type ApiResult } from '#lib/api/result.ts';
import { onUnauthorized } from '#lib/api/transport.ts';
import { loginHref } from '#lib/nav.ts';

export type SessionStatus = 'unknown' | 'authenticated' | 'anonymous';

/** What tabs tell each other: who is signed in now (`null`: nobody). */
export type SessionMessage = { userId: number | null };

/** The cross-tab channel, reduced to what the session uses; specs pass `fakeChannel()`. */
export interface SessionChannel {
	post(message: SessionMessage): void;
	listen(fn: (message: SessionMessage) => void): () => void;
}

export interface SessionDeps {
	api?: ApiClient;
	/** Default: none, so a session built in a spec never reaches other tabs. */
	channel?: SessionChannel | null;
	reload?: () => void;
}

/** A `BroadcastChannel` between this app's tabs, or `null` where the browser has none. */
export function browserChannel(name: string): SessionChannel | null {
	if (typeof BroadcastChannel === 'undefined') return null;
	const channel = new BroadcastChannel(name);
	return {
		post: (message) => channel.postMessage(message),
		listen(fn) {
			const handler = (event: MessageEvent<SessionMessage>) => fn(event.data);
			channel.addEventListener('message', handler);
			return () => channel.removeEventListener('message', handler);
		}
	};
}

export class Session {
	user = $state.raw<CurrentUserOut | null>(null);
	status = $state<SessionStatus>('unknown');

	#api: ApiClient;
	#channel: SessionChannel | null;
	#reload: () => void;
	#asking: Promise<CurrentUserOut | null> | null = null;
	#resets: (() => void)[] = [];
	/** Goes up whenever the user changes, so an answer to an older question is ignored. */
	#generation = 0;

	constructor({
		api = appApi,
		channel = null,
		reload = () => location.reload()
	}: SessionDeps = {}) {
		this.#api = api;
		this.#channel = channel;
		this.#reload = reload;
		// Another tab's stores and cached pages would belong to someone else
		channel?.listen(({ userId }) => {
			if (userId !== (this.user?.id ?? null)) this.#reload();
		});
	}

	/**
	 * The signed-in user, or `null` for nobody. Only a signed-in user is remembered; otherwise it
	 * asks `GET /me`, once however many callers are waiting, so a session started elsewhere (the
	 * admin login, another tab) is noticed. It rejects with the problem when the server can't say,
	 * which must never look like "signed out".
	 */
	ensure(): Promise<CurrentUserOut | null> {
		if (this.status === 'authenticated' && this.user) return Promise.resolve(this.user);
		return (this.#asking ??= this.#askServer().finally(() => (this.#asking = null)));
	}

	/** After login or registration. Switching from another user resets every store. */
	signedIn(user: CurrentUserOut) {
		if (this.user && this.user.id !== user.id) this.#runResets();
		this.#generation++;
		this.user = user;
		this.status = 'authenticated';
		this.#channel?.post({ userId: user.id });
	}

	/** Signs out on the server, then here. On failure the user stays signed in. */
	async logout(): Promise<ApiResult<undefined>> {
		const result = await run(this.#api.POST('/api/v1/auth/logout'));
		if (result.ok) this.signedOut();
		return result as ApiResult<undefined>;
	}

	signedOut() {
		this.#clear();
		this.#channel?.post({ userId: null });
	}

	/**
	 * The server said the session is gone (any 401). Acts once, while signed in: it resets the
	 * stores and goes to the login page, which comes back here afterwards.
	 */
	expire() {
		if (this.status !== 'authenticated') return;
		this.#clear();
		void goto(loginHref(page.url, 'expired'), { replace: true });
	}

	/** Runs `fn` whenever the session ends or changes user. */
	onReset(fn: () => void): () => void {
		this.#resets = [...this.#resets, fn];
		return () => void (this.#resets = this.#resets.filter((other) => other !== fn));
	}

	async #askServer(): Promise<CurrentUserOut | null> {
		const generation = this.#generation;
		const result = await run(this.#api.GET('/api/v1/me'));
		// Signed in or out meanwhile: that is newer than this answer
		if (generation !== this.#generation) return this.user;

		if (result.ok) {
			this.user = result.data;
			this.status = 'authenticated';
			return result.data;
		}
		if (result.problem.status === 401) {
			this.user = null;
			this.status = 'anonymous';
			return null;
		}
		throw result.problem satisfies ApiProblem;
	}

	#clear() {
		this.#generation++;
		this.user = null;
		this.status = 'anonymous';
		this.#runResets();
	}

	#runResets() {
		for (const fn of this.#resets) fn();
	}
}

/**
 * The app's session: the only instance that talks to other tabs and can reload the page. Specs run
 * in iframes of one origin, so a real channel there would let one spec file reload another.
 */
export const session = new Session({
	channel: import.meta.env.MODE === 'test' ? null : browserChannel('openladder-session')
});

onUnauthorized(() => session.expire());
