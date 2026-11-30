/**
 * Builders for the API's schemas, each with overrides, mirroring the backend's `testing.py`. They
 * are typed with the generated schemas, so an API change breaks them in `pnpm check`.
 *
 * A spec that needs another builder writes it next to itself.
 */
import type {
	CurrentUserOut,
	GameOut,
	LeaderboardEntryOut,
	LeaderboardPageOut,
	MatchHistoryPageOut,
	MatchmakingStatusOut,
	MatchOut,
	MatchStatus,
	MatchSummaryOut,
	PlayerOut,
	QueueOut,
	QueueRefOut,
	RatingHistoryOut,
	RatingPointOut,
	TeamOut,
	TicketOut,
	UserGameStatsOut,
	UserOut,
	UserStatsOut
} from '#lib/api/client.ts';

const CREATED_AT = '2026-01-01T12:00:00Z';
const CONCLUDED_AT = '2026-01-01T12:30:00Z';
const DAY_MS = 24 * 60 * 60 * 1000;
const NEW_PLAYER_RATING = 1500;
const WINNER_DELTA = 12;

export const aUser = (overrides: Partial<UserOut> = {}): UserOut => ({
	id: 1,
	username: 'alice',
	...overrides
});

/** A user as login, registration and `GET /me` return them, which says if they are staff. */
export const aCurrentUser = (overrides: Partial<CurrentUserOut> = {}): CurrentUserOut => ({
	...aUser(),
	is_staff: false,
	...overrides
});

/** `user` as other users see them: without what only their own `GET /me` says. */
export const userRef = ({ id, username }: UserOut): UserOut => ({ id, username });

// As they sign in, so they work as `data.user` too. Builders that show them to others use `userRef`
export const alice = aCurrentUser();
export const bob = aCurrentUser({ id: 2, username: 'bob' });
export const carol = aCurrentUser({ id: 3, username: 'carol' });
export const dave = aCurrentUser({ id: 4, username: 'dave' });

export const aQueue = (overrides: Partial<QueueOut> = {}): QueueOut => ({
	id: 1,
	name: 'Singles',
	icon: null,
	team_sizes: [1, 1],
	...overrides
});

export const aGame = (overrides: Partial<GameOut> = {}): GameOut => ({
	id: 1,
	name: 'Tennis',
	icon: null,
	my_rating: null,
	my_rating_provisional: null,
	queues: [aQueue()],
	...overrides
});

export const aQueueRef = (overrides: Partial<QueueRefOut> = {}): QueueRefOut => ({
	id: 1,
	name: 'Singles',
	game: { id: 1, name: 'Tennis' },
	...overrides
});

export const aTicket = (overrides: Partial<TicketOut> = {}): TicketOut => ({
	queue: aQueueRef(),
	queued_at: CREATED_AT,
	waited_seconds: 0,
	last_heartbeat_at: CREATED_AT,
	is_active: true,
	...overrides
});

/**
 * A matchmaking status. `paused` is `searching` with an inactive ticket, as the API sends it.
 * `current_match_id` doesn't depend on the status, except that `match_found` needs one.
 */
export function aStatus(
	kind: 'searching' | 'paused' | 'not_searching' | 'match_found',
	overrides: Partial<MatchmakingStatusOut> = {}
): MatchmakingStatusOut {
	const base: Record<typeof kind, MatchmakingStatusOut> = {
		searching: { status: 'searching', ticket: aTicket(), current_match_id: null },
		paused: {
			status: 'searching',
			ticket: aTicket({ waited_seconds: 45, is_active: false }),
			current_match_id: null
		},
		not_searching: { status: 'not_searching', ticket: null, current_match_id: null },
		match_found: { status: 'match_found', ticket: null, current_match_id: 1 }
	};
	return { ...base[kind], ...overrides };
}

type MatchOptions = Partial<Pick<MatchOut, 'id' | 'queue' | 'created_at' | 'status'>> & {
	teams?: UserOut[][];
	scores?: (number | null)[]; // each team's score; default: none reported
	confirmed?: string[]; // the usernames of the players who have confirmed
	me?: string; // whose view of the match it is; default: the first player
};

function matchStatus(scores: (number | null)[], confirmed: string[], players: UserOut[]) {
	if (scores.some((score) => score === null)) return 'awaiting_scores';
	const allConfirmed = players.every(({ username }) => confirmed.includes(username));
	return allConfirmed ? 'concluded' : 'awaiting_confirmation';
}

function aPlayer(user: UserOut, confirmed: string[], concluded: boolean, won: boolean): PlayerOut {
	const rating_delta = won ? WINNER_DELTA : -WINNER_DELTA;
	return {
		user: userRef(user),
		score_confirmed: confirmed.includes(user.username),
		...(concluded
			? { rating_after: NEW_PLAYER_RATING + rating_delta, provisional: false, rating_delta }
			: { rating_after: null, provisional: null, rating_delta: null })
	};
}

