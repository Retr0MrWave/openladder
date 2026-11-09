import { error, redirect } from '@sveltejs/kit';
import { messages } from '#lib/api/messages.ts';
import { safeNext } from '#lib/nav.ts';
import { session } from '#lib/stores/session.svelte.ts';
import type { LayoutLoad } from './$types';

/** The sign-in pages are for signed-out users: anyone else goes where they were heading. */
export const load: LayoutLoad = async ({ url }) => {
	const user = await session
		.ensure()
		.catch(() => error(503, messages.network, { code: 'network' }));
	if (user) redirect(307, safeNext(url.searchParams.get('next')));
};
