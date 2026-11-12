import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import type { PageLoad } from './$types';

/**
 * Only the seed: the room polls the match itself, so this load doesn't depend on `app:data`. A 404
 * means unknown or not mine, which look the same by design.
 */
export const load: PageLoad = async ({ params, url }) => {
	const match = await need(
		api.GET('/api/v1/matches/{match_id}', { params: { path: { match_id: params.match_id } } }),
		url
	);
	return { match };
};
