/**
 * The `fetch` behind the API client. It sends the CSRF token on unsafe requests, retries once when
 * the token was stale, gives up on requests that hang, and reports 401s. Nothing else is retried:
 * these actions aren't idempotent.
 *
 * It imports nothing from `$app/*`, so it stays a plain module.
 */
import type { ErrorCode, ErrorOut } from './generated/schema.d.ts';

const UNSAFE = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const CSRF_URL = '/api/v1/auth/csrf';
const TIMEOUT_MS = 10_000;

export const readCsrfCookie = () =>
	document.cookie.match(/(?:^|;\s*)csrftoken=([^;]*)/)?.[1] ?? null;

/**
 * `fetch` with a timeout that covers the request until the response headers arrive, and that also
 * follows the caller's signal. The two are combined by hand because `AbortSignal.any()` needs
 * Safari 17.4, and the timeout uses `setTimeout` rather than `AbortSignal.timeout()` so that fake
 * timers drive it. `fetch` is looked up on each call, which is what specs stub.
 */
async function timedFetch(
	input: Request | string,
	init: RequestInit,
	caller?: AbortSignal | null
): Promise<Response> {
	const controller = new AbortController();
	const timer = setTimeout(
		() => controller.abort(new DOMException('Timed out', 'TimeoutError')),
		TIMEOUT_MS
	);
	const forward = () => controller.abort(caller?.reason);
	if (caller?.aborted) forward();
	else caller?.addEventListener('abort', forward, { once: true });
	try {
		return await globalThis.fetch(input, { ...init, signal: controller.signal });
	} finally {
		clearTimeout(timer);
		caller?.removeEventListener('abort', forward);
	}
}

let refreshing: Promise<void> | null = null;

/**
 * Asks the server for a CSRF cookie, once however many requests are waiting. A network error or a
 * timeout rejects, so they fail the same way. Other failures are only logged: the request then
 * goes out with whatever cookie there is, and the server's `csrf_failed` gets it one retry.
 */
export const refreshCsrf = () =>
	(refreshing ??= timedFetch(CSRF_URL, { credentials: 'same-origin' })
		.then((response) => {
			if (!response.ok) console.warn('CSRF bootstrap failed', response.status);
		})
		.finally(() => (refreshing = null)));

let unauthorized = () => {};

/** Sets what happens when any request gets a 401. There's one listener: the session. */
export const onUnauthorized = (fn: () => void) => void (unauthorized = fn);

async function codeOf(response: Response): Promise<ErrorCode | null> {
	try {
		const body: Partial<ErrorOut> | null = await response.clone().json();
		return body?.code ?? null;
	} catch {
		return null;
	}
}

async function dispatch(request: Request): Promise<Response> {
	if (UNSAFE.has(request.method)) {
		if (!readCsrfCookie()) await refreshCsrf();
		// Read here, not earlier: logging in replaces the cookie
		request.headers.set('X-CSRFToken', readCsrfCookie() ?? '');
	}
	return timedFetch(request, {}, request.signal);
}

export async function transport(request: Request): Promise<Response> {
	const retry = UNSAFE.has(request.method) ? request.clone() : null; // a body can be read only once
	let response = await dispatch(request);
	if (retry && response.status === 403 && (await codeOf(response)) === 'csrf_failed') {
		await refreshCsrf();
		response = await dispatch(retry);
	}
	if (response.status === 401) unauthorized();
	return response;
}
