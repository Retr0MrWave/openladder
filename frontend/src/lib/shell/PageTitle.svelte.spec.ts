import { flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { render } from 'vitest-browser-svelte';
import { QueueStore } from '#lib/stores/queue.svelte.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { fakeEnv, fakeSource } from '#lib/testing/live.ts';
import PageTitle from './PageTitle.svelte';

vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const newStore = () => new QueueStore({ env: fakeEnv(), live: fakeSource() });

afterEach(() => resetAppState());

describe('PageTitle', () => {
	it('names the page and the app', async () => {
		await render(PageTitle, { text: 'Play', store: newStore() });
		expect(document.title).toBe('Play · OpenLadder');
	});

	it('says a new match was found until it is opened', async () => {
		const store = newStore();
		store.found = { matchId: 12, queue: null };
		await render(PageTitle, { text: 'Stats', store });
		expect(document.title).toBe('Match found · Stats · OpenLadder');

		store.acknowledge(12);
		flushSync();
		expect(document.title).toBe('Stats · OpenLadder');
	});

	it("doesn't on the new match's own room", async () => {
		setPage({ url: new URL('http://localhost/matches/12') });
		const store = newStore();
		store.found = { matchId: 12, queue: null };
		await render(PageTitle, { text: 'Match', store });
		expect(document.title).toBe('Match · OpenLadder');
	});

	it("does on another match's room", async () => {
		setPage({ url: new URL('http://localhost/matches/7') });
		const store = newStore();
		store.found = { matchId: 12, queue: null };
		await render(PageTitle, { text: 'Match', store });
		expect(document.title).toBe('Match found · Match · OpenLadder');
	});
});
