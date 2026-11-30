import { isHttpError, isRedirect } from '@sveltejs/kit';
import { createRawSnippet, flushSync } from 'svelte';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { page, userEvent } from 'vitest/browser';
import { render } from 'vitest-browser-svelte';
import '../layout.css';
import type { MatchmakingStatusOut } from '#lib/api/client.ts';
import { live as appLive } from '#lib/live/index.ts';
import { queue } from '#lib/stores/queue.svelte.ts';
import { session } from '#lib/stores/session.svelte.ts';
import { deferred, mockApi, networkError, ok, problem } from '#lib/testing/api.ts';
import { goto, invalidate } from '#lib/testing/app-navigation.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { aCurrentUser, alice, aQueueRef, aStatus, aTicket } from '#lib/testing/fixtures.ts';
import { advance, flush, type FakeSource } from '#lib/testing/live.ts';
import { toasts } from '#lib/ui/toast.svelte.ts';
import Layout from './+layout.svelte';
import { load } from './+layout.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));
vi.mock('#lib/live/index.ts', async () => {
	const { fakeSource } = await import('#lib/testing/live.ts');
	return { live: fakeSource() };
});

const live = appLive as FakeSource;
const ME = '/api/v1/me';
const STATUS = '/api/v1/matchmaking/status';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TICKET = '/api/v1/matchmaking/ticket';
const LOGOUT = '/api/v1/auth/logout';

type LoadEvent = Parameters<typeof load>[0];

const loadAt = (path: string) =>
	Promise.resolve()
		.then(() =>
			load({ url: new URL(path, location.origin), untrack: (fn) => fn() } as LoadEvent)
		)
		.catch((thrown: unknown) => thrown);

const content = createRawSnippet(() => ({
	render: () => '<h1 tabindex="-1">Page heading</h1>'
}));

/**
 * A server where my matchmaking status is `status`, polls and heartbeats alike, until stopping the
 * search changes it to what `leavesTo()` says.
 */
function server(status: MatchmakingStatusOut = aStatus('not_searching')) {
	const api = mockApi();
	const answer = (next: MatchmakingStatusOut) => {
		api.on('get', STATUS, () => ok(next));
		api.on('post', HEARTBEAT, () => ok(next));
	};
	answer(status);
	return Object.assign(api, {
		leavesTo: (next: MatchmakingStatusOut) =>
			api.on('delete', TICKET, () => {
				answer(next);
				return ok(next);
			})
	});
}

/** The shell, mounted with fake timers already running, so its loop runs on them. */
function mountWithFakeTime() {
	vi.useFakeTimers();
	const screen = render(Layout, {
		props: { data: { user: alice }, params: {}, children: content }
	});
	flushSync();
	return screen;
}

async function mount(user = alice) {
	session.signedIn(user);
	const screen = await render(Layout, {
		props: { data: { user }, params: {}, children: content }
	});
	await flush();
	return screen;
}

afterEach(() => {
	session.signedOut(); // also resets the queue store
	queue.reset();
	toasts.clear();
	resetAppState();
	vi.clearAllMocks();
	vi.useRealTimers();
	document.documentElement.style.cssText = '';
});

describe('the guard', () => {
	it('sends a signed-out user to the login page, coming back afterwards', async () => {
		const api = mockApi();
		api.on('get', ME, () => problem(401, 'unauthorized'));

		const outcome = await loadAt('/stats?page=2');

		expect(isRedirect(outcome)).toBe(true);
		expect(outcome).toMatchObject({ status: 307, location: '/login?next=%2Fstats%3Fpage%3D2' });
	});

	it('returns the signed-in user', async () => {
		const api = mockApi();
		api.on('get', ME, () => ok(alice));
		expect(await loadAt('/')).toEqual({ user: alice });
	});

	it("says it can't reach the server, never that the user signed out, and recovers", async () => {
		const api = mockApi();
		api.on('get', ME, () => networkError());

		const before = session.status;
		const outcome = await loadAt('/play');
		expect(isHttpError(outcome, 503)).toBe(true);
		expect(outcome).toMatchObject({ body: { code: 'network' } });
		expect(session.status).toBe(before);

		api.on('get', ME, () => ok(alice));
		expect(await loadAt('/play')).toEqual({ user: alice });
	});

	it('asks the server only once per session', async () => {
		const api = mockApi();
		api.on('get', ME, () => ok(alice));
		await loadAt('/');
		await loadAt('/play');
		expect(api.calls('get', ME)).toHaveLength(1);
	});
});

