<script lang="ts">
	import Trophy from '@lucide/svelte/icons/trophy';
	import { SETTLE_MATCHES } from '#lib/format.ts';
	import { href } from '#lib/nav.ts';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import GameStatsList from '#lib/stats/GameStatsList.svelte';
	import StatTiles from '#lib/stats/StatTiles.svelte';
	import { START_RATING } from '#lib/stats/summary.ts';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<PageTitle text="Stats" />

<div class="mx-auto max-w-5xl space-y-8">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">Your stats</h1>

	{#if data.stats.games.length > 0}
		<section aria-label="At a glance">
			<StatTiles stats={data.stats} />
		</section>
	{:else}
		<EmptyState icon={Trophy} title="No stats yet.">
			Finish a match and your rating, rank and history appear here.
			{#snippet action()}
				<Button variant="primary" href={href.play()}>Find a match</Button>
			{/snippet}
		</EmptyState>
	{/if}

	{#if data.games.length > 0 || data.stats.games.length > 0}
		<section aria-labelledby="stats-games" class="space-y-3">
			<h2 id="stats-games" class="text-lg font-semibold">Games</h2>
			<GameStatsList games={data.games} stats={data.stats.games} />
		</section>
	{/if}

	<details class="rounded-xl border border-line bg-surface px-4 md:px-5">
		<summary class="flex min-h-11 cursor-pointer items-center py-2 font-semibold">
			How ratings work
		</summary>
		<p class="pb-4 text-ink-muted">
			Your rating is a cautious estimate. It starts at {START_RATING} and settles over your first
			{SETTLE_MATCHES} matches. Until then you're provisional: listed on the leaderboard, but not
			ranked.
		</p>
	</details>
</div>
