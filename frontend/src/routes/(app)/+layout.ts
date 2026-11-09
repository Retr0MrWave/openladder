import { error, redirect } from '@sveltejs/kit';
import { messages } from '#lib/api/messages.ts';
import { loginHref } from '#lib/nav.ts';
import { session } from '#lib/stores/session.svelte.ts';
import type { LayoutLoad } from './$types';

/**
 * The auth guard: every page in the shell needs a signed-in user. When the server can't say, it
 * shows "Can't reach OpenLadder" rather than the login page, so a restart doesn't sign everyone
 * out. `untrack` keeps it from running again on every navigation inside the shell.
 */
export const load: LayoutLoad = async ({ url, untrack }) => {
	const user = await session
		.ensure()
		.catch(() => error(503, messages.network, { code: 'network' }));
	const login = () => loginHref(url);
	if (!user) redirect(307, untrack(login));
	return { user };
};
