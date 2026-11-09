/**
 * The engine behind every live store: one request at a time, then a wait, then the next. The owner
 * decides what each run requests and how long to wait, so cadence, back-off and parking live in
 * one place per store and are tested once here.
 *
 * Chained timeouts, never `setInterval`: the next run is scheduled only once the previous one has
 * settled, so requests never overlap, and a hung request can't stall the loop because the
 * transport times out.
 */

export interface LoopOptions {
	/** One request. The owner applies the result itself; `true` means it succeeded. */
	run(signal: AbortSignal): Promise<boolean>;
	/** How long to wait before the next run, given the failures in a row; `null` parks until `poke()`. */
	delay(failures: number): number | null;
}

export interface Loop {
	/** Runs now, then keeps going. Does nothing while running. */
	start(): void;
	/** Clears the timer and aborts the run in flight, whose result is then ignored. */
	stop(): void;
	/** Runs now and reschedules. Pokes during a run coalesce into exactly one run after it. */
	poke(): void;
	/** Asks `delay()` again from now, without running: for a change of cadence, such as hiding. */
	reschedule(): void;
	/** The failed runs in a row. */
	readonly failures: number;
}

export function createLoop(options: LoopOptions): Loop {
	let running = false;
	let timer: ReturnType<typeof setTimeout> | undefined;
	let inFlight: AbortController | null = null;
	let pokedDuringRun = false;
	let failures = 0;

	function clearTimer() {
		clearTimeout(timer);
		timer = undefined;
	}

	function schedule() {
		clearTimer();
		if (!running) return;
		const ms = options.delay(failures);
		if (ms !== null) timer = setTimeout(tick, ms);
	}

	async function tick() {
		clearTimer();
		if (!running) return;
		if (inFlight) {
			pokedDuringRun = true;
			return;
		}

		// Aborted without a reason, so the request rejects with an AbortError and `run()` reports
		// `aborted`, never a server failure
		const controller = new AbortController();
		inFlight = controller;
		let succeeded: boolean;
		try {
			succeeded = await options.run(controller.signal);
		} catch {
			succeeded = false;
		}
		if (inFlight !== controller) return; // stopped meanwhile

		inFlight = null;
		failures = succeeded ? 0 : failures + 1;
		if (pokedDuringRun) {
			pokedDuringRun = false;
			void tick();
		} else {
			schedule();
		}
	}

	return {
		start() {
			if (running) return;
			running = true;
			void tick();
		},
		stop() {
			running = false;
			clearTimer();
			inFlight?.abort();
			inFlight = null;
			pokedDuringRun = false;
			failures = 0;
		},
		poke() {
			if (running) void tick();
		},
		reschedule() {
			if (running && !inFlight) schedule();
		},
		get failures() {
			return failures;
		}
	};
}
