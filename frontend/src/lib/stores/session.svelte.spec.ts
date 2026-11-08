import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '#lib/api/client.ts';
import { run } from '#lib/api/result.ts';
import { deferred, mockApi, networkError, ok, problem, serverError } from '#lib/testing/api.ts';
import { goto } from '#lib/testing/app-navigation.ts';
import { resetAppState, setPage } from '#lib/testing/app-state.svelte.ts';
import { alice, bob } from '#lib/testing/fixtures.ts';
import { fakeChannel } from '#lib/testing/live.ts';
import { session as appSession, Session } from './session.svelte.ts';

vi.mock('$app/navigation', () => import('#lib/testing/app-navigation.ts'));
vi.mock('$app/state', () => import('#lib/testing/app-state.svelte.ts'));

const ME = '/api/v1/me';

function setup() {
	const channel = fakeChannel();
	const reload = vi.fn();
	const session = new Session({ channel, reload });
	return { session, channel, reload };
}

afterEach(() => {
	vi.clearAllMocks();
	resetAppState();
});

describe('ensure', () => {
	it('asks the server once for concurrent callers', async () => {
		const server = mockApi();
		server.on('get', ME, () => ok(alice));
		const { session } = setup();

		const answers = await Promise.all([session.ensure(), session.ensure(), session.ensure()]);

		expect(answers).toEqual([alice, alice, alice]);
		expect(server.calls('get', ME)).toHaveLength(1);
		expect(session.status).toBe('authenticated');
		expect(session.user).toEqual(alice);
	});

	it('remembers a signed-in user', async () => {
		const server = mockApi();
		server.on('get', ME, () => ok(alice));
		const { session } = setup();
		await session.ensure();

		expect(await session.ensure()).toEqual(alice);
		expect(server.calls('get', ME)).toHaveLength(1);
	});

	it('answers null for nobody, and asks again next time', async () => {
		const server = mockApi();
		server.on('get', ME, () => problem(401, 'unauthorized'));
		const { session } = setup();

		expect(await session.ensure()).toBeNull();
		expect(session.status).toBe('anonymous');

		// Someone may have signed in elsewhere meanwhile, such as at the admin's login
		server.on('get', ME, () => ok(alice));
		expect(await session.ensure()).toEqual(alice);
		expect(server.calls('get', ME)).toHaveLength(2);
	});

	it.each([
		['the network fails', networkError],
		['the server fails', serverError]
	])('rejects when %s, without signing out', async (_, failure) => {
		const server = mockApi();
		server.on('get', ME, failure);
		const { session } = setup();

		await expect(session.ensure()).rejects.toMatchObject({ status: expect.any(Number) });
		expect(session.status).toBe('unknown');
		expect(session.user).toBeNull();
	});

	it('asks again after a failure, so Try again can recover', async () => {
		const server = mockApi();
		server.on('get', ME, () => networkError());
		const { session } = setup();
		await session.ensure().catch(() => {});

		server.on('get', ME, () => ok(alice));
		expect(await session.ensure()).toEqual(alice);
		expect(server.calls('get', ME)).toHaveLength(2);
	});

	it.each(['expire', 'signedOut'] as const)(
		'asks again after %s(), and answers null on a 401: no loop from the login page',
		async (end) => {
			const server = mockApi();
			server.on('get', ME, () => ok(alice));
			const { session } = setup();
			await session.ensure();

			session[end]();
			server.on('get', ME, () => problem(401, 'unauthorized'));
			expect(await session.ensure()).toBeNull();
			expect(server.calls('get', ME)).toHaveLength(2);
		}
	);

	it('ignores an answer that a sign-in overtook', async () => {
		const server = mockApi();
		const me = deferred<typeof alice>();
		server.on('get', ME, me.handler);
		const { session } = setup();

		const asking = session.ensure();
		session.signedIn(bob);
		me.resolve(ok(alice));

		expect(await asking).toEqual(bob);
		expect(session.user).toEqual(bob);
	});
});

