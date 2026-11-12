import { api } from '#lib/api/client.ts';
import { need } from '#lib/api/result.ts';
import type { PageLoad } from './$types';

export const load: PageLoad = async ({ url, depends }) => {
	depends('app:data');
	return { games: await need(api.GET('/api/v1/games'), url) };
};
