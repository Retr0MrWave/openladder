import { afterEach, describe, expect, it, vi } from 'vitest';
import { deferred, mockApi, networkError, ok, problem, serverError } from '#lib/testing/api.ts';
import { aCurrentUser, aStatus } from '#lib/testing/fixtures.ts';
import { api, type GameOut } from './client.ts';
import { run, type ApiResult } from './result.ts';
import { onUnauthorized, readCsrfCookie, refreshCsrf } from './transport.ts';

const TICKET = '/api/v1/matchmaking/ticket';
const HEARTBEAT = '/api/v1/matchmaking/heartbeat';
const TIMEOUT_MS = 10_000;

const setCookie = (value: string) => void (document.cookie = `csrftoken=${value}; path=/`);
const join = (signal?: AbortSignal) =>
	api.PUT(TICKET, { body: { queue_id: 1 }, ...(signal && { signal }) });
const heartbeat = () => api.POST(HEARTBEAT);

afterEach(() => {
	vi.useRealTimers();
	onUnauthorized(() => {});
});

describe('readCsrfCookie', () => {
	it('finds the token among other cookies', () => {
		mockApi();
		document.cookie = 'before=1; path=/';
		setCookie('abc');
		document.cookie = 'after=2; path=/';

		expect(readCsrfCookie()).toBe('abc');

		document.cookie = 'before=; path=/; max-age=0';
		document.cookie = 'after=; path=/; max-age=0';
	});

	it('is null without the cookie', () => {
		expect(readCsrfCookie()).toBeNull();
	});
});

describe('the CSRF token', () => {
	it('is not sent with a GET', async () => {
		setCookie('abc');
		const server = mockApi();
		server.on('get', '/api/v1/me', () => ok(aCurrentUser()));

		await api.GET('/api/v1/me');

		expect(server.calls('get', '/api/v1/me')[0].headers.has('X-CSRFToken')).toBe(false);
		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(0);
	});

	it('is fetched before the first unsafe request when the cookie is missing', async () => {
		const server = mockApi();
		server.on('put', TICKET, () => ok(aStatus('searching')));

		await join();

		expect(server.calls().map((call) => call.path)).toEqual(['/api/v1/auth/csrf', TICKET]);
		expect(server.calls('put', TICKET)[0].headers.get('X-CSRFToken')).toBe('test-token');
	});

	it('is fetched once for concurrent requests', async () => {
		const server = mockApi();
		server.on('put', TICKET, () => ok(aStatus('searching')));
		server.on('post', HEARTBEAT, () => ok(aStatus('searching')));

		await Promise.all([join(), heartbeat()]);

		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(1);
		expect(server.calls('post', HEARTBEAT)[0].headers.get('X-CSRFToken')).toBe('test-token');
		expect(server.calls('put', TICKET)[0].headers.get('X-CSRFToken')).toBe('test-token');
	});

	it('is not fetched when the cookie exists', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('put', TICKET, () => ok(aStatus('searching')));

		await join();

		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(0);
	});

	it('is read at request time, because logging in rotates it', async () => {
		const server = mockApi();
		server.on('post', HEARTBEAT, () => ok(aStatus('searching')));

		setCookie('before-login');
		await heartbeat();
		setCookie('after-login');
		await heartbeat();

		expect(
			server.calls('post', HEARTBEAT).map((call) => call.headers.get('X-CSRFToken'))
		).toEqual(['before-login', 'after-login']);
	});
});

