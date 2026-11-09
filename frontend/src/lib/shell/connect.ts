/**
 * What the shell does while it is mounted: it runs the queue store, keeps page data fresh, gives
 * feedback for matchmaking changes, and keeps the screen on while searching. Pages never need to
 * know about any of it.
 */
import type { LiveEnv } from '#lib/live/env.ts';
import type { LiveSource } from '#lib/live/source.ts';
import { holdWakeLock, type WakeLockApi } from '#lib/live/wake-lock.svelte.ts';
import type { QueueEvents, QueueStore } from '#lib/stores/queue.svelte.ts';
import type { Session } from '#lib/stores/session.svelte.ts';
import { announce } from '#lib/ui/announce.svelte.ts';
import { queueLabel } from '#lib/ui/QueueLabel.svelte';
import { toast } from '#lib/ui/toast.svelte.ts';

/** Waking the page refreshes its data at most this often. */
export const WAKE_REFRESH_MS = 10_000;

export const PAUSE_EXPLAINED =
	'Searches pause when this page stops checking in for 30 seconds, for example when your phone locks.';

export type ShellDeps = {
	queue: QueueStore;
	session: Session;
	env: LiveEnv;
	live: LiveSource;
	/** Re-runs the current page's loads: `invalidate('app:data')`. */
	refresh: () => void;
	/** Default: the browser's. */
	wakeLock?: WakeLockApi | null;
};

/** Explained once per page load: later pauses only get the short announcement. */
let pauseExplained = false;

export function matchedMessage({ queue, duringLeave }: QueueEvents['matched']): string {
	const found = queue
		? `Match found in ${queueLabel(queue)}. Open the match room.`
		: 'Match found. Open the match room.';
	return duringLeave ? `${found} You were matched just before you stopped searching.` : found;
}

/** Starts everything, and returns what stops it again. Call it from `onMount`. */
export function connectShell({ queue, session, env, live, refresh, wakeLock }: ShellDeps) {
	let lastWakeRefresh = performance.now(); // the page's data has just loaded

	const offs = [
		session.onReset(() => queue.reset()),
		queue.on('matched', (event) => {
			announce(matchedMessage(event), 'assertive');
			try {
				navigator.vibrate?.([200, 100, 200]);
			} catch {
				// Not allowed here: the other cues remain
			}
		}),
		queue.on('match-changed', refresh),
		queue.on('paused', ({ queue: paused }) => {
			announce(`Your search for ${queueLabel(paused)} paused.`);
			if (!pauseExplained) {
				pauseExplained = true;
				toast(PAUSE_EXPLAINED, { tone: 'warning' });
			}
		}),
		queue.on('stopped', () => announce('Search stopped.')),
		// With push, Home follows an opponent's report at once
		live.subscribe((event) => {
			if (event.type === 'match.changed' && event.match_id === queue.currentMatchId)
				refresh();
		}),
		env.onWake(() => {
			// Offline, the loads would only fail: coming back online is the wake that refreshes
			if (!env.online()) return;
			const now = performance.now();
			if (now - lastWakeRefresh < WAKE_REFRESH_MS) return;
			lastWakeRefresh = now;
			refresh();
		}),
		holdWakeLock(() => queue.phase === 'searching', {
			env,
			...(wakeLock !== undefined && { wakeLock })
		}),
		queue.start()
	];

	return () => offs.reverse().forEach((off) => off());
}
