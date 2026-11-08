/**
 * Turns what the API client returns into results, so pages and stores never look at a response
 * or a raw error. `run()` is for components and stores, `need()` for load functions.
 *
 *     const result = await run(api.PUT('/api/v1/matchmaking/ticket', { body }));
 *     if (result.ok) this.status = result.data;
 *
 *     const games = await need(api.GET('/api/v1/games'), url);
 */
import { error, redirect } from '@sveltejs/kit';
import type { ErrorCode, ErrorOut, FieldErrorOut } from './generated/schema.d.ts';
import { messages } from './messages.ts';

/** Failures the API can't report itself. */
export type ClientCode = 'network' | 'timeout' | 'server' | 'aborted';

export type ApiProblem = {
	status: number; // 0 for network, timeout and aborted
	code: ErrorCode | ClientCode;
	detail: string; // ErrorOut.detail, or our own text for client codes
	fields: Record<string, string[]>; // the 422 messages for each field of the body, in server order
	form: string[]; // the other 422 messages: the whole body, the query and the path
};

export type ApiResult<T> = { ok: true; data: T } | { ok: false; problem: ApiProblem };

/** What openapi-fetch resolves to, for any endpoint. Its failures have `data?: never`. */
type Outcome<T> = { data?: T; error?: unknown; response: Response };

/** The parts of a URL that a login link comes back to. `page.url` is read-only, so not a `URL`. */
type PagePath = Pick<URL, 'pathname' | 'search'>;

/** Why someone is sent to the login page; the page shows a notice for it. */
type LoginReason = 'expired';

const clientProblem = (code: ClientCode, status = 0): ApiProblem => ({
	status,
	code,
	detail: messages[code],
	fields: {},
	form: []
});

const isErrorOut = (body: unknown): body is ErrorOut =>
	typeof (body as Partial<ErrorOut> | null)?.code === 'string';

function fieldErrors(errors: FieldErrorOut[]): Pick<ApiProblem, 'fields' | 'form'> {
	const fields: ApiProblem['fields'] = {};
	const form: ApiProblem['form'] = [];
	for (const { loc, msg } of errors) {
		// ["body", "payload", ...the path inside the body]
		if (loc[0] === 'body' && loc.length > 2) (fields[loc.slice(2).join('.')] ??= []).push(msg);
		else form.push(msg);
	}
	return { fields, form };
}

function responseProblem(body: unknown, status: number): ApiProblem {
	if (!isErrorOut(body)) return clientProblem('server', status);
	return { status, code: body.code, detail: body.detail, ...fieldErrors(body.errors ?? []) };
}

function thrownProblem(thrown: unknown): ApiProblem {
	if (thrown instanceof TypeError) return clientProblem('network');
	const name = (thrown as Partial<Error> | null)?.name;
	if (name === 'TimeoutError') return clientProblem('timeout');
	if (name === 'AbortError') return clientProblem('aborted');
	return clientProblem('server'); // e.g. a proxy answered with a page that isn't JSON
}

/** The outcome of an API call. Never throws. */
export async function run<T>(call: Promise<Outcome<T>>): Promise<ApiResult<T>> {
	try {
		const { data, error: body, response } = await call;
		if (response.ok) return { ok: true, data: data as T };
		return { ok: false, problem: responseProblem(body, response.status) };
	} catch (thrown) {
		return { ok: false, problem: thrownProblem(thrown) };
	}
}

/** The data of an API call for a load function, or the redirect or error page Kit should show. */
export async function need<T>(call: Promise<Outcome<T>>, url: PagePath): Promise<T> {
	const result = await run(call);
	if (result.ok) return result.data;

	const { status, code } = result.problem;
	if (status === 401) redirect(307, loginPath(url, 'expired'));
	if (status === 404) error(404, messages[code], { code });
	if (code === 'network' || code === 'timeout') {
		error(503, messages.network, { code: 'network' });
	}
	error(status >= 500 ? status : 500, messages.server, { code: 'server' });
}

/** The query of a link to the login page that comes back to `url`. */
export function loginQuery(url: PagePath, reason?: LoginReason) {
	const next = url.pathname + url.search;
	return { ...(next !== '/' && { next }), ...(reason && { reason }) };
}

/**
 * The login page's path for places that can't use `resolve()`: it only accepts routes that exist,
 * and this module has to work before the login route does.
 */
export function loginPath(url: PagePath, reason?: LoginReason): string {
	const query = new URLSearchParams(loginQuery(url, reason)).toString();
	return query ? `/login?${query}` : '/login';
}
