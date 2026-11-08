import { createSubscriber } from 'svelte/reactivity';

const TICK_MS = 1000;

/**
 * A monotonic clock for running timers. `now` is `performance.now()`, so a change of the system
 * clock never makes a timer jump. Reading it in a component or an effect re-runs that reader
 * every second, and the interval only exists while something reads it.
 */
export class Clock {
	#subscribe = createSubscriber((update) => {
		const interval = setInterval(update, TICK_MS);
		return () => clearInterval(interval);
	});

	get now(): number {
		this.#subscribe();
		return performance.now();
	}
}

export const clock = new Clock();
