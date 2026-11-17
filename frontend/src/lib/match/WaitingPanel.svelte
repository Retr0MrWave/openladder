<script lang="ts">
	import type { MatchOut } from '#lib/api/client.ts';
	import { formatScoreLine } from '#lib/format.ts';
	import Button from '#lib/ui/Button.svelte';
	import { resultOf, type RoomAction } from './changes.ts';

	type Props = {
		match: MatchOut;
		/** The id of the panel's heading, which the room focuses after a swap. */
		headingId: string;
		/** The room's action in flight, if any. */
		busy: RoomAction | null;
		unavailable?: string;
		/** Asks before withdrawing or rejecting; `opener` gets focus back if nothing changes. */
		onreject: (opener: HTMLElement | null, withdraw: boolean) => void;
	};

	let { match, headingId, busy, unavailable, onreject }: Props = $props();

	let button = $state<HTMLElement | null>(null);

	const players = $derived(match.teams.flatMap((team) => team.players));
	const line = $derived(formatScoreLine(resultOf(match) ?? []));
	/** Everyone who hasn't confirmed, teammates included. */
	const waitingFor = $derived(
		players.filter((player) => !player.score_confirmed).map((player) => player.user.username)
	);
	/** I reported it and nobody else has confirmed yet: taking it back is a withdrawal. */
	const withdraw = $derived(players.filter((player) => player.score_confirmed).length === 1);
</script>

<div class="space-y-4">
	<h2 id={headingId} tabindex="-1" class="text-lg font-semibold">Waiting for confirmation</h2>
	<div>
		<p class="text-5xl font-extrabold tabular-nums">{line}</p>
		<p class="mt-1 wrap-anywhere text-ink-muted">Waiting for: {waitingFor.join(', ')}</p>
	</div>
	<Button
		bind:ref={button}
		variant={withdraw ? 'secondary' : 'ghost'}
		loading={busy === 'reject'}
		loadingLabel={withdraw ? 'Withdrawing…' : 'Rejecting…'}
		aria-disabled={busy !== null && busy !== 'reject'}
		{unavailable}
		onclick={() => onreject(button, withdraw)}
	>
		{withdraw ? 'Withdraw result' : 'Reject'}
	</Button>
</div>
