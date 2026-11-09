import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { browserEnv, WAKE_DEDUPE_MS } from './env.ts';

let visibility: DocumentVisibilityState = 'visible';
const offs: (() => void)[] = [];

function setVisibility(state: DocumentVisibilityState) {
	visibility = state;
	document.dispatchEvent(new Event('visibilitychange'));
}

function onWake() {
	const fn = vi.fn();
	offs.push(browserEnv.onWake(fn));
	return fn;
}

beforeEach(() => {
	vi.useFakeTimers();
	visibility = 'visible';
	Object.defineProperty(document, 'visibilityState', {
		configurable: true,
		get: () => visibility
	});
});
afterEach(() => {
	for (const off of offs.splice(0)) off();
	// Back to the prototype's getter
	Reflect.deleteProperty(document, 'visibilityState');
	vi.useRealTimers();
});

describe('browserEnv', () => {
	it('wakes once when the tab shows and the window gets focus together', async () => {
		const woke = onWake();
		setVisibility('hidden');
		setVisibility('visible');
		window.dispatchEvent(new Event('focus'));
		expect(woke).toHaveBeenCalledOnce();

		await vi.advanceTimersByTimeAsync(WAKE_DEDUPE_MS);
		window.dispatchEvent(new Event('focus'));
		expect(woke).toHaveBeenCalledTimes(2);
	});

	// A wake while still offline may have failed and parked a loop: only `online` restarts it
	it('always wakes when the browser comes back online, even just after another wake', async () => {
		const woke = onWake();
		window.dispatchEvent(new Event('focus'));
		await vi.advanceTimersByTimeAsync(300);
		window.dispatchEvent(new Event('online'));
		expect(woke).toHaveBeenCalledTimes(2);
	});

	it('says when the tab hides, and never wakes for it', () => {
		const woke = onWake();
		const hid = vi.fn();
		offs.push(browserEnv.onHide(hid));
		setVisibility('hidden');
		expect(hid).toHaveBeenCalledOnce();
		expect(woke).not.toHaveBeenCalled();
		expect(browserEnv.visible()).toBe(false);
	});

	it('stops listening when told to', () => {
		const woke = vi.fn();
		const hid = vi.fn();
		browserEnv.onWake(woke)();
		browserEnv.onHide(hid)();
		setVisibility('hidden');
		setVisibility('visible');
		window.dispatchEvent(new Event('focus'));
		window.dispatchEvent(new Event('online'));
		expect(woke).not.toHaveBeenCalled();
		expect(hid).not.toHaveBeenCalled();
	});
});
