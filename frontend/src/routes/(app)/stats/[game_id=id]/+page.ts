import { api } from '#lib/api/client.ts';
import { need, run } from '#lib/api/result.ts';
import { pageParam } from '#lib/stats/query.ts';
import type { PageLoad } from './$types';

/** Leaderboard rows per page. */
const LEADERBOARD_PAGE_SIZE = 50;

export const load: PageLoad = async ({ params, url, depends }) => {
	depends('app:data');
	const path = { game_id: params.game_id };
	const page = pageParam(url);

	// Streamed: a failing graph mustn't take the leaderboard down. `run()` never rejects, so the
	// promise can't become an unhandled rejection before the page reads it
	const history = run(api.GET('/api/v1/me/games/{game_id}/rating-history', { params: { path } }));

	const [game, leaderboard] = await Promise.all([
		need(api.GET('/api/v1/games/{game_id}', { params: { path } }), url),
		need(
			api.GET('/api/v1/games/{game_id}/leaderboard', {
				params: { path, query: { page, page_size: LEADERBOARD_PAGE_SIZE } }
			}),
			url
		)
	]);
	return { game, leaderboard, history };
};
