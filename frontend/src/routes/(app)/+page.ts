import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import type { PageLoad } from './$types';

/** How many recent matches Home lists. */
const RECENT_MATCHES = 5;

export const load: PageLoad = async ({ url, depends }) => {
	depends('app:data');
	const [games, history] = await Promise.all([
		need(api.GET('/api/v1/games'), url),
		need(
			api.GET('/api/v1/me/matches', { params: { query: { page_size: RECENT_MATCHES } } }),
			url
		)
	]);
	return { games, recent: history.items };
};
