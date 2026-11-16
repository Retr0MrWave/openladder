<script lang="ts">
	import type { GameOut, UserGameStatsOut } from '#lib/api/client.ts';
	import { formatRank } from '#lib/format.ts';
	import { href } from '#lib/nav.ts';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import { matchCount } from './summary.ts';

	type Props = {
		/** Every game, so unrated ones are listed too. */
		games: GameOut[];
		/** My stats in the games I have a rating in. */
		stats: UserGameStatsOut[];
	};

	let { games, stats }: Props = $props();

	type Row = { id: number; name: string; icon: string | null; entry?: UserGameStatsOut };

	const rows = $derived.by((): Row[] => {
		const entries = new Map(stats.map((entry) => [entry.game.id, entry]));
		const listed = games.map((game) => ({ ...game, entry: entries.get(game.id) }));
		// A game added after the list loaded still shows, without its icon
		const known = new Set(games.map((game) => game.id));
		const extra = stats
			.filter((entry) => !known.has(entry.game.id))
			.map((entry) => ({ ...entry.game, icon: null, entry }));
		return [...listed, ...extra];
	});
</script>

<ul class="grid grid-cols-1 gap-3 sm:grid-cols-2">
	{#each rows as row (row.id)}
		<li class="flex">
			<LinkCard href={href.gameStats(row.id)} class="w-full">
				<div class="flex items-center gap-3">
					<GameIcon icon={row.icon} name={row.name} />
					<div class="min-w-0 flex-1 space-y-1">
						<p class="text-lg font-semibold">{row.name}</p>
						{#if row.entry}
							<p class="flex flex-wrap items-center gap-x-2 text-sm">
								<span class="text-ink-muted">Your rating</span>
								<RatingValue
									value={row.entry.rating}
									provisional={row.entry.provisional}
								/>
							</p>
							<p class="text-sm text-ink-muted tabular-nums">
								{row.entry.rank === null
									? 'Not ranked yet'
									: formatRank(row.entry.rank, row.entry.players_ranked)}
								· {matchCount(row.entry.matches_played)}
							</p>
						{:else}
							<p class="text-sm text-ink-muted">Not played yet</p>
						{/if}
					</div>
				</div>
			</LinkCard>
		</li>
	{/each}
</ul>
