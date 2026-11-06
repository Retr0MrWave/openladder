import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import * as navigationStandIns from './app-navigation.ts';
import * as stateStandIns from './app-state.svelte.ts';

const {
	navigating,
	page,
	resetAppState,
	setNavigating,
	setPage,
	setUpdated,
	updated,
	...unexpectedState
} = stateStandIns;

afterEach(resetAppState);

describe('the stand-ins', () => {
	it('export everything $app/navigation does', async () => {
		const actual = await vi.importActual('$app/navigation');

		expect(Object.keys(navigationStandIns).sort()).toEqual(Object.keys(actual).sort());
	});

	it('export everything $app/state does, plus the setters', async () => {
		const actual = await vi.importActual('$app/state');

		expect(Object.keys(actual).sort()).toEqual(['navigating', 'page', 'updated']);
		expect(unexpectedState).toEqual({});
	});

	it('give page every field of the real one', async () => {
		const actual = await vi.importActual<typeof stateStandIns>('$app/state');

		expect(Object.keys(page).sort()).toEqual(Object.keys(actual.page).sort());
	});

	it('resolve the navigation functions that are awaited', async () => {
		await expect(navigationStandIns.goto()).resolves.toBeUndefined();
		await expect(navigationStandIns.refreshAll()).resolves.toBeUndefined();
	});
});

describe('page, navigating and updated', () => {
	it('are reactive', () => {
		const seen: string[] = [];
		const stop = $effect.root(() => {
			$effect(() => {
				seen.push(page.url.pathname);
			});
		});
		flushSync();

		setPage({ url: new URL('http://localhost/play') });
		flushSync();

		expect(seen).toEqual(['/', '/play']);
		stop();
	});

	it('can be set', () => {
		setPage({ data: { user: 'alice' }, status: 404 });
		setNavigating({ to: { url: new URL('http://localhost/play') }, type: 'link' });
		setUpdated(true);

		expect(page.data).toEqual({ user: 'alice' });
		expect(page.status).toBe(404);
		expect(navigating.type).toBe('link');
		expect(updated.current).toBe(true);
	});

	it('go back to their starting values', () => {
		setPage({ url: new URL('http://localhost/play'), status: 404 });
		setNavigating({ type: 'link' });
		setUpdated(true);

		resetAppState();

		expect(page.url.pathname).toBe('/');
		expect(page.status).toBe(200);
		expect(navigating.type).toBeNull();
		expect(updated.current).toBe(false);
	});
});
