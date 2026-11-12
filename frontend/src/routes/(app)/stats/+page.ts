import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ url, depends }) => {
	depends('app:data');
	// Every game, so the ones I haven't played are listed too
	const [stats, games] = await Promise.all([
		need(api.GET('/api/v1/me/stats'), url),
		need(api.GET('/api/v1/games'), url)
	]);
	return { stats, games };
};
