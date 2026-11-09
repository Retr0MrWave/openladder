/**
 * Links to the app's pages. Every `href` and `goto` goes through these or `resolve()`, which only
 * accepts routes that exist, so a typo fails `pnpm check`:
 *
 *     <a href={href.match(match.id)}>Open match</a>
 *     goto(href.gameStats(game.id, 2));
 */
import { resolve } from '$app/paths';
import type { ResolvedPathname } from '$app/types';
import { loginQuery } from '#lib/api/result.ts';

type QueryValue = string | number | undefined;

/** `path` with the defined params as its query. `page: 1` is the default, so it is left out. */
export function withQuery(
	path: ResolvedPathname,
	params: Record<string, QueryValue>
): ResolvedPathname {
	const query = new URLSearchParams();
	for (const [key, value] of Object.entries(params)) {
		if (value === undefined || (key === 'page' && value === 1)) continue;
		query.set(key, String(value));
	}
	const search = query.toString();
	return (search ? `${path}?${search}` : path) as ResolvedPathname;
}

export const href = {
	home: () => resolve('/(app)'),
	play: () => resolve('/(app)/play'),
	game: (game_id: number) => resolve('/(app)/play/[game_id=id]', { game_id }),
	match: (match_id: number) => resolve('/(app)/matches/[match_id=id]', { match_id }),
	currentMatch: () => resolve('/(app)/matches/current'),
	history: (query: { game?: number; page?: number } = {}) =>
		withQuery(resolve('/(app)/history'), query),
	stats: () => resolve('/(app)/stats'),
	gameStats: (game_id: number, page?: number) =>
		withQuery(resolve('/(app)/stats/[game_id=id]', { game_id }), { page }),
	login: () => resolve('/(public)/login'),
	register: (next?: string) => withQuery(resolve('/(public)/register'), { next })
};

/** The parts of a URL a login link comes back to. `page.url` is read-only, so not a `URL`. */
type PagePath = Pick<URL, 'pathname' | 'search'>;

/** The login page, coming back to `url` afterwards. `reason` shows a notice there. */
export function loginHref(url: PagePath, reason?: 'expired'): ResolvedPathname {
	return withQuery(href.login(), loginQuery(url, reason));
}

/** Paths that `next` must never lead to: they would loop, or leave the app. */
const OFF_LIMITS = ['/login', '/register', '/api', '/admin', '/static'];

const isUnder = (pathname: string, prefix: string) =>
	pathname === prefix || pathname.startsWith(`${prefix}/`);

/**
 * Where to go after signing in: `raw` when it is a path in this app, otherwise Home. This blocks
 * open redirects (another origin, `//host`, `/\host`, `javascript:`) and loops back to the login
 * and register pages. It doesn't check that the route exists: an unknown path lands on the
 * in-shell 404, which is harmless.
 */
export function safeNext(raw: string | null, origin = location.origin): ResolvedPathname {
	if (!raw?.startsWith('/') || raw.startsWith('//') || raw.startsWith('/\\')) return href.home();

	let url: URL;
	try {
		url = new URL(raw, origin);
	} catch {
		return href.home();
	}
	if (url.origin !== origin) return href.home();
	// Parsing collapses dot segments, so `/.//host` comes out as `//host`: check what is returned
	if (url.pathname.startsWith('//')) return href.home();
	if (OFF_LIMITS.some((prefix) => isUnder(url.pathname, prefix))) return href.home();
	return (url.pathname + url.search + url.hash) as ResolvedPathname;
}
