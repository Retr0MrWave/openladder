import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import { gameParam, pageParam } from '#lib/stats/query.ts';
import type { PageLoad } from './$types';

/** Matches per page. */
const HISTORY_PAGE_SIZE = 20;

export const load: PageLoad = async ({ url, depends }) => {
	depends('app:data');
	const game = gameParam(url);
	const page = pageParam(url);
	const [history, games] = await Promise.all([
		need(
			api.GET('/api/v1/me/matches', {
				params: { query: { page, page_size: HISTORY_PAGE_SIZE, game_id: game } }
			}),
			url
		),
		// For the filter
		need(api.GET('/api/v1/games'), url)
	]);
	return { history, games, game: game ?? null };
};
