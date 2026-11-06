/**
 * A typed fake backend for specs. `mockApi()` replaces `fetch`, not the client, so the real
 * transport runs in every test: the CSRF header, the retry, 401s and the timeout.
 *
 *     const server = mockApi();
 *     server.on('get', '/api/v1/games/{game_id}', ({ params }) =>
 *     	ok(aGame({ id: Number(params.game_id) }))
 *     );
 *     server.on('put', '/api/v1/matchmaking/ticket', () => problem(403, 'forbidden'));
 *
 * Handlers are typed against the schema, so a renamed path or field fails `pnpm check`.
 *
 * Only for `*.svelte.spec.ts` files: openapi-fetch builds a `Request` with a relative URL, and only
 * a browser accepts one.
 */
import type {
	HttpMethod,
	PathsWithMethod,
	RequestBodyJSON,
	SuccessResponseJSON
} from 'openapi-typescript-helpers';
import { onTestFinished, vi } from 'vitest';
import type { ErrorCode, ErrorOut, paths } from '#lib/api/client.ts';

/** What a handler answers. `T` is the type of the body. */
export type MockResponse<T> = {
	build(): Response;
	body?: T; // only for the compiler
};

type Reply<T> = MockResponse<T> | Promise<MockResponse<T>>;

type Ctx<B> = {
	params: Record<string, string>; // the path's parameters, as written in the URL
	query: URLSearchParams;
	body: B; // the parsed JSON body
	request: Request;
};

/** One request that reached the fake `fetch`. */
type Call = {
	method: string; // lowercase, as in `on()`
	path: string; // the URL's path, e.g. /api/v1/games/7
	route: string | null; // the path it was routed to, e.g. /api/v1/games/{game_id}
	query: URLSearchParams;
	body: unknown;
	headers: Headers;
};

type Route = {
	method: string;
	path: string;
	pattern: RegExp;
	handler: (ctx: Ctx<never>) => Reply<unknown>;
};

type Operation<Path, Method> = Method extends keyof Path ? Path[Method] & object : never;

const CSRF_COOKIE = 'csrftoken';

const setCsrfCookie = (value: string) => void (document.cookie = `${CSRF_COOKIE}=${value}; path=/`);
const clearCsrfCookie = () => void (document.cookie = `${CSRF_COOKIE}=; path=/; max-age=0`);

const pathPattern = (path: string) => new RegExp(`^${path.replace(/\{(\w+)\}/g, '(?<$1>[^/]+)')}$`);

function parseBody(text: string): unknown {
	try {
		return JSON.parse(text);
	} catch {
		return text || undefined;
	}
}

/** Settles like `pending`, or rejects with the signal's reason if that comes first. */
function untilAborted<T>(pending: Promise<T>, signal: AbortSignal): Promise<T> {
	return new Promise((resolve, reject) => {
		signal.throwIfAborted();
		const abort = () => reject(signal.reason);
		signal.addEventListener('abort', abort, { once: true });
		pending.then(resolve, reject).finally(() => signal.removeEventListener('abort', abort));
	});
}

/**
 * Stubs `fetch` until the test ends. `GET /auth/csrf` works out of the box, and setting the
 * `csrftoken` cookie as the server would. `on()` replaces a route that's already there, and a
 * path without parameters wins over one with them, whichever came first.
 *
 * A request without a route gets a 599 and fails the test when it ends, and so does a handler
 * that throws: throwing inside `fetch` wouldn't be enough, because `run()` turns it into a problem.
 */
export function mockApi() {
	const routes = new Map<string, Route>();
	const calls: Call[] = [];
	const failures: string[] = [];

	function find(method: string, pathname: string) {
		const exact = routes.get(`${method} ${pathname}`);
		if (exact) return { route: exact, params: {} };
		for (const route of routes.values()) {
			const match = route.method === method && route.pattern.exec(pathname);
			if (match) return { route, params: { ...match.groups } };
		}
		return null;
	}

	async function fakeFetch(input: Request | string, init?: RequestInit): Promise<Response> {
		// Like the real one: it reads the body, so a request can't be sent twice
		const request = new Request(input, init);
		request.signal.throwIfAborted();

		const url = new URL(request.url);
		const method = request.method.toLowerCase();
		const body = parseBody(await request.clone().text());
		const found = find(method, url.pathname);
		const { pathname: path, searchParams: query } = url;
		calls.push({
			method,
			path,
			route: found?.route.path ?? null,
			query,
			body,
			headers: request.headers
		});

		if (!found) {
			failures.push(`no route for ${request.method} ${path}`);
			return new Response('No route', { status: 599 });
		}

		const context = { params: found.params, query, body: body as never, request };
		const reply = Promise.resolve()
			.then(() => found.route.handler(context))
			.catch((error: unknown) => {
				failures.push(`the ${request.method} ${path} handler threw: ${error}`);
				throw error;
			});
		return (await untilAborted(reply, request.signal)).build();
	}

	vi.stubGlobal('fetch', fakeFetch);
	onTestFinished(() => {
		vi.unstubAllGlobals();
		clearCsrfCookie();
		if (failures.length) throw new Error(`mockApi: ${failures.join('; ')}`);
	});

	function on<M extends HttpMethod, P extends PathsWithMethod<paths, M>>(
		method: M,
		path: P,
		handler: (
			ctx: Ctx<RequestBodyJSON<Operation<paths[P], M>>>
		) => Reply<SuccessResponseJSON<Operation<paths[P], M>>>
	): void {
		routes.set(`${method} ${path}`, {
			method,
			path,
			pattern: pathPattern(path),
			handler: handler as Route['handler']
		});
	}

	on('get', '/api/v1/auth/csrf', () => {
		setCsrfCookie('test-token');
		return ok({ csrf_token: 'test-token' });
	});

	return {
		on,
		/** The requests so far, optionally only those to one route. */
		calls: (method?: HttpMethod, path?: keyof paths) =>
			calls.filter(
				(call) => (!method || call.method === method) && (!path || call.route === path)
			)
	};
}

/** A success: 200 by default. `ok(undefined, 204)` has no body. */
export const ok = <T>(body: T, status = 200): MockResponse<T> => ({
	build: () =>
		body === undefined ? new Response(null, { status }) : Response.json(body, { status })
});

/** An API error, in the `ErrorOut` shape. */
export const problem = (
	status: number,
	code: ErrorCode,
	extra: Partial<ErrorOut> = {}
): MockResponse<never> => ({
	build: () => Response.json({ code, detail: code, ...extra }, { status })
});

/** An HTML 500, like Django's. */
export const serverError = (): MockResponse<never> => ({
	build: () =>
		new Response('<h1>Server Error (500)</h1>', {
			status: 500,
			headers: { 'Content-Type': 'text/html' }
		})
});

/** The `fetch` rejects, as it does when the server can't be reached. */
export const networkError = (): MockResponse<never> => ({
	build: () => {
		throw new TypeError('Failed to fetch');
	}
});

/** A handler that gives each reply in turn, for successive polls. The last one repeats. */
export const sequence = <T>(...replies: MockResponse<T>[]) => {
	let next = 0;
	return () => replies[Math.min(next++, replies.length - 1)];
};

/** A handler that stays pending until `resolve()`, for tests of what happens in the meantime. */
export function deferred<T>() {
	let resolve!: (reply: MockResponse<T>) => void;
	const reply = new Promise<MockResponse<T>>((done) => (resolve = done));
	return { handler: () => reply, resolve };
}
