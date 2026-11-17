<script lang="ts">
	import type { UserStatsOut } from '#lib/api/client.ts';
	import RankBadge from '#lib/ui/RankBadge.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import { bestRank, matchCount } from './summary.ts';

	type Props = { stats: UserStatsOut };

	let { stats }: Props = $props();

	const highest = $derived(stats.highest_rated_game);
	const ranked = $derived(bestRank(stats.games));
	const most = $derived(stats.most_played_game);
</script>

{#snippet none()}
	<span aria-hidden="true">—</span><span class="sr-only">None yet</span>
{/snippet}

<!-- Four numbers at a glance: 2 × 2 on phones, one row from md -->
<dl class="grid grid-cols-2 gap-3 md:grid-cols-4">
	<div class="flex min-w-0 flex-col gap-1 rounded-xl border border-line bg-surface p-4 md:p-5">
		<dt class="text-sm text-ink-muted">Highest rating</dt>
		<dd class="wrap-break-word">
			{#if highest}
				<!-- The server picks it by the cautious estimate, so it may still be provisional -->
				<RatingValue value={highest.rating} provisional={highest.provisional} size="lg" />
				<span class="block text-sm text-ink-muted">in {highest.game.name}</span>
			{:else}
				<span class="text-3xl font-bold md:text-4xl">{@render none()}</span>
			{/if}
		</dd>
	</div>

	<div class="flex min-w-0 flex-col gap-1 rounded-xl border border-line bg-surface p-4 md:p-5">
		<dt class="text-sm text-ink-muted">Best rank</dt>
		<dd class="space-y-1 wrap-break-word">
			{#if ranked}
				<span class="flex min-h-9 items-center md:min-h-10"
					><RankBadge rank={ranked.rank} /></span
				>
				<span class="block text-sm text-ink-muted">
					in {ranked.game.name} · of {ranked.players_ranked}
				</span>
			{:else}
				<!-- Provisional players are listed but not ranked -->
				<span class="flex min-h-9 items-center md:min-h-10"><RankBadge rank={null} /></span>
				<span class="block text-sm text-ink-muted">Not ranked yet</span>
			{/if}
		</dd>
	</div>

	<div class="flex min-w-0 flex-col gap-1 rounded-xl border border-line bg-surface p-4 md:p-5">
		<dt class="text-sm text-ink-muted">Matches played</dt>
		<dd>
			<span class="block text-3xl font-bold tabular-nums md:text-4xl">
				{stats.matches_played}
			</span>
			<span class="block text-sm text-ink-muted">in all games</span>
		</dd>
	</div>

	<div class="flex min-w-0 flex-col gap-1 rounded-xl border border-line bg-surface p-4 md:p-5">
		<dt class="text-sm text-ink-muted">Most played</dt>
		<dd class="wrap-break-word">
			{#if most}
				<span class="block text-xl font-bold md:text-2xl">{most.game.name}</span>
				<span class="block text-sm text-ink-muted tabular-nums">
					{matchCount(most.matches_played)}
				</span>
			{:else}
				<span class="block text-3xl font-bold md:text-4xl">{@render none()}</span>
			{/if}
		</dd>
	</div>
</dl>
