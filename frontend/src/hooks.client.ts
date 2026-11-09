import type { HandleClientError } from '@sveltejs/kit/hooks';
import { messages } from '#lib/api/messages.ts';

/**
 * Errors while navigating. Our own `error(...)` calls already carry their copy and code. Kit's own
 * errors and unexpected ones get generic copy, and unexpected ones are logged. The status is kept.
 */
export const handleError: HandleClientError = ({ kind, error }) => {
	if (kind === 'app') return;
	if (kind === 'framework' && error.status === 404) {
		return { message: messages.not_found, code: 'not_found' };
	}
	if (kind === 'unknown') console.error(error);
	return { message: messages.server, code: 'server' };
};
