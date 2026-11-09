import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { fakeEnv, flush } from '#lib/testing/live.ts';
import { holdWakeLock, type WakeLockApi } from './wake-lock.svelte.ts';

type Sentinel = Awaited<ReturnType<WakeLockApi['request']>>;

/** A screen wake lock that grants every request, and whose locks the "browser" can drop. */
function fakeWakeLock() {
	const locks: { released: boolean; drop(): void }[] = [];

	function grant(): Sentinel {
		const events = new EventTarget();
		const lock = {
			released: false,
			drop() {
				if (lock.released) return;
				lock.released = true;
				events.dispatchEvent(new Event('release'));
			}
		};
		locks.push(lock);
		return {
			release: vi.fn(async () => lock.drop()),
			addEventListener: events.addEventListener.bind(events)
		} as Sentinel;
	}

	return {
		request: vi.fn<WakeLockApi['request']>(async () => grant()),
		/** How many locks are held right now. */
		get held() {
			return locks.filter((lock) => !lock.released).length;
		},
		/** The browser drops every lock, as it does when the page hides. */
		dropAll: () => locks.forEach((lock) => lock.drop())
	};
}

const stops: (() => void)[] = [];

function hold(initially: boolean) {
	const wanted = $state({ value: initially });
	const wakeLock = fakeWakeLock();
	const env = fakeEnv();
	const stop = holdWakeLock(() => wanted.value, { wakeLock, env });
	stops.push(stop);
	/** Changes the condition, and lets the lock follow it. */
	const set = async (value: boolean) => {
		wanted.value = value;
		flushSync();
		await flush();
	};
	return { wakeLock, env, set, stop };
}

afterEach(() => {
	for (const stop of stops.splice(0)) stop();
});

describe('holdWakeLock', () => {
	it('keeps the screen on while the condition holds', async () => {
		const { wakeLock, set } = hold(false);
		await flush();
		expect(wakeLock.request).not.toHaveBeenCalled();

		await set(true);
		expect(wakeLock.request).toHaveBeenCalledWith('screen');
		expect(wakeLock.held).toBe(1);

		await set(false);
		expect(wakeLock.held).toBe(0);
	});

	it('asks again when the page shows, after the browser dropped the lock', async () => {
		const { wakeLock, env } = hold(true);
		await flush();
		expect(wakeLock.held).toBe(1);

		env.hide();
		wakeLock.dropAll();
		await flush();
		expect(wakeLock.held).toBe(0);

		env.show();
		await flush();
		expect(wakeLock.held).toBe(1);
		expect(wakeLock.request).toHaveBeenCalledTimes(2);
	});

	it("doesn't ask while the page is hidden", async () => {
		const wanted = $state({ value: false });
		const wakeLock = fakeWakeLock();
		const env = fakeEnv();
		env.hide();
		stops.push(holdWakeLock(() => wanted.value, { wakeLock, env }));

		wanted.value = true;
		flushSync();
		await flush();
		expect(wakeLock.request).not.toHaveBeenCalled();

		env.show();
		await flush();
		expect(wakeLock.held).toBe(1);
	});

	it('gives back a lock granted after the condition ended', async () => {
		const wanted = $state({ value: true });
		const wakeLock = fakeWakeLock();
		let grant!: () => void;
		const request = wakeLock.request;
		wakeLock.request = vi.fn(
			(type: 'screen') => new Promise<Sentinel>((done) => (grant = () => done(request(type))))
		);
		stops.push(holdWakeLock(() => wanted.value, { wakeLock, env: fakeEnv() }));
		flushSync();

		wanted.value = false;
		flushSync();
		grant();
		await flush();
		expect(wakeLock.held).toBe(0);
	});

	it('keeps the search going when the browser refuses', async () => {
		const wakeLock = {
			request: vi.fn(() => Promise.reject(new DOMException('No', 'NotAllowedError')))
		};
		const env = fakeEnv();
		stops.push(holdWakeLock(() => true, { wakeLock, env }));
		await flush();
		expect(wakeLock.request).toHaveBeenCalledTimes(1);

		// It tries again on the next wake
		env.focus();
		await flush();
		expect(wakeLock.request).toHaveBeenCalledTimes(2);
	});

	it('lets go for good when stopped', async () => {
		const { wakeLock, env, stop } = hold(true);
		await flush();
		stop();
		await flush();
		expect(wakeLock.held).toBe(0);
		expect(env.listeners).toBe(0);

		env.show();
		await flush();
		expect(wakeLock.request).toHaveBeenCalledTimes(1);
	});

	it('does nothing where the browser has no wake lock', async () => {
		const env = fakeEnv();
		const stop = holdWakeLock(() => true, { wakeLock: null, env });
		expect(env.listeners).toBe(0);
		stop();
	});
});
