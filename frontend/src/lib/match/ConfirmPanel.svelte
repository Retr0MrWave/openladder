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
		/** Set when the result just changed under the viewer: a new value replays the highlight. */
		highlight?: number | null;
		onconfirm: () => void;
		/** Asks before rejecting; `opener` gets focus back if nothing changes. */
		onreject: (opener: HTMLElement | null) => void;
	};

	let {
		match,
		headingId,
		busy,
		unavailable,
		highlight = null,
		onconfirm,
		onreject
	}: Props = $props();

	let rejectButton = $state<HTMLElement | null>(null);

	const line = $derived(formatScoreLine(resultOf(match) ?? []));
	/** Whoever has confirmed: the reporter, and anyone since. */
	const confirmedBy = $derived(
		match.teams
			.flatMap((team) => team.players)
			.filter((player) => player.score_confirmed)
			.map((player) => player.user.username)
	);
</script>

<div class="space-y-4">
	<h2 id={headingId} tabindex="-1" class="text-lg font-semibold">Is this result right?</h2>
	<div>
		{#key highlight}
			<p
				class={[
					'-mx-2 w-fit rounded-lg px-2 text-5xl font-extrabold tabular-nums',
					highlight !== null && 'motion-safe:animate-highlight'
				]}
			>
				{line}
			</p>
		{/key}
		{#if confirmedBy.length > 0}
			<p class="mt-1 wrap-anywhere text-ink-muted">Confirmed by {confirmedBy.join(', ')}</p>
		{/if}
	</div>
	<div class="flex flex-wrap items-start gap-3">
		<Button
			variant="success"
			size="lg"
			loading={busy === 'confirm'}
			loadingLabel="Confirming…"
			aria-disabled={busy !== null && busy !== 'confirm'}
			{unavailable}
			onclick={onconfirm}
		>
			Confirm {line}
		</Button>
		<Button
			bind:ref={rejectButton}
			size="lg"
			loading={busy === 'reject'}
			loadingLabel="Rejecting…"
			aria-disabled={busy !== null && busy !== 'reject'}
			{unavailable}
			onclick={() => onreject(rejectButton)}
		>
			Reject
		</Button>
	</div>
</div>