describe('the live queue status', () => {
	it('polls every 5 s while not searching, without a request storm', async () => {
		const api = server();
		mountWithFakeTime();
		await advance(10_000);
		expect(api.calls('get', STATUS)).toHaveLength(3); // at 0, 5 and 10 s
	});

	it('heartbeats every 2 s while searching', async () => {
		const api = server(aStatus('searching'));
		mountWithFakeTime();
		await advance(10_000);
		expect(api.calls('get', STATUS)).toHaveLength(1);
		expect(api.calls('post', HEARTBEAT)).toHaveLength(5); // at 2, 4, 6, 8 and 10 s
	});

	it('stops when the session ends, even with the shell still mounted', async () => {
		const api = server(aStatus('searching'));
		mountWithFakeTime();
		await advance(3000);
		const sent = api.calls().length;

		session.signedOut();
		await advance(30_000);
		expect(api.calls()).toHaveLength(sent);
	});

	it('stops when the shell unmounts', async () => {
		const api = server();
		const screen = mountWithFakeTime();
		await flush();
		screen.unmount();
		await advance(30_000);
		expect(api.calls('get', STATUS)).toHaveLength(1);
	});

	it('refreshes the page when the current match changes', async () => {
		const api = server(aStatus('searching'));
		mountWithFakeTime();
		await flush();
		api.on('post', HEARTBEAT, () => ok(aStatus('match_found', { current_match_id: 12 })));
		await advance(2000);
		expect(invalidate).toHaveBeenCalledWith('app:data');
	});

	it('refreshes the page when push says the current match changed, and not for another', async () => {
		server(aStatus('match_found', { current_match_id: 12 }));
		mountWithFakeTime();
		await flush();

		live.emit({ type: 'match.changed', match_id: 7 });
		expect(invalidate).not.toHaveBeenCalled();
		live.emit({ type: 'match.changed', match_id: 12 });
		expect(invalidate).toHaveBeenCalledWith('app:data');
	});

	it('stops calling a new match news once its room is open', async () => {
		const api = server(aStatus('searching'));
		mountWithFakeTime();
		await flush();
		api.on('post', HEARTBEAT, () => ok(aStatus('match_found', { current_match_id: 12 })));
		await advance(2000);
		expect(queue.foundMatchId).toBe(12);

		setPage({ url: new URL('http://localhost/matches/12') });
		flushSync();
		expect(queue.foundMatchId).toBeNull();
	});
});

