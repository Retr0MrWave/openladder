/**
 * What changed in a match, in words: the match room's announcements and notices. Pure, so every
 * sentence is tested once.
 *
 * `MatchOut` doesn't say who did what, so a sentence names a player only when the data shows it:
 * right after a report the reporter is the only player who has confirmed, and only a team's sole
 * member can have renamed it. Team names are text: callers render these sentences as text too.
 */
import type { ErrorCode, MatchOut, PlayerOut, TeamScoreIn, UserOut } from '#lib/api/client.ts';
import { messages } from '#lib/api/messages.ts';
import type { ClientCode } from '#lib/api/result.ts';
import { formatScoreLine } from '#lib/format.ts';

/** The report form's text for each team, by team index. */
export type Draft = Record<number, string>;

/** The viewer's own actions in the room. */
export type RoomAction = 'rename' | 'report' | 'confirm' | 'reject';

/** `overtaken`: someone reported while the viewer was typing a result of their own. */
export type ChangeKind =
	'reported' | 'overtaken' | 'confirmed' | 'rejected' | 'concluded' | 'renamed';

export type Change = { kind: ChangeKind; text: string };

export type ChangeContext = {
	/** The viewer's user id. */
	me: number;
	/** The report form's draft, if the form is open. */
	draft?: Draft | null;
	/** The viewer's own action that produced the new match: they need no news of it. */
	own?: RoomAction | null;
};

/** Something the room shows next to its action panel until the next action. */
export type Notice = {
	tone: 'info' | 'warning';
	text: string;
	/** The indexes of teams whose score changed, to draw the eye to them. */
	highlight: number[];
};

/** The stored result in team order, or `null` until every team has a score. */
export function resultOf(match: MatchOut): number[] | null {
	const scores = match.teams.map((team) => team.score);
	return scores.every((score) => score !== null) ? (scores as number[]) : null;
}

export function sameResult(a: readonly number[] | null, b: readonly number[] | null): boolean {
	return (
		a !== null && b !== null && a.length === b.length && a.every((score, i) => score === b[i])
	);
}

const players = (match: MatchOut): PlayerOut[] => match.teams.flatMap((team) => team.players);

/** The ids of the players who have confirmed the stored result. */
const confirmers = (match: MatchOut): Set<number> =>
	new Set(
		players(match)
			.filter((player) => player.score_confirmed)
			.map((player) => player.user.id)
	);

/** Who reported the result: right after a report, the only player who has confirmed it. */
export function reporterOf(match: MatchOut): UserOut | null {
	const confirmed = players(match).filter((player) => player.score_confirmed);
	return confirmed.length === 1 ? confirmed[0].user : null;
}

/** A draft as a score line, as typed, when every team is filled in. */
export function draftLine(draft: Draft | null | undefined, match: MatchOut): string | null {
	if (!draft) return null;
	const scores = match.teams.map((team) => draft[team.index]?.trim() ?? '');
	// The text as typed, laid out like formatScoreLine()
	return scores.every(Boolean) ? scores.join(' – ') : null;
}

const hasInput = (draft: Draft | null | undefined) =>
	Boolean(draft && Object.values(draft).some((value) => value.trim() !== ''));

/** A player's name at the start of a sentence. */
const subject = (user: UserOut | null, me: number) =>
	user === null ? 'Someone' : user.id === me ? 'You' : user.username;

/** `again`: the result was rejected and the same one reported again, between two polls. */
function reported(
	prev: MatchOut,
	next: MatchOut,
	{ me, draft }: ChangeContext,
	again = false
): Change {
	const line = formatScoreLine(resultOf(next) ?? []);
	const who = subject(reporterOf(next), me);
	if (prev.status === 'awaiting_scores' && hasInput(draft)) {
		const mine = draftLine(draft, next);
		const quoted = mine ? ` You entered ${mine}.` : '';
		return {
			kind: 'overtaken',
			text: `${who} reported ${line} while you were entering a result.${quoted}`
		};
	}
	const ask = next.needs_my_confirmation ? ' Please confirm.' : '';
	return { kind: 'reported', text: `${who} reported ${line}${again ? ' again' : ''}.${ask}` };
}

/** "Match finished. Your rating is 1512, up 12." */
export function finishedText(match: MatchOut, me: number): string {
	const mine = players(match).find((player) => player.user.id === me);
	if (!mine || mine.rating_after === null) return 'Match finished.';
	const delta = mine.rating_delta;
	const change =
		delta === null
			? ''
			: delta === 0
				? ', unchanged'
				: delta > 0
					? `, up ${delta}`
					: `, down ${-delta}`;
	return `Match finished. Your rating is ${mine.rating_after}${change}.`;
}

