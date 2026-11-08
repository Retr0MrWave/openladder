/**
 * The seam for server push (#25). Events are invalidations, not data: a store reacts by fetching
 * at once, through the same path as a poll, so the REST schemas stay the only data contract and
 * pushed and fetched data never race. Until push exists the app uses `offline`, and the stores
 * poll at their normal cadence.
 */

export type LiveEvent =
	| { type: 'matchmaking.changed' } // "your queue status changed"
	| { type: 'match.changed'; match_id: number }; // "match N changed"

export type LiveState = 'off' | 'connecting' | 'open';

export interface LiveSource {
	/** While `open`, stores poll less often: events tell them when to fetch. */
	readonly state: LiveState;
	/** Whether the connection keeps a search alive, so heartbeats can stop. */
	readonly carriesKeepAlive: boolean;
	subscribe(listener: (event: LiveEvent) => void): () => void;
	onStateChange(listener: (state: LiveState) => void): () => void;
}

/** No push: never connects, never sends anything. */
export const offline: LiveSource = {
	state: 'off',
	carriesKeepAlive: false,
	subscribe: () => () => {},
	onStateChange: () => () => {}
};
