import { dev } from '$app/env';
import { error } from '@sveltejs/kit';
import type { PageLoad } from './$types';

// The UI kit gallery is for `pnpm dev` only: the built app has no such page
export const load: PageLoad = () => {
	if (!dev) error(404, 'Not Found');
};
