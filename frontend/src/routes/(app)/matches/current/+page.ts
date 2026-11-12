import { redirect } from '@sveltejs/kit';
import { api } from '#lib/api/client.ts';
import { need, run } from '#lib/api/result.ts';
import { href } from '#lib/nav.ts';
import type { PageLoad } from './$types';

/**
 * My current match's room, or `match: null` when I have none: the page then says so, rather than
 * navigating somewhere unexpected. No `app:data` dependency, so a match found while this page is
 * open doesn't whisk the user away either; the shell's cues point to it.
 */
export const load: PageLoad = async ({ url }) => {
	const call = api.GET('/api/v1/matches/current');
	const result = await run(call);
	if (result.ok) redirect(307, href.match(result.data.id));
	if (result.problem.code === 'no_current_match') return { match: null };
	// Any other failure: the redirect or error page every load gives
	return { match: await need(call, url) };
};