describe('expire', () => {
	it('does nothing unless signed in', () => {
		const { session } = setup();
		const reset = vi.fn();
		session.onReset(reset);

		session.expire();

		expect(reset).not.toHaveBeenCalled();
		expect(goto).not.toHaveBeenCalled();
		expect(session.status).toBe('unknown');
	});

	it('resets the stores and goes to the login page once, coming back afterwards', () => {
		setPage({ url: new URL('http://localhost/stats?page=2') });
		const { session } = setup();
		session.signedIn(alice);
		const reset = vi.fn();
		session.onReset(reset);

		session.expire();
		session.expire();
		session.expire();

		expect(session.status).toBe('anonymous');
		expect(session.user).toBeNull();
		expect(reset).toHaveBeenCalledOnce();
		expect(goto).toHaveBeenCalledOnce();
		expect(goto).toHaveBeenCalledWith('/login?next=%2Fstats%3Fpage%3D2&reason=expired', {
			replace: true
		});
	});

	it("follows any request's 401, through the app's session", async () => {
		const server = mockApi();
		server.on('get', ME, () => ok(alice));
		server.on('get', '/api/v1/games', () => problem(401, 'unauthorized'));
		await appSession.ensure();
		const reset = vi.fn();
		const off = appSession.onReset(reset);

		await Promise.all([1, 2, 3].map(() => run(api.GET('/api/v1/games'))));

		expect(appSession.status).toBe('anonymous');
		expect(reset).toHaveBeenCalledOnce();
		expect(goto).toHaveBeenCalledOnce();
		expect(goto).toHaveBeenCalledWith('/login?reason=expired', { replace: true });
		off();
	});
});

describe('signing in and out', () => {
	it('runs every reset callback on sign-out, until removed', () => {
		const { session } = setup();
		session.signedIn(alice);
		const first = vi.fn();
		const second = vi.fn();
		session.onReset(first);
		const off = session.onReset(second);

		session.signedOut();
		off();
		session.signedIn(alice);
		session.signedOut();

		expect(first).toHaveBeenCalledTimes(2);
		expect(second).toHaveBeenCalledOnce();
		expect(session.status).toBe('anonymous');
	});

	it('resets the stores when a different user signs in', () => {
		const { session } = setup();
		session.signedIn(alice);
		const reset = vi.fn();
		session.onReset(reset);

		session.signedIn(alice);
		expect(reset).not.toHaveBeenCalled();
		session.signedIn(bob);
		expect(reset).toHaveBeenCalledOnce();
		expect(session.user).toEqual(bob);
	});

	it('logs out on the server, then here', async () => {
		const server = mockApi();
		server.on('post', '/api/v1/auth/logout', () => ok(undefined, 204));
		const { session } = setup();
		session.signedIn(alice);

		const result = await session.logout();

		expect(result.ok).toBe(true);
		expect(server.calls('post', '/api/v1/auth/logout')).toHaveLength(1);
		expect(session.status).toBe('anonymous');
	});

	it('stays signed in when logging out fails', async () => {
		const server = mockApi();
		server.on('post', '/api/v1/auth/logout', () => networkError());
		const { session, channel } = setup();
		session.signedIn(alice);
		const reset = vi.fn();
		session.onReset(reset);

		const result = await session.logout();

		expect(result).toMatchObject({ ok: false, problem: { code: 'network' } });
		expect(session.user).toEqual(alice);
		expect(reset).not.toHaveBeenCalled();
		expect(channel.posted).toEqual([{ userId: 1 }]);
	});
});

describe('other tabs', () => {
	it('hear about sign-ins and sign-outs', () => {
		const { session, channel } = setup();
		session.signedIn(alice);
		session.signedOut();
		expect(channel.posted).toEqual([{ userId: 1 }, { userId: null }]);
	});

	it('reload this tab when they switch to another user', () => {
		const { session, channel, reload } = setup();
		session.signedIn(alice);

		channel.deliver({ userId: 1 });
		expect(reload).not.toHaveBeenCalled();

		channel.deliver({ userId: 2 });
		expect(reload).toHaveBeenCalledOnce();
	});

	it('reload this tab when they sign out', () => {
		const { session, channel, reload } = setup();
		session.signedIn(alice);
		channel.deliver({ userId: null });
		expect(reload).toHaveBeenCalledOnce();
	});

	it('leave a signed-out tab alone when they sign out too', () => {
		const { session, channel, reload } = setup();
		session.signedOut();
		channel.deliver({ userId: null });
		expect(reload).not.toHaveBeenCalled();
	});
});