describe('the shell', () => {
	it('starts with a skip link to the main content', async () => {
		server();
		const screen = await mount();
		const focusable = screen.container.querySelector<HTMLElement>('a[href], button, input');
		const skip = page.getByRole('link', { name: 'Skip to content' });
		expect(focusable).toBe(skip.element());
		await expect.element(skip).toHaveAttribute('href', '#content');

		focusable?.focus();
		await expect.element(skip).toBeVisible();
		await userEvent.keyboard('{Enter}');
		await expect.element(page.getByRole('main')).toHaveFocus();
	});

	it.each([
		['a phone', 360, 640],
		['a desktop', 1280, 800]
	])('marks the current page in the nav on %s', async (_, width, height) => {
		server();
		await page.viewport(width, height);
		setPage({ url: new URL('http://localhost/play/3') });
		await mount();

		const nav = page.getByRole('navigation', { name: 'Main' });
		await expect
			.element(nav.getByRole('link', { name: 'Play' }))
			.toHaveAttribute('aria-current', 'page');
		await expect
			.element(nav.getByRole('link', { name: 'Home' }))
			.not.toHaveAttribute('aria-current');
		await expect
			.element(nav.getByRole('link', { name: 'Stats' }))
			.toHaveAttribute('href', '/stats');
	});

	it('tells the page how tall the fixed bars are on a phone', async () => {
		server(aStatus('searching'));
		await page.viewport(360, 640);
		await mount();
		await expect
			.poll(() =>
				parseFloat(document.documentElement.style.getPropertyValue('--ol-fixed-bottom'))
			)
			.toBeGreaterThan(56);
		expect(document.documentElement.style.getPropertyValue('--ol-sticky-top')).toBe('0px');

		// The last thing on the page, the footer, scrolls clear of the bars
		const footer = page.getByRole('contentinfo').element();
		expect(parseFloat(getComputedStyle(footer).paddingBottom)).toBeGreaterThan(56);
	});

	it('tells the page how tall the sticky bars are on a desktop', async () => {
		server(aStatus('searching'));
		await page.viewport(1280, 800);
		await mount();
		await expect
			.poll(() =>
				parseFloat(document.documentElement.style.getPropertyValue('--ol-sticky-top'))
			)
			.toBeGreaterThan(56);
		expect(document.documentElement.style.getPropertyValue('--ol-fixed-bottom')).toBe('0px');
	});

	it('reflows on a narrow phone with large text', async () => {
		server(
			aStatus('searching', { ticket: aTicket({ queue: aQueueRef({ name: 'Doubles' }) }) })
		);
		await page.viewport(320, 640);
		document.documentElement.style.fontSize = '200%';
		const user = aCurrentUser({ username: 'a-rather-long-username-indeed' });
		session.signedIn(user);
		const screen = await render(Layout, {
			props: { data: { user }, params: {}, children: content }
		});
		await flush();
		await expect.element(page.getByRole('region', { name: 'Matchmaking' })).toBeVisible();

		const wide = [...screen.container.querySelectorAll('*')]
			.filter((element) => element.getBoundingClientRect().right > 321)
			.map((element) => `${element.tagName}.${element.getAttribute('class')}`);
		expect(wide).toEqual([]);
		expect(document.documentElement.scrollWidth).toBeLessThanOrEqual(320);

		// Cancel goes below the search rather than squeezing it into a column of single words
		const search = page.getByText(/^Searching · Tennis · Doubles/).element();
		expect(search.getBoundingClientRect().width).toBeGreaterThan(200);
	});

	it('shows the user in the account menu', async () => {
		server();
		await mount();
		await page.getByRole('button', { name: 'alice, account menu' }).click();
		await expect.element(page.getByText('Signed in as alice')).toBeVisible();
		// Only staff can open the admin
		expect(page.getByRole('link', { name: 'Admin' }).elements()).toHaveLength(0);
	});

	it('links staff to the admin from the account menu', async () => {
		server();
		await mount(aCurrentUser({ is_staff: true }));
		await page.getByRole('button', { name: 'alice, account menu' }).click();
		const admin = page.getByRole('link', { name: 'Admin' });
		await expect.element(admin).toHaveAttribute('href', '/admin/');
		// Django serves it, so the browser loads it rather than the app's router
		await expect.element(admin).toHaveAttribute('rel', 'external');
	});

	it('links to the source code from the footer, not the account menu', async () => {
		server();
		await mount();
		await page.getByRole('button', { name: 'alice, account menu' }).click();
		const links = page.getByRole('link', { name: /source code/i });
		expect(links.elements()).toHaveLength(1);
		await expect
			.element(
				page.getByRole('contentinfo').getByRole('link', { name: 'Source code on GitHub' })
			)
			.toHaveAttribute('href', 'https://github.com/Retr0MrWave/openladder');
	});
});