/**
 * A match as one player sees it, deriving what the server derives: `status` (unless given),
 * `my_team_index` and `needs_my_confirmation`.
 *
 *     aMatch({ teams: [[alice], [bob]], scores: [11, 7], confirmed: ['alice'], me: 'bob' })
 */
export function aMatch(options: MatchOptions = {}): MatchOut {
	const { teams = [[alice], [bob]], confirmed = [], ...match } = options;
	const players = teams.flat();
	const { scores = teams.map(() => null), me = players[0].username } = options;

	const myTeamIndex = teams.findIndex((team) => team.some((user) => user.username === me));
	if (myTeamIndex === -1) throw new Error(`${me} isn't a player`);
	if (scores.length !== teams.length) throw new Error('Give one score per team');

	const status: MatchStatus = match.status ?? matchStatus(scores, confirmed, players);
	const concluded = status === 'concluded';
	const bestScore = Math.max(...scores.map((score) => score ?? -1));
	const teamOut = (team: UserOut[], index: number): TeamOut => ({
		index,
		name: `Team ${index + 1}`,
		score: scores[index],
		players: team.map((user) =>
			aPlayer(user, confirmed, concluded, scores[index] === bestScore)
		)
	});

	return {
		id: match.id ?? 1,
		queue: match.queue ?? aQueueRef(),
		created_at: match.created_at ?? CREATED_AT,
		status,
		my_team_index: myTeamIndex,
		needs_my_confirmation: status === 'awaiting_confirmation' && !confirmed.includes(me),
		teams: teams.map(teamOut)
	};
}

/** One row of my match history. By default, a match I won. */
export const aMatchSummary = (overrides: Partial<MatchSummaryOut> = {}): MatchSummaryOut => ({
	id: 1,
	queue: aQueueRef(),
	created_at: CREATED_AT,
	concluded_at: CONCLUDED_AT,
	status: 'concluded',
	my_team_index: 0,
	needs_my_confirmation: false,
	rating_after: NEW_PLAYER_RATING + WINNER_DELTA,
	provisional: false,
	rating_delta: WINNER_DELTA,
	...overrides
});

export const aGameStats = (overrides: Partial<UserGameStatsOut> = {}): UserGameStatsOut => ({
	game: { id: 1, name: 'Tennis' },
	rating: NEW_PLAYER_RATING,
	provisional: false,
	rank: 1,
	players_ranked: 10,
	matches_played: 12,
	...overrides
});

/** My stats, by default in one game. The totals follow `games`, as on the server. */
export function aStats(overrides: Partial<UserStatsOut> = {}): UserStatsOut {
	const games = overrides.games ?? [aGameStats()];
	const byMatches = games.filter((game) => game.matches_played > 0);
	const highest = (list: UserGameStatsOut[], score: (game: UserGameStatsOut) => number) =>
		list.reduce<UserGameStatsOut | null>(
			(best, game) => (best && score(best) >= score(game) ? best : game),
			null
		);
	return {
		matches_played: games.reduce((total, game) => total + game.matches_played, 0),
		games,
		highest_rated_game: highest(games, (game) => game.rating),
		most_played_game: highest(byMatches, (game) => game.matches_played),
		...overrides
	};
}

export const aLeaderboardEntry = (
	overrides: Partial<LeaderboardEntryOut> = {}
): LeaderboardEntryOut => ({
	rank: 1,
	user: userRef(alice),
	rating: NEW_PLAYER_RATING,
	provisional: false,
	...overrides
});

/** A leaderboard's only page, unless overridden. */
export function aLeaderboardPage(overrides: Partial<LeaderboardPageOut> = {}): LeaderboardPageOut {
	const items = overrides.items ?? [aLeaderboardEntry()];
	return {
		count: items.length,
		page: 1,
		page_size: 50,
		num_pages: 1,
		items,
		me: items[0] ?? null,
		...overrides
	};
}

/** My match history's only page, unless overridden. */
export function aHistoryPage(overrides: Partial<MatchHistoryPageOut> = {}): MatchHistoryPageOut {
	const items = overrides.items ?? [aMatchSummary()];
	return { count: items.length, page: 1, page_size: 20, num_pages: 1, items, ...overrides };
}

/** `n` points of rating history, oldest first, a day apart: winning two matches in every three. */
export function aRatingHistory(n: number): RatingHistoryOut {
	let rating = NEW_PLAYER_RATING;
	const points = Array.from({ length: n }, (_, index): RatingPointOut => {
		const rating_delta = index % 3 === 2 ? -WINNER_DELTA : WINNER_DELTA;
		rating += rating_delta;
		const date = new Date(Date.parse(CREATED_AT) + index * DAY_MS).toISOString();
		return {
			match_id: index + 1,
			created_at: date,
			concluded_at: date,
			rating,
			provisional: index < 3,
			rating_delta
		};
	});
	return { points };
}
