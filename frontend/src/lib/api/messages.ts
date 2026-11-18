import type { ErrorCode } from './generated/schema.d.ts';
import type { ClientCode } from './result.ts';

const unexpected = 'Something went wrong. Reload the page and try again.';
const unreachable = "Couldn't reach OpenLadder. Check your connection and try again.";

/**
 * The default copy for every error code. It lists them all, so a new backend code fails
 * `pnpm check` until it has copy. Pages may override it in context.
 */
export const messages: Record<ErrorCode | ClientCode, string> = {
	bad_request: unexpected,
	forbidden: unexpected,
	invalid_credentials: "Your username and password didn't match. Please try again.",
	unauthorized: 'Your session has ended. Sign in to continue.',
	csrf_failed: "Your session couldn't be verified. Reload the page and try again.",
	not_found: "We couldn't find that.",
	no_current_match: "You're not in a match right now.",
	match_concluded: 'This match has already finished.',
	scores_already_reported: 'Someone already reported a result. Check it below.',
	scores_not_reported: 'The result was withdrawn. Report the score again.',
	scores_changed: 'The result changed. Check it again before you confirm.',
	validation_error: 'Check the highlighted fields.',
	// Login and registration, per address: players on one network may share one
	too_many_requests: 'Too many attempts from your network. Try again in a few minutes.',
	network: unreachable,
	timeout: unreachable,
	server: 'Something went wrong on our side. Try again in a moment.',
	aborted: 'The request was cancelled.' // never shown: callers ignore their own aborts
};
