import { error } from '@sveltejs/kit';
import { messages } from '#lib/api/messages.ts';
import type { PageLoad } from './$types';

// Any path that isn't a page: the 404 shows inside the shell, with its nav
export const load: PageLoad = () => error(404, messages.not_found, { code: 'not_found' });