describe('a csrf_failed response', () => {
	it('is retried once, with the new token and the same body', async () => {
		const server = mockApi();
		setCookie('stale');
		server.on('put', TICKET, ({ request }) =>
			request.headers.get('X-CSRFToken') === 'stale'
				? problem(403, 'csrf_failed')
				: ok(aStatus('searching'))
		);
		server.on('get', '/api/v1/auth/csrf', () => {
			setCookie('fresh');
			return ok({ csrf_token: 'fresh' });
		});

		const { data } = await join();

		expect(data?.status).toBe('searching');
		expect(server.calls().map((call) => call.path)).toEqual([
			TICKET,
			'/api/v1/auth/csrf',
			TICKET
		]);
		const retry = server.calls('put', TICKET)[1];
		expect(retry.headers.get('X-CSRFToken')).toBe('fresh');
		expect(retry.body).toEqual({ queue_id: 1 });
	});

	it('is returned when the retry fails the same way', async () => {
		const server = mockApi();
		setCookie('stale');
		server.on('put', TICKET, () => problem(403, 'csrf_failed'));

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { status: 403, code: 'csrf_failed' } });
		expect(server.calls('put', TICKET)).toHaveLength(2);
	});

	it('fails like the refresh when that fails', async () => {
		const server = mockApi();
		setCookie('stale');
		server.on('put', TICKET, () => problem(403, 'csrf_failed'));
		server.on('get', '/api/v1/auth/csrf', () => networkError());

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { code: 'network' } });
		expect(server.calls('put', TICKET)).toHaveLength(1);
	});
});

describe('other errors', () => {
	it('are not retried when forbidden', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('put', TICKET, () => problem(403, 'forbidden'));

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { code: 'forbidden' } });
		expect(server.calls('put', TICKET)).toHaveLength(1);
		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(0);
	});

	it('are not retried when the server fails', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('put', TICKET, () => serverError());

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { status: 500, code: 'server' } });
		expect(server.calls('put', TICKET)).toHaveLength(1);
	});

	it('are not retried on a 403 that is not JSON', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('put', TICKET, () => ({ build: () => new Response('Nope', { status: 403 }) }));

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { status: 403, code: 'server' } });
		expect(server.calls('put', TICKET)).toHaveLength(1);
	});
});

describe('a 401', () => {
	it('calls the onUnauthorized hook', async () => {
		const hook = vi.fn();
		onUnauthorized(hook);
		const server = mockApi();
		server.on('get', '/api/v1/me', () => problem(401, 'unauthorized'));

		const result = await run(api.GET('/api/v1/me'));

		expect(hook).toHaveBeenCalledTimes(1);
		expect(result).toMatchObject({ ok: false, problem: { status: 401, code: 'unauthorized' } });
	});

	it('does so after a csrf_failed retry too', async () => {
		const hook = vi.fn();
		onUnauthorized(hook);
		const server = mockApi();
		setCookie('stale');
		let attempts = 0;
		server.on('put', TICKET, () =>
			attempts++ === 0 ? problem(403, 'csrf_failed') : problem(401, 'unauthorized')
		);

		await run(join());

		expect(hook).toHaveBeenCalledTimes(1);
	});

	it('is the only status that calls it', async () => {
		const hook = vi.fn();
		onUnauthorized(hook);
		const server = mockApi();
		server.on('get', '/api/v1/me', () => problem(404, 'not_found'));

		await run(api.GET('/api/v1/me'));

		expect(hook).not.toHaveBeenCalled();
	});
});

describe('the timeout', () => {
	it('rejects a request that hangs for 10 s', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		server.on('get', '/api/v1/me', () => new Promise(() => {}));

		const settled = vi.fn();
		const result = run(api.GET('/api/v1/me')).finally(settled);
		await vi.advanceTimersByTimeAsync(TIMEOUT_MS - 1);
		expect(settled).not.toHaveBeenCalled();

		await vi.advanceTimersByTimeAsync(1);

		expect(await result).toMatchObject({ ok: false, problem: { code: 'timeout' } });
	});

	it('does not fire once the response has arrived', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		server.on('get', '/api/v1/me', () => ok(aCurrentUser()));

		await api.GET('/api/v1/me');

		expect(vi.getTimerCount()).toBe(0);
	});
});

describe("the caller's abort", () => {
	it('reaches the fetch', async () => {
		const server = mockApi();
		const pending = deferred<never>();
		server.on('get', '/api/v1/me', pending.handler);
		const controller = new AbortController();

		const result = run(api.GET('/api/v1/me', { signal: controller.signal }));
		await vi.waitFor(() => expect(server.calls('get', '/api/v1/me')).toHaveLength(1));
		controller.abort();

		expect(await result).toMatchObject({ ok: false, problem: { code: 'aborted' } });
	});

	it('stops a request whose signal has already aborted', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('put', TICKET, () => ok(aStatus('searching')));
		const controller = new AbortController();
		controller.abort();

		const result = await run(join(controller.signal));

		expect(result).toMatchObject({ ok: false, problem: { code: 'aborted' } });
		expect(server.calls('put', TICKET)).toHaveLength(0);
	});
});

