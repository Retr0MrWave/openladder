import { isHttpError, isRedirect } from '@sveltejs/kit';
import { describe, expect, it } from 'vitest';
import type { FieldErrorOut } from './generated/schema.d.ts';
import { messages } from './messages.ts';
import { loginPath, loginQuery, need, run, type ApiProblem } from './result.ts';

const succeeds = <T>(data: T, status = 200) =>
	Promise.resolve({ data, response: new Response(null, { status }) });

const fails = (status: number, error?: unknown) =>
	Promise.resolve({ error, response: new Response(null, { status }) });

const validationError = (...errors: Pick<FieldErrorOut, 'loc' | 'msg'>[]) =>
	fails(422, { code: 'validation_error', detail: 'Invalid input', errors });

async function problemOf(call: Parameters<typeof run>[0]): Promise<ApiProblem> {
	const result = await run(call);
	if (result.ok) throw new Error('expected a problem');
	return result.problem;
}

const rejection = (promise: Promise<unknown>) =>
	promise.then(
		() => {
			throw new Error('expected a rejection');
		},
		(error: unknown) => error
	);

const url = new URL('http://localhost/play?page=2');

describe('run', () => {
	it('returns the data of a success', async () => {
		expect(await run(succeeds({ id: 1 }))).toEqual({ ok: true, data: { id: 1 } });
	});

	it('treats a 204 without data as a success', async () => {
		expect(await run(succeeds(undefined, 204))).toEqual({ ok: true, data: undefined });
	});

	it('turns an ErrorOut body into a problem with its code', async () => {
		const call = fails(409, { code: 'scores_changed', detail: 'The result changed.' });

		expect(await problemOf(call)).toEqual({
			status: 409,
			code: 'scores_changed',
			detail: 'The result changed.',
			fields: {},
			form: []
		});
	});

	it('accepts errors: null', async () => {
		const call = fails(400, { code: 'bad_request', detail: 'Bad Request', errors: null });

		expect(await problemOf(call)).toMatchObject({ code: 'bad_request', fields: {}, form: [] });
	});

	it('groups field errors by their path inside the body, keeping their order', async () => {
		const problem = await problemOf(
			validationError(
				{ loc: ['body', 'payload', 'username'], msg: 'Too short.' },
				{ loc: ['body', 'payload', 'scores', 1, 'score'], msg: 'Too low.' },
				{ loc: ['body', 'payload', 'username'], msg: 'Too common.' }
			)
		);

		expect(problem.fields).toEqual({
			username: ['Too short.', 'Too common.'],
			'scores.1.score': ['Too low.']
		});
		expect(problem.form).toEqual([]);
	});

	it('puts errors on the whole payload, the query and the path in form', async () => {
		const problem = await problemOf(
			validationError(
				{ loc: ['body', 'payload'], msg: 'Not an object.' },
				{ loc: ['query', 'page'], msg: 'Too low.' },
				{ loc: ['path', 'game_id'], msg: 'Not a number.' }
			)
		);

		expect(problem.form).toEqual(['Not an object.', 'Too low.', 'Not a number.']);
		expect(problem.fields).toEqual({});
	});

	it.each([
		['an HTML page', '<h1>Server Error (500)</h1>'],
		['an empty body', undefined],
		['an object without a code', { detail: 'Nope' }],
		['a code that is not a string', { code: 500 }],
		['null', null]
	])('calls %s a server problem', async (_, body) => {
		expect(await problemOf(fails(502, body))).toEqual({
			status: 502,
			code: 'server',
			detail: messages.server,
			fields: {},
			form: []
		});
	});

	it.each([
		['network', new TypeError('Failed to fetch')],
		['timeout', new DOMException('Timed out', 'TimeoutError')],
		['aborted', new DOMException('Aborted', 'AbortError')]
	] as const)('calls a rejected fetch %s', async (code, error) => {
		expect(await problemOf(Promise.reject(error))).toEqual({
			status: 0,
			code,
			detail: messages[code],
			fields: {},
			form: []
		});
	});

	it('calls an unparsable success a server problem, not a network one', async () => {
		// What openapi-fetch throws when a proxy answers an API call with an HTML page
		const error = new SyntaxError('Unexpected token < in JSON');

		expect(await problemOf(Promise.reject(error))).toMatchObject({ status: 0, code: 'server' });
	});

	it('types problem codes, so a misspelt code fails `pnpm check`', async () => {
		const { code } = await problemOf(fails(409, { code: 'scores_changed', detail: '' }));

		// @ts-expect-error `scores_chnaged` isn't a code
		expect(code === 'scores_chnaged').toBe(false);
	});
});

