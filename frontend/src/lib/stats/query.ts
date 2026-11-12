/**
 * The list state that the stats and history pages keep in their URL. A hand-edited value falls
 * back to the default, so it never reaches the API as a 422.
 */

/** Postgres' largest `integer`, as in the route's `id` matcher. */
const MAX_INT = 2_147_483_647;

function positiveInt(raw: string | null): number | undefined {
	return raw !== null && /^[1-9]\d{0,9}$/.test(raw) && Number(raw) <= MAX_INT
		? Number(raw)
		: undefined;
}

/** `?page=`: a positive integer, otherwise the first page. */
export function pageParam(url: Pick<URL, 'searchParams'>): number {
	return positiveInt(url.searchParams.get('page')) ?? 1;
}

/** `?game=`: a game id, or `undefined` for every game. */
export function gameParam(url: Pick<URL, 'searchParams'>): number | undefined {
	return positiveInt(url.searchParams.get('game'));
}
