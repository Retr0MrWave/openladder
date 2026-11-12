/** What the stats pages derive and share, apart from the graph (which loads d3). */
import type { UserGameStatsOut } from '#lib/api/client.ts';

type Ranked = UserGameStatsOut & { rank: number };

/** The displayed rating every player starts from. */
export const START_RATING = 1500;

const isRanked = (game: UserGameStatsOut): game is Ranked => game.rank !== null;

/**
 * The game I rank best in: the lowest rank; on a tie, the higher rating, then the lower game id.
 * It is chosen apart from the highest rating, because a provisional rating can display higher
 * than an established one but has no rank. `null` while I'm provisional everywhere.
 */
export function bestRank(games: readonly UserGameStatsOut[]): Ranked | null {
	return games
		.filter(isRanked)
		.reduce<Ranked | null>((best, game) => (best && !beats(game, best) ? best : game), null);
}

function beats(game: Ranked, best: Ranked): boolean {
	if (game.rank !== best.rank) return game.rank < best.rank;
	if (game.rating !== best.rating) return game.rating > best.rating;
	return game.game.id < best.game.id;
}

/** `1 match`, `12 matches`. */
export function matchCount(count: number): string {
	return `${count} ${count === 1 ? 'match' : 'matches'}`;
}