describe('need', () => {
	it('returns the data of a success', async () => {
		expect(await need(succeeds({ id: 1 }), url)).toEqual({ id: 1 });
	});

	it('redirects a 401 to the login page, coming back afterwards', async () => {
		const redirect = await rejection(
			need(fails(401, { code: 'unauthorized', detail: 'Unauthorized' }), url)
		);

		expect(isRedirect(redirect) && redirect.status).toBe(307);
		expect(isRedirect(redirect) && redirect.location).toBe(
			'/login?next=%2Fplay%3Fpage%3D2&reason=expired'
		);
	});

	it('leaves out next when coming from the home page', async () => {
		const redirect = await rejection(
			need(fails(401, { code: 'unauthorized', detail: '' }), new URL('http://localhost/'))
		);

		expect(isRedirect(redirect) && redirect.location).toBe('/login?reason=expired');
	});

	it.each(['not_found', 'no_current_match'] as const)(
		'keeps the code of a 404 %s',
		async (code) => {
			const error = await rejection(need(fails(404, { code, detail: 'Not Found' }), url));

			expect(isHttpError(error, 404)).toBe(true);
			expect(isHttpError(error) && error.body).toMatchObject({
				message: messages[code],
				code
			});
		}
	);

	it.each([
		['a network error', new TypeError('Failed to fetch')],
		['a timeout', new DOMException('Timed out', 'TimeoutError')]
	])('turns %s into a 503', async (_, reason) => {
		const error = await rejection(need(Promise.reject(reason), url));

		expect(isHttpError(error, 503)).toBe(true);
		expect(isHttpError(error) && error.body).toMatchObject({
			message: messages.network,
			code: 'network'
		});
	});

	it.each([
		['keeps a 5xx status', 503, 503],
		['turns a 403 into a 500', 403, 500],
		['turns a 409 into a 500', 409, 500]
	])('%s', async (_, status, expected) => {
		const error = await rejection(need(fails(status, { code: 'forbidden', detail: '' }), url));

		expect(isHttpError(error, expected)).toBe(true);
		expect(isHttpError(error) && error.body).toMatchObject({
			message: messages.server,
			code: 'server'
		});
	});

	it('gives problems without a status a 500', async () => {
		const error = await rejection(need(Promise.reject(new SyntaxError('Bad JSON')), url));

		expect(isHttpError(error, 500)).toBe(true);
	});
});

describe('loginQuery', () => {
	it('points next at the path and query, and adds the reason', () => {
		expect(loginQuery(url, 'expired')).toEqual({ next: '/play?page=2', reason: 'expired' });
	});

	it('has no next for the home page', () => {
		expect(loginQuery(new URL('http://localhost/'))).toEqual({});
	});

	it('keeps next for a home page with a query', () => {
		expect(loginQuery(new URL('http://localhost/?a=1'))).toEqual({ next: '/?a=1' });
	});
});

describe('loginPath', () => {
	it('leaves out a query it does not need', () => {
		expect(loginPath(new URL('http://localhost/'))).toBe('/login');
	});

	it('escapes next', () => {
		expect(loginPath(url)).toBe('/login?next=%2Fplay%3Fpage%3D2');
	});
});
