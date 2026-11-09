import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createLoop, type LoopOptions } from './loop';

/** A run that stays pending until the test settles it. */
function manualRuns() {
	const pending: { signal: AbortSignal; settle: (ok: boolean) => void }[] = [];
	const run = vi.fn(
		(signal: AbortSignal) =>
			new Promise<boolean>((resolve) => pending.push({ signal, settle: resolve }))
	);
	return {
		run,
		pending,
		/** Settles the oldest unsettled run. */
		async settle(ok = true) {
			const next = pending.shift();
			if (!next) throw new Error('No run in flight');
			next.settle(ok);
			await vi.advanceTimersByTimeAsync(0);
		}
	};
}

const every =
	(ms: number): LoopOptions['delay'] =>
	() =>
		ms;

describe('createLoop', () => {
	beforeEach(() => void vi.useFakeTimers());
	afterEach(() => void vi.useRealTimers());

	it('runs at once on start, then after each delay', async () => {
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: every(5000) });

		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(run).toHaveBeenCalledTimes(1);

		await vi.advanceTimersByTimeAsync(4999);
		expect(run).toHaveBeenCalledTimes(1);
		await vi.advanceTimersByTimeAsync(1);
		expect(run).toHaveBeenCalledTimes(2);
		await vi.advanceTimersByTimeAsync(10_000);
		expect(run).toHaveBeenCalledTimes(4);
		loop.stop();
	});

	it('ignores a second start', async () => {
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: every(5000) });
		loop.start();
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(run).toHaveBeenCalledOnce();
		loop.stop();
	});

	it('never overlaps runs: the wait starts when a run settles', async () => {
		const runs = manualRuns();
		const loop = createLoop({ run: runs.run, delay: every(2000) });

		loop.start();
		await vi.advanceTimersByTimeAsync(30_000);
		expect(runs.run).toHaveBeenCalledOnce();

		await runs.settle();
		await vi.advanceTimersByTimeAsync(1999);
		expect(runs.run).toHaveBeenCalledOnce();
		await vi.advanceTimersByTimeAsync(1);
		expect(runs.run).toHaveBeenCalledTimes(2);
		loop.stop();
	});

	it('runs at once on poke, and restarts the wait', async () => {
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: every(5000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(3000);

		loop.poke();
		await vi.advanceTimersByTimeAsync(0);
		expect(run).toHaveBeenCalledTimes(2);

		await vi.advanceTimersByTimeAsync(4999);
		expect(run).toHaveBeenCalledTimes(2);
		await vi.advanceTimersByTimeAsync(1);
		expect(run).toHaveBeenCalledTimes(3);
		loop.stop();
	});

	it('turns pokes during a run into exactly one run after it', async () => {
		const runs = manualRuns();
		const loop = createLoop({ run: runs.run, delay: every(5000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);

		loop.poke();
		loop.poke();
		loop.poke();
		expect(runs.run).toHaveBeenCalledOnce();

		await runs.settle();
		expect(runs.run).toHaveBeenCalledTimes(2);
		await runs.settle();
		await vi.advanceTimersByTimeAsync(4999);
		expect(runs.run).toHaveBeenCalledTimes(2);
		loop.stop();
	});

	it('aborts the run in flight on stop, and ignores its result', async () => {
		const runs = manualRuns();
		const delay = vi.fn(() => 1000);
		const loop = createLoop({ run: runs.run, delay });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		const { signal } = runs.pending[0];

		loop.stop();
		expect(signal.aborted).toBe(true);
		// No reason: the request rejects with an AbortError, which run() reports as `aborted`
		expect((signal.reason as DOMException).name).toBe('AbortError');

		await runs.settle(false);
		await vi.advanceTimersByTimeAsync(10_000);
		expect(runs.run).toHaveBeenCalledOnce();
		expect(delay).not.toHaveBeenCalled();
		expect(loop.failures).toBe(0);
	});

	it('does nothing after stop, even when poked', async () => {
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: every(1000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		loop.stop();

		loop.poke();
		loop.reschedule();
		await vi.advanceTimersByTimeAsync(10_000);
		expect(run).toHaveBeenCalledOnce();
	});

	it('starts again after a stop, ignoring the stopped run', async () => {
		const runs = manualRuns();
		const loop = createLoop({ run: runs.run, delay: every(1000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		loop.stop();
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(runs.run).toHaveBeenCalledTimes(2);

		await runs.settle(); // the stopped one
		await vi.advanceTimersByTimeAsync(5000);
		expect(runs.run).toHaveBeenCalledTimes(2);
		await runs.settle();
		await vi.advanceTimersByTimeAsync(1000);
		expect(runs.run).toHaveBeenCalledTimes(3);
		loop.stop();
	});

	it('hands the failures in a row to delay(), for back-off', async () => {
		const outcomes = [false, false, false, true, false];
		const run = vi.fn(async () => outcomes.shift() ?? true);
		const delay = vi.fn((failures: number) => (failures === 0 ? 5000 : 1000 * 2 ** failures));
		const loop = createLoop({ run, delay });

		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(loop.failures).toBe(1);
		await vi.advanceTimersByTimeAsync(2000);
		expect(loop.failures).toBe(2);
		await vi.advanceTimersByTimeAsync(4000);
		expect(loop.failures).toBe(3);
		await vi.advanceTimersByTimeAsync(8000);
		expect(loop.failures).toBe(0);
		await vi.advanceTimersByTimeAsync(5000);
		expect(loop.failures).toBe(1);

		expect(delay.mock.calls.map(([failures]) => failures)).toEqual([1, 2, 3, 0, 1]);
		loop.stop();
	});

	it('counts a run that throws as a failure', async () => {
		const run = vi.fn(async () => {
			throw new Error('boom');
		});
		const loop = createLoop({ run, delay: every(1000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		expect(loop.failures).toBe(1);
		loop.stop();
	});

	it('parks when delay() is null, until poked', async () => {
		let parked = true;
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: () => (parked ? null : 1000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(60_000);
		expect(run).toHaveBeenCalledOnce();

		parked = false;
		loop.poke();
		await vi.advanceTimersByTimeAsync(0);
		expect(run).toHaveBeenCalledTimes(2);
		await vi.advanceTimersByTimeAsync(1000);
		expect(run).toHaveBeenCalledTimes(3);
		loop.stop();
	});

	it('asks delay() again on reschedule, without running', async () => {
		let ms: number | null = 5000;
		const run = vi.fn(async () => true);
		const loop = createLoop({ run, delay: () => ms });
		loop.start();
		await vi.advanceTimersByTimeAsync(4000);

		ms = null;
		loop.reschedule();
		await vi.advanceTimersByTimeAsync(60_000);
		expect(run).toHaveBeenCalledOnce();

		ms = 30_000;
		loop.reschedule();
		await vi.advanceTimersByTimeAsync(29_999);
		expect(run).toHaveBeenCalledOnce();
		await vi.advanceTimersByTimeAsync(1);
		expect(run).toHaveBeenCalledTimes(2);
		loop.stop();
	});

	it('leaves a run in flight alone on reschedule', async () => {
		const runs = manualRuns();
		const loop = createLoop({ run: runs.run, delay: every(1000) });
		loop.start();
		await vi.advanceTimersByTimeAsync(0);
		loop.reschedule();
		await vi.advanceTimersByTimeAsync(5000);
		expect(runs.run).toHaveBeenCalledOnce();
		expect(runs.pending[0].signal.aborted).toBe(false);
		loop.stop();
	});
});
