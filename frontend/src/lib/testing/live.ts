/**
 * Fakes for the browser seams of the live stores and the session, for specs:
 *
 *     vi.useFakeTimers();
 *     const env = fakeEnv();
 *     const store = new QueueStore({ env, live: fakeSource() });
 *     store.start();
 *     env.hide();
 *     await advance(10_000);
 *
 * Time is faked by `vi.useFakeTimers()`, which also fakes `performance.now()`. `advance()` moves
 * it on while letting each request finish: reading a body takes real turns of the event loop,
 * which fake timers don't drive.
 */
import { vi } from 'vitest';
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

/** One real macrotask. `MessageChannel` isn't faked, unlike `setTimeout`. */
function macrotask(): Promise<void> {
	return new Promise((resolve) => {
		const channel = new MessageChannel();
		channel.port1.onmessage = () => {
			channel.port1.close();
			resolve();
		};
		channel.port2.postMessage(null);
	});
}

/**
 * Lets requests in flight reach the fake server and their answers come back, without moving fake
 * time on. It works with real timers too.
 */
export async function flush(): Promise<void> {
	for (let i = 0; i < 10; i++) {
		await macrotask();
		if (vi.isFakeTimers()) await vi.advanceTimersByTimeAsync(0);
	}
}

/** Moves fake time on by `ms` in small steps, answering requests at each step, as a real page would. */
export async function advance(ms: number, step = 250): Promise<void> {
	await flush();
	for (let done = 0; done < ms; done += step) {
		await vi.advanceTimersByTimeAsync(Math.min(step, ms - done));
		await flush();
	}
}
