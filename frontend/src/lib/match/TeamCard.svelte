<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { MatchStatus, TeamOut } from '#lib/api/client.ts';
	import Badge from '#lib/ui/Badge.svelte';
	import Card from '#lib/ui/Card.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';

	type Props = {
		team: TeamOut;
		status: MatchStatus;
		/** Whether it is the viewer's team. */
		mine: boolean;
		/** The viewer's user id. */
		me: number;
		/** Set when the score just changed under the viewer: a new value replays the highlight. */
		highlight?: number | null;
		/** The rename control, which replaces the plain heading: my team, while the match is open. */
		rename?: Snippet;
	};

	let { team, status, mine, me, highlight = null, rename }: Props = $props();

	// In `awaiting_scores` a score is one team's report from the old site, not a result
	const showsScore = $derived(status !== 'awaiting_scores' && team.score !== null);
</script>

<!-- A ring rather than a border colour, so it never fights the card's own border. The group's
	name stays while the heading is swapped for the rename form -->
<Card
	role="group"
	aria-label={team.name}
	class={['flex h-full flex-col gap-3', mine && 'ring-2 ring-accent']}
>
	<div class="flex flex-wrap items-center justify-between gap-2">
		{#if rename}
			{@render rename()}
		{:else}
			<h2 class="min-w-0 text-lg font-semibold wrap-anywhere">{team.name}</h2>
		{/if}
		{#if mine}<Badge tone="accent">Your team</Badge>{/if}
	</div>

	{#if showsScore}
		{#key highlight}
			<p
				class={[
					'-mx-2 rounded-lg px-2 text-5xl font-extrabold tabular-nums',
					highlight !== null && 'motion-safe:animate-highlight'
				]}
			>
				<span class="sr-only">Score </span>{team.score}
			</p>
		{/key}
	{/if}

	<ul class="space-y-2">
		{#each team.players as player (player.user.id)}
			<li class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
				<span class="min-w-0 font-medium wrap-anywhere">
					{player.user.username}
					{#if player.user.id === me}<span class="font-normal text-ink-muted">(you)</span
						>{/if}
				</span>
				{#if status === 'awaiting_confirmation'}
					{#if player.score_confirmed}
						<span class="text-sm font-medium text-success">
							<span aria-hidden="true">✓</span> Confirmed
						</span>
					{:else}
						<span class="text-sm text-ink-muted">Waiting</span>
					{/if}
				{:else if status === 'concluded'}
					<span class="flex flex-wrap items-center gap-x-2">
						{#if player.rating_after === null}
							<span class="text-ink-muted">
								<span aria-hidden="true">—</span><span class="sr-only"
									>No rating</span
								>
							</span>
						{:else}
							<RatingValue
								value={player.rating_after}
								provisional={player.provisional}
							/>
						{/if}
						<RatingDelta value={player.rating_delta} />
					</span>
				{/if}
			</li>
		{/each}
	</ul>
</Card>
