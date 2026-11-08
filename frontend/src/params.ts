import { defineParams } from '@sveltejs/kit/params';

/** Postgres' largest `integer`, so the API never sees an id it would reject. */
const MAX_ID = 2_147_483_647;

/**
 * Route parameter matchers. `[match_id=id]` only matches a positive id without leading zeros, so
 * a path like `/matches/abc` falls through to the in-shell 404 and never reaches the API as a 422.
 */
export const params = defineParams({
	id: (param) =>
		/^[1-9]\d{0,9}$/.test(param) && Number(param) <= MAX_ID ? Number(param) : undefined
});
