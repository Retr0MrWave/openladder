<script lang="ts">
	import Trophy from '@lucide/svelte/icons/trophy';
	import type { GameRefOut, LeaderboardEntryOut, LeaderboardPageOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import Pagination from '#lib/ui/Pagination.svelte';
	import RankBadge from '#lib/ui/RankBadge.svelte';

	type Props = {
		leaderboard: LeaderboardPageOut;
		game: GameRefOut;
		/** The viewer, whose row is highlighted. */
		userId: number;
	};

	let { leaderboard, game, userId }: Props = $props();

	// The server lists established players first, then provisional ones: split there, never re-sort
	const split = $derived.by(() => {
		const first = leaderboard.items.findIndex((entry) => entry.provisional);
		return first === -1 ? leaderboard.items.length : first;
	});
	const established = $derived(leaderboard.items.slice(0, split));
	const provisional = $derived(leaderboard.items.slice(split));

	/** My entry when it is on another page. The API doesn't say which one. */
	const pinned = $derived(
		leaderboard.me && !leaderboard.items.some((entry) => entry.user.id === userId)
			? leaderboard.me
			: null
	);
</script>

{#snippet row(entry: LeaderboardEntryOut)}
	{@const mine = entry.user.id === userId}
	<tr
		aria-current={mine ? 'true' : undefined}
		class={['border-t border-line', mine && 'bg-accent-soft']}
	>
		<td class="py-2 pr-3 pl-2 text-right">
			{#if entry.rank === null}
				<span aria-hidden="true" class="px-2 text-ink-muted">—</span>
				<span class="sr-only">Not ranked</span>
			{:else}
				<RankBadge rank={entry.rank} />
			{/if}
		</td>
		<th scope="row" class="py-2 pr-3 text-left font-normal wrap-anywhere">
			{entry.user.username}{#if mine}&nbsp;<span class="font-semibold">(you)</span>{/if}
		</th>
		<td class="py-2 pr-2 text-right font-semibold tabular-nums">{entry.rating}</td>
	</tr>
{/snippet}

{#if leaderboard.count === 0}
	<EmptyState icon={Trophy} title="Nobody has a rating in {game.name} yet." />
{:else if leaderboard.items.length === 0}
	<EmptyState icon={Trophy} title="This page is empty.">
		{#snippet action()}
			<Button href={href.gameStats(game.id)}>First page</Button>
		{/snippet}
	</EmptyState>
{:else}
	<div class="space-y-3">
		{#if pinned}
			<p class="rounded-lg bg-accent-soft px-4 py-3 text-accent-soft-ink tabular-nums">
				<span class="font-semibold">You</span>
				· {pinned.rank === null ? 'Provisional' : `#${pinned.rank}`}
				· {pinned.rating}
			</p>
		{/if}

		<table class="w-full">
			<caption class="sr-only">Leaderboard for {game.name}</caption>
			<thead class="text-sm text-ink-muted">
				<tr>
					<th scope="col" class="w-px py-2 pr-3 pl-2 text-right font-medium">Rank</th>
					<th scope="col" class="py-2 pr-3 text-left font-medium">Player</th>
					<th scope="col" class="py-2 pr-2 text-right font-medium">Rating</th>
				</tr>
			</thead>
			{#if established.length > 0}
				<tbody>
					{#each established as entry (entry.user.id)}{@render row(entry)}{/each}
				</tbody>
			{/if}
			{#if provisional.length > 0}
				<tbody>
					<tr class="border-t border-line">
						<th
							scope="rowgroup"
							colspan="3"
							class="bg-warning-soft px-2 py-2 text-left text-sm font-semibold text-warning-soft-ink"
						>
							Provisional players (rating still settling)
						</th>
					</tr>
					{#each provisional as entry (entry.user.id)}{@render row(entry)}{/each}
				</tbody>
			{/if}
		</table>

		<Pagination
			page={leaderboard.page}
			numPages={leaderboard.num_pages}
			href={(page) => href.gameStats(game.id, page)}
		/>
	</div>
{/if}