function renames(prev: MatchOut, next: MatchOut, { own }: ChangeContext): Change[] {
	const changes: Change[] = [];
	for (const team of next.teams) {
		const before = prev.teams.find((other) => other.index === team.index);
		if (!before || before.name === team.name) continue;
		let text: string;
		if (team.index === next.my_team_index) {
			if (own === 'rename') continue;
			text = `Your team was renamed to '${team.name}'.`;
		} else if (team.players.length === 1) {
			text = `${team.players[0].user.username} renamed their team to '${team.name}'.`;
		} else if (next.teams.length === 2) {
			text = `The other team is now called '${team.name}'.`;
		} else {
			text = `Team ${team.index + 1} is now called '${team.name}'.`;
		}
		changes.push({ kind: 'renamed', text });
	}
	return changes;
}

/**
 * What happened between two versions of a match, as sentences to announce, oldest news first.
 * The viewer's own action (`own`) needs no news, except the match finishing.
 */
export function describeChanges(prev: MatchOut, next: MatchOut, context: ChangeContext): Change[] {
	const { me, own } = context;
	const changes: Change[] = [];

	if (next.status === 'concluded') {
		if (prev.status !== 'concluded') {
			changes.push({ kind: 'concluded', text: finishedText(next, me) });
		}
	} else if (next.status === 'awaiting_confirmation') {
		const newResult =
			prev.status !== 'awaiting_confirmation' || !sameResult(resultOf(prev), resultOf(next));
		const before = confirmers(prev);
		const after = confirmers(next);
		// Only a reject drops a confirmation: the same result was then reported again meanwhile
		const again = !newResult && [...before].some((id) => !after.has(id));
		if (newResult || again) {
			if (own !== 'report') changes.push(reported(prev, next, context, again));
		} else {
			for (const player of players(next)) {
				if (!player.score_confirmed || before.has(player.user.id)) continue;
				if (player.user.id === me && own === 'confirm') continue;
				changes.push({ kind: 'confirmed', text: `${subject(player.user, me)} confirmed.` });
			}
		}
	} else if (prev.status === 'awaiting_confirmation' && own !== 'reject') {
		changes.push({
			kind: 'rejected',
			text: 'The result was rejected. Report the correct score.'
		});
	}

	return [...renames(prev, next, context), ...changes];
}

/** The scores a request sent, in the match's team order. */
function sentResult(match: MatchOut, sent: readonly TeamScoreIn[]): number[] | null {
	const scores = match.teams.map(
		(team) => sent.find((score) => score.team_index === team.index)?.score
	);
	return scores.every((score) => score !== undefined) ? (scores as number[]) : null;
}

const notice = (tone: Notice['tone'], text: string, highlight: number[] = []): Notice => ({
	tone,
	text,
	highlight
});

const withdrawn = () => notice('warning', messages.scores_not_reported);

function finished(match: MatchOut): Notice {
	const result = resultOf(match);
	return result && match.status === 'concluded'
		? notice('info', `This match already finished with ${formatScoreLine(result)}.`)
		: notice('info', messages.match_concluded);
}

type ConflictContext = {
	/** The match as it was on screen when the action was sent. */
	before: MatchOut;
	/** The match refetched after the conflict; `before` if that failed. */
	after: MatchOut;
	/** The scores the request sent: a report's result, or the one a confirm or reject quoted. */
	sent?: readonly TeamScoreIn[];
	me: number;
};

/**
 * What the room says after an action failed because the match had moved on, once it has the
 * match again. `null` means nothing needs saying: the new state speaks for itself, typically
 * because the viewer's own earlier request succeeded and only its answer was lost.
 */
export function conflictNotice(
	action: RoomAction,
	code: ErrorCode | ClientCode,
	{ before, after, sent = [], me }: ConflictContext
): Notice | null {
	if (code === 'match_concluded') {
		return action === 'rename'
			? notice('info', "The match has finished. Names can't change any more.")
			: finished(after);
	}

	if (code === 'scores_already_reported') {
		const stored = resultOf(after);
		const mine = sentResult(after, sent);
		if (after.status === 'concluded') return finished(after);
		if (after.status !== 'awaiting_confirmation' || !stored) {
			return notice('warning', messages.scores_already_reported);
		}
		if (sameResult(stored, mine)) return null;
		const who = subject(reporterOf(after), me);
		const entered = mine ? ` You entered ${formatScoreLine(mine)}.` : '';
		return notice(
			'warning',
			`${who} already reported ${formatScoreLine(stored)}.${entered} Check it below.`
		);
	}

	if (code === 'scores_changed') {
		if (after.status === 'concluded') return finished(after);
		if (after.status === 'awaiting_scores') return withdrawn();
		// What the request sent: a poll may have shown the new result while a dialog quoted the old
		const was = (sent.length > 0 ? sentResult(after, sent) : null) ?? resultOf(before);
		const now = resultOf(after);
		if (!now || sameResult(was, now)) return notice('warning', messages.scores_changed);
		const changed = after.teams
			.filter((team, i) => was?.[i] !== team.score)
			.map((team) => team.index);
		return notice(
			'warning',
			`The result changed to ${formatScoreLine(now)}. Check it again before you confirm.`,
			changed
		);
	}

	if (code === 'scores_not_reported') return action === 'confirm' ? withdrawn() : null;

	return null;
}