describe('the CSRF bootstrap', () => {
	it('fails the waiting requests as timeouts when it hangs, then tries again', async () => {
		vi.useFakeTimers();
		const server = mockApi();
		server.on('put', TICKET, () => ok(aStatus('searching')));
		server.on('post', HEARTBEAT, () => ok(aStatus('searching')));
		server.on('get', '/api/v1/auth/csrf', () => new Promise(() => {}));

		const waiting = Promise.all([run(join()), run(heartbeat())]);
		await vi.advanceTimersByTimeAsync(TIMEOUT_MS);

		for (const result of await waiting) {
			expect(result).toMatchObject({ ok: false, problem: { code: 'timeout' } });
		}
		expect(server.calls('put', TICKET)).toHaveLength(0);
		expect(server.calls('post', HEARTBEAT)).toHaveLength(0);

		server.on('get', '/api/v1/auth/csrf', () => {
			setCookie('recovered');
			return ok({ csrf_token: 'recovered' });
		});

		const result = await run(join());

		expect(result.ok).toBe(true);
		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(2);
		expect(server.calls('put', TICKET)[0].headers.get('X-CSRFToken')).toBe('recovered');
	});

	it('fails the waiting request when the network is down', async () => {
		const server = mockApi();
		server.on('put', TICKET, () => ok(aStatus('searching')));
		server.on('get', '/api/v1/auth/csrf', () => networkError());

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { code: 'network' } });
		expect(server.calls('put', TICKET)).toHaveLength(0);
	});

	it('lets the request go out after a 500, and retries the csrf_failed once', async () => {
		const warn = vi.spyOn(console, 'warn').mockImplementation(() => {});
		const server = mockApi();
		server.on('put', TICKET, () => problem(403, 'csrf_failed'));
		server.on('get', '/api/v1/auth/csrf', () => serverError());

		const result = await run(join());

		expect(result).toMatchObject({ ok: false, problem: { status: 403, code: 'csrf_failed' } });
		expect(server.calls('put', TICKET)).toHaveLength(2);
		expect(server.calls('put', TICKET)[0].headers.get('X-CSRFToken')).toBe('');
		expect(warn).toHaveBeenCalledWith('CSRF bootstrap failed', 500);
		warn.mockRestore();
	});

	it('can be asked for directly', async () => {
		const server = mockApi();

		await refreshCsrf();

		expect(readCsrfCookie()).toBe('test-token');
		expect(server.calls('get', '/api/v1/auth/csrf')).toHaveLength(1);
	});
});

describe('the client', () => {
	it('sends the schema paths as relative URLs that the browser resolves', async () => {
		const server = mockApi();
		server.on('get', '/api/v1/games/{game_id}/leaderboard', ({ params, query }) => {
			expect(params.game_id).toBe('7');
			expect(query.get('page')).toBe('2');
			return ok({ count: 0, page: 2, page_size: 50, num_pages: 1, items: [], me: null });
		});

		const { data } = await api.GET('/api/v1/games/{game_id}/leaderboard', {
			params: { path: { game_id: 7 }, query: { page: 2 } }
		});

		expect(data?.page).toBe(2);
	});

	it('types run() from the endpoint, with 204s as void', async () => {
		const server = mockApi();
		setCookie('abc');
		server.on('get', '/api/v1/games', () => ok([]));
		server.on('post', '/api/v1/auth/logout', () => ok(undefined, 204));

		const games: ApiResult<GameOut[]> = await run(api.GET('/api/v1/games'));
		const logout: ApiResult<void> = await run(api.POST('/api/v1/auth/logout'));

		expect(games).toEqual({ ok: true, data: [] });
		expect(logout).toEqual({ ok: true, data: undefined });
	});
});
