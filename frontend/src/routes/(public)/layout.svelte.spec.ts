import { isHttpError, isRedirect } from '@sveltejs/kit';
import { createRawSnippet } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import { session } from '#lib/stores/session.svelte.ts';
import { mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { resetAppState } from '#lib/testing/app-state.svelte.ts';
import { alice } from '#lib/testing/fixtures.ts';
import Layout from './+layout.svelte';
import { load } from './+layout.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const ME = '/api/v1/me';

type LoadEvent = Parameters<typeof load>[0];

const loadAt = (path: string) =>
	Promise.resolve()
		.then(() => load({ url: new URL(path, location.origin) } as LoadEvent))
		.catch((thrown: unknown) => thrown);

afterEach(() => {
	session.signedOut();
	resetAppState();
	vi.clearAllMocks();
});

describe('the sign-in pages', () => {
	it('are for signed-out users', async () => {
		const api = mockApi();
		api.on('get', ME, () => problem(401, 'unauthorized'));
		expect(await loadAt('/login?next=%2Fplay')).toBeUndefined();
		expect(api.calls('get', ME)).toHaveLength(1);
	});

	it('send a signed-in user where they were heading', async () => {
		const api = mockApi();
		api.on('get', ME, () => ok(alice));
		const outcome = await loadAt('/login?next=%2Fmatches%2F3%3Fx%3D1');
		expect(isRedirect(outcome)).toBe(true);
		expect(outcome).toMatchObject({ status: 307, location: '/matches/3?x=1' });
	});

	it.each([
		['/login', '/'],
		['/login?next=%2F%2Fevil.example', '/'],
		['/login?next=%2F.%2F%2Fevil.example', '/'],
		['/register?next=%2Flogin', '/']
	])('never send a signed-in user off the app or back here (%s)', async (path, location) => {
		session.signedIn(alice);
		expect(await loadAt(path)).toMatchObject({ status: 307, location });
	});

	it("say they can't reach the server, never that the user signed out", async () => {
		const api = mockApi();
		api.on('get', ME, () => networkError());
		const outcome = await loadAt('/login');
		expect(isHttpError(outcome, 503)).toBe(true);
		expect(outcome).toMatchObject({ body: { code: 'network' } });
	});

	it('show the page in a card, with a link to the source code', async () => {
		const children = createRawSnippet(() => ({ render: () => '<h1>Sign in</h1>' }));
		await render(Layout, { props: { data: {}, params: {}, children } });

		await expect.element(page.getByRole('main')).toHaveTextContent(/OpenLadder\s*Sign in/);
		await expect
			.element(page.getByRole('link', { name: 'Source code on GitHub' }))
			.toHaveAttribute('href', 'https://github.com/Retr0MrWave/openladder');
	});
});
