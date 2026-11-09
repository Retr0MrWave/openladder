/**
 * The parts of the browser the live stores react to: whether the page is visible and online, and
 * the moments it wakes up or hides. Stores take a `LiveEnv`, so specs drive these with `fakeEnv()`
 * (`#lib/testing/live.ts`) instead of the real page.
 */

export interface LiveEnv {
	visible(): boolean;
	online(): boolean;
	/**
	 * The tab became visible, the window got focus, or the browser came back online. Coming back
	 * online always calls `fn`: a wake just before it, while still offline, may have failed.
	 */
	onWake(fn: () => void): () => void;
	/** The tab was hidden. */
	onHide(fn: () => void): () => void;
}

/** Focus and visibility often change together; one wake for them within this window is enough. */
export const WAKE_DEDUPE_MS = 1000;

function listen(target: EventTarget, type: string, fn: () => void) {
	target.addEventListener(type, fn);
	return () => target.removeEventListener(type, fn);
}

export const browserEnv: LiveEnv = {
	visible: () => document.visibilityState === 'visible',
	online: () => navigator.onLine,
	onWake(fn) {
		let last = -Infinity;
		const wake = () => {
			const now = performance.now();
			if (now - last < WAKE_DEDUPE_MS) return;
			last = now;
			fn();
		};
		const offs = [
			listen(document, 'visibilitychange', () => {
				if (document.visibilityState === 'visible') wake();
			}),
			listen(window, 'focus', wake),
			// Never de-duplicated: a loop parked by an offline wake waits for this one
			listen(window, 'online', fn)
		];
		return () => offs.forEach((off) => off());
	},
	onHide(fn) {
		return listen(document, 'visibilitychange', () => {
			if (document.visibilityState === 'hidden') fn();
		});
	}
};
