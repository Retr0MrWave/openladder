/**
 * What the error pages say. The (app) error page knows each page's 404s, so pages that throw one
 * need no copy of their own.
 */
import type { ErrorCode } from '#lib/api/client.ts';
import type { ClientCode } from '#lib/api/result.ts';

export type ErrorCopy = {
	title: string;
	text: string | null;
	/** Another page to go to, besides Home. */
	back: { label: string; to: 'play' | 'stats' | 'history' } | null;
	/** Whether loading again might help. */
	retry: boolean;
};

type Failure = {
	status: number;
	code?: ErrorCode | ClientCode;
	/** The route that failed, for page-specific 404s; `null` outside the shell. */
	routeId?: string | null;
};

const NOT_FOUND: Record<string, Pick<ErrorCopy, 'title' | 'text' | 'back'>> = {
	'/(app)/play/[game_id=id]': {
		title: "We couldn't find that game",
		text: null,
		back: { label: 'All games', to: 'play' }
	},
	'/(app)/stats/[game_id=id]': {
		title: "We couldn't find that game",
		text: null,
		back: { label: 'All stats', to: 'stats' }
	},
	'/(app)/matches/[match_id=id]': {
		title: "We couldn't find that match",
		text: "It doesn't exist, or you're not playing in it.",
		back: { label: 'Match history', to: 'history' }
	}
};

export function errorCopy({ status, code, routeId = null }: Failure): ErrorCopy {
	if (status === 404) {
		const page = routeId ? NOT_FOUND[routeId] : undefined;
		return {
			title: "We couldn't find that page",
			text: null,
			back: null,
			...page,
			retry: false
		};
	}
	if (code === 'network' || code === 'timeout') {
		return {
			title: "Can't reach OpenLadder",
			text: 'Check your connection.',
			back: null,
			retry: true
		};
	}
	return {
		title: 'Something went wrong',
		text: 'Try again in a moment.',
		back: null,
		retry: true
	};
}