describe('signing out', () => {
	const menu = () => page.getByRole('button', { name: 'alice, account menu' });
	const signOut = async () => {
		await menu().click();
		await page.getByRole('button', { name: 'Sign out' }).click();
	};
	const dialog = () => page.getByRole('dialog', { name: 'Stop searching and sign out?' });

	it('signs out at once when not searching', async () => {
		const api = server();
		api.on('post', LOGOUT, () => ok(undefined, 204));
		await mount();

		await signOut();

		await vi.waitFor(() => expect(goto).toHaveBeenCalled());
		expect(goto).toHaveBeenCalledWith('/login?signed_out=1', { replace: true });
		expect(api.calls('delete', TICKET)).toHaveLength(0);
		expect(session.status).toBe('anonymous');
	});

	it('asks first while searching, then stops searching, then signs out', async () => {
		const api = server(aStatus('searching'));
		api.leavesTo(aStatus('not_searching'));
		api.on('post', LOGOUT, () => ok(undefined, 204));
		await mount();

		await signOut();
		await expect.element(dialog()).toBeVisible();
		await expect.element(dialog()).toHaveTextContent("You're searching for Tennis · Singles.");
		expect(api.calls('post', LOGOUT)).toHaveLength(0);

		await page.getByRole('button', { name: 'Stop and sign out' }).click();
		await vi.waitFor(() => expect(goto).toHaveBeenCalled());
		const order = api
			.calls()
			.filter((call) => call.route === TICKET || call.route === LOGOUT)
			.map((call) => `${call.method} ${call.route}`);
		expect(order).toEqual([`delete ${TICKET}`, `post ${LOGOUT}`]);
		expect(goto).toHaveBeenCalledWith('/login?signed_out=1', { replace: true });
	});

	it('keeps searching when the dialog is cancelled', async () => {
		const api = server(aStatus('searching'));
		await mount();
		await signOut();
		await page.getByRole('button', { name: 'Cancel', exact: true }).click();
		await expect.element(dialog()).not.toBeInTheDocument();
		expect(api.calls('delete', TICKET)).toHaveLength(0);
		await expect.element(menu()).toHaveFocus();
	});

	it('stays when stopping reveals a new match, and returns to the menu', async () => {
		const api = server(aStatus('searching'));
		api.leavesTo(aStatus('match_found', { current_match_id: 12 }));
		await mount();

		await signOut();
		await page.getByRole('button', { name: 'Stop and sign out' }).click();

		await expect.element(dialog()).not.toBeInTheDocument();
		await expect.element(menu()).toHaveFocus();
		expect(api.calls('post', LOGOUT)).toHaveLength(0);
		expect(goto).not.toHaveBeenCalled();
		await expect
			.element(page.getByRole('region', { name: 'Matchmaking' }))
			.toHaveTextContent('Match found!');
	});

	it('closes when a new match turns up while it is open, and stays', async () => {
		const api = server(aStatus('searching'));
		api.on('post', LOGOUT, () => ok(undefined, 204));
		await mount();

		await signOut();
		await expect.element(dialog()).toBeVisible();
		api.on('post', HEARTBEAT, () => ok(aStatus('match_found', { current_match_id: 12 })));
		queue.refresh();

		await expect.element(dialog()).not.toBeInTheDocument();
		await expect.element(menu()).toHaveFocus();
		expect(api.calls('delete', TICKET)).toHaveLength(0);
		expect(api.calls('post', LOGOUT)).toHaveLength(0);
		await expect
			.element(page.getByRole('region', { name: 'Matchmaking' }))
			.toHaveTextContent('Match found!');
	});

	it('still signs out when stopping answers with the match that was already there', async () => {
		const api = server(aStatus('searching', { current_match_id: 7 }));
		api.leavesTo(aStatus('match_found', { current_match_id: 7 }));
		api.on('post', LOGOUT, () => ok(undefined, 204));
		await mount();

		await signOut();
		await page.getByRole('button', { name: 'Stop and sign out' }).click();
		await vi.waitFor(() => expect(goto).toHaveBeenCalled());
		expect(api.calls('post', LOGOUT)).toHaveLength(1);
	});

	it('stays signed in when signing out fails, and says so', async () => {
		const api = server();
		api.on('post', LOGOUT, () => networkError());
		await mount();

		await signOut();

		await vi.waitFor(() =>
			expect(toasts.items.map((item) => item.message)).toEqual([
				"Couldn't sign out. Try again."
			])
		);
		expect(session.status).toBe('authenticated');
		expect(goto).not.toHaveBeenCalled();
		await expect.element(menu()).toHaveFocus();
	});

	it('sends one sign-out for a double click on the dialog', async () => {
		const api = server(aStatus('searching'));
		const leaving = deferred<MatchmakingStatusOut>();
		api.on('delete', TICKET, leaving.handler);
		api.on('post', LOGOUT, () => ok(undefined, 204));
		await mount();

		await signOut();
		const confirm = page.getByRole('button', { name: 'Stop and sign out' });
		await confirm.click();
		await confirm.click({ force: true });
		leaving.resolve(ok(aStatus('not_searching')));

		await vi.waitFor(() => expect(goto).toHaveBeenCalled());
		expect(api.calls('delete', TICKET)).toHaveLength(1);
		expect(api.calls('post', LOGOUT)).toHaveLength(1);
	});
});
