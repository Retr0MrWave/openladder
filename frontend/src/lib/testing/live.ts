/**
 * Fakes for the browser seams of the live stores and the session, for specs:
 *
 *     const env = fakeEnv();
 *     const store = new QueueStore({ env, live: fakeSource() });
 *     env.hide();
 *
 * Time isn't faked here: specs use `vi.useFakeTimers()`, which also fakes `performance.now()`.
 */
import type { LiveEnv } from '#lib/live/env.ts';
import type { LiveEvent, LiveSource, LiveState } from '#lib/live/source.ts';
import type { SessionChannel, SessionMessage } from '#lib/stores/session.svelte.ts';

function listeners<T extends unknown[] = []>() {
	const set = new Set<(...args: T) => void>();
	return {
		add(fn: (...args: T) => void) {
			set.add(fn);
			return () => void set.delete(fn);
		},
		emit: (...args: T) => [...set].forEach((fn) => fn(...args)),
		get size() {
			return set.size;
		}
	};
}

/** A page that starts visible and online, and changes only when told to. */
export function fakeEnv() {
	let visible = true;
	let online = true;
	const wake = listeners();
	const hide = listeners();

	return {
		visible: () => visible,
		online: () => online,
		onWake: wake.add,
		onHide: hide.add,
		hide() {
			visible = false;
			hide.emit();
		},
		show() {
			visible = true;
			wake.emit();
		},
		focus: () => wake.emit(),
		goOffline() {
			online = false;
		},
		goOnline() {
			online = true;
			wake.emit();
		},
		/** How many listeners are attached, to check that everything was cleaned up. */
		get listeners() {
			return wake.size + hide.size;
		}
	} satisfies LiveEnv & Record<string, unknown>;
}

export type FakeEnv = ReturnType<typeof fakeEnv>;

/** A push source that starts `off`; `open()`, `close()` and `emit()` drive it. */
export function fakeSource({ carriesKeepAlive = false } = {}) {
	let state: LiveState = 'off';
	const events = listeners<[LiveEvent]>();
	const states = listeners<[LiveState]>();

	const setState = (next: LiveState) => {
		state = next;
		states.emit(next);
	};

	return {
		get state() {
			return state;
		},
		carriesKeepAlive,
		subscribe: events.add,
		onStateChange: states.add,
		open: () => setState('open'),
		close: () => setState('off'),
		emit: (event: LiveEvent) => events.emit(event),
		get listeners() {
			return events.size + states.size;
		}
	} satisfies LiveSource & Record<string, unknown>;
}

export type FakeSource = ReturnType<typeof fakeSource>;

/** A cross-tab channel that records what was posted; `deliver()` plays a message from another tab. */
export function fakeChannel() {
	const posted: SessionMessage[] = [];
	const received = listeners<[SessionMessage]>();
	return {
		post: (message: SessionMessage) => void posted.push(message),
		listen: received.add,
		deliver: (message: SessionMessage) => received.emit(message),
		posted
	} satisfies SessionChannel & Record<string, unknown>;
}
