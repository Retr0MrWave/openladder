import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ params, url, depends }) => {
	depends('app:data');
	const game = await need(
		api.GET('/api/v1/games/{game_id}', { params: { path: { game_id: params.game_id } } }),
		url
	);
	return { game };
};
