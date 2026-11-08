/**
 * Keeps the screen on while a search is running, so a phone doesn't lock and stop the heartbeats
 * that keep the search alive. It doesn't help when the user switches apps: that is what the
 * paused state is for.
 */
import { browserEnv, type LiveEnv } from './env.ts';

/** The part of `navigator.wakeLock` used here. */
export interface WakeLockApi {
	request(type: 'screen'): Promise<Pick<WakeLockSentinel, 'release' | 'addEventListener'>>;
}

export type WakeLockDeps = { wakeLock?: WakeLockApi | null; env?: LiveEnv };

const browserWakeLock = (): WakeLockApi | null =>
	typeof navigator !== 'undefined' && 'wakeLock' in navigator ? navigator.wakeLock : null;

/** Whether this browser can keep the screen on; the copy that explains pauses depends on it. */
export const wakeLockSupported = () => browserWakeLock() !== null;

/**
 * Holds a screen wake lock while `when()` is true and the page is visible. `when` is reactive, so
 * this follows it; the browser drops the lock when the page hides, so it is asked for again when
 * the page wakes. Returns what releases it for good. Where the API is missing, it does nothing.
 */
export function holdWakeLock(
	when: () => boolean,
	{ wakeLock = browserWakeLock(), env = browserEnv }: WakeLockDeps = {}
): () => void {
	if (!wakeLock) return () => {};
	const api = wakeLock;

	type Sentinel = Awaited<ReturnType<WakeLockApi['request']>>;
	let wanted = false;
	let held: Sentinel | null = null;
	let requesting = false;

	const wantsLock = () => wanted && env.visible();

	async function sync() {
		const want = wantsLock();
		if (want && !held && !requesting) {
			requesting = true;
			try {
				const sentinel = await api.request('screen');
				sentinel.addEventListener('release', () => {
					if (held === sentinel) held = null;
				});
				// The search may have ended while the browser was deciding
				if (wantsLock()) held = sentinel;
				else await sentinel.release();
			} catch {
				// Refused, e.g. on low battery: the search still runs, and may pause
			} finally {
				requesting = false;
			}
		} else if (!want && held) {
			const sentinel = held;
			held = null;
			await sentinel.release().catch(() => {});
		}
	}

	const stopTracking = $effect.root(() => {
		$effect(() => {
			wanted = when();
			void sync();
		});
	});
	const offWake = env.onWake(() => void sync());

	return () => {
		stopTracking();
		offWake();
		wanted = false;
		void sync();
	};
}
