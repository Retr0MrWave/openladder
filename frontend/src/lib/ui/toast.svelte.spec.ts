import { flushSync } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { announcements } from './announce.svelte.ts';
import { MAX_TOASTS, toast, TOAST_MS, toasts, Toasts } from './toast.svelte.ts';

describe('Toasts', () => {
	beforeEach(() => {
		vi.useFakeTimers();
		announcements.clear();
	});
	afterEach(() => {
		vi.useRealTimers();
	});

	const messages = (store: Toasts) => store.items.map((item) => item.message);

	it('shows a message, neutral by default', () => {
		const store = new Toasts();
		store.show('Search stopped');
		expect(store.items).toMatchObject([{ message: 'Search stopped', tone: 'neutral' }]);
	});

	it('removes a toast after 5 s', () => {
		const store = new Toasts();
		store.show('Search stopped');
		vi.advanceTimersByTime(TOAST_MS - 1);
		expect(store.items).toHaveLength(1);
		vi.advanceTimersByTime(1);
		expect(store.items).toHaveLength(0);
	});

	it('keeps at most 3, dropping the oldest', () => {
		const store = new Toasts();
		for (const message of ['1', '2', '3', '4']) store.show(message);
		expect(messages(store)).toEqual(['2', '3', '4']);
		expect(store.items).toHaveLength(MAX_TOASTS);
	});

	it('forgets the timer of a toast it dropped', () => {
		const store = new Toasts();
		for (const message of ['1', '2', '3', '4']) store.show(message);
		expect(vi.getTimerCount()).toBe(MAX_TOASTS);
	});

	it('dismisses one toast and its timer', () => {
		const store = new Toasts();
		const first = store.show('1');
		store.show('2');
		store.dismiss(first);
		expect(messages(store)).toEqual(['2']);
		expect(vi.getTimerCount()).toBe(1);
	});

	it('stops every countdown while paused, and continues from what was left', () => {
		const store = new Toasts();
		store.show('Search stopped');
		vi.advanceTimersByTime(4000);

		store.pause();
		vi.advanceTimersByTime(60_000);
		expect(store.items).toHaveLength(1);

		store.resume();
		vi.advanceTimersByTime(999);
		expect(store.items).toHaveLength(1);
		vi.advanceTimersByTime(1);
		expect(store.items).toHaveLength(0);
	});

	it('holds a toast that arrives while paused until it resumes', () => {
		const store = new Toasts();
		store.pause();
		store.show('Search stopped');
		vi.advanceTimersByTime(60_000);
		expect(store.items).toHaveLength(1);

		store.resume();
		vi.advanceTimersByTime(TOAST_MS);
		expect(store.items).toHaveLength(0);
	});

	it('treats repeated pauses and resumes as one', () => {
		const store = new Toasts();
		store.show('Search stopped');
		vi.advanceTimersByTime(1000);
		store.pause();
		store.pause();
		vi.advanceTimersByTime(1000);
		store.resume();
		store.resume();
		expect(vi.getTimerCount()).toBe(1);
		vi.advanceTimersByTime(4000);
		expect(store.items).toHaveLength(0);
	});

	it('announces politely, and errors assertively', () => {
		const store = new Toasts();
		store.show('Team renamed', { tone: 'success' });
		store.show("Couldn't sign out. Try again.", { tone: 'danger' });
		flushSync();
		expect(announcements.polite.map(({ text }) => text)).toEqual(['Team renamed']);
		expect(announcements.assertive.map(({ text }) => text)).toEqual([
			"Couldn't sign out. Try again."
		]);
	});

	it('has an app-wide helper', () => {
		const id = toast('Search stopped', { tone: 'success' });
		expect(toasts.items).toMatchObject([{ id, tone: 'success' }]);
		toasts.clear();
		expect(toasts.items).toHaveLength(0);
	});
});
