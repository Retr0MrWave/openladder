<script lang="ts">
	import ChartColumn from '@lucide/svelte/icons/chart-column';
	import History from '@lucide/svelte/icons/history';
	import Swords from '@lucide/svelte/icons/swords';
	import Trophy from '@lucide/svelte/icons/trophy';
	import StatusCard from '#lib/home/StatusCard.svelte';
	import { href } from '#lib/nav.ts';
	import MatchRow from '#lib/shell/MatchRow.svelte';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const rated = $derived(data.games.filter((game) => game.my_rating !== null));

	const explore = [
		{
			label: 'Play',
			icon: Swords,
			href: href.play(),
			text: 'Hop into a game with an opponent of similar skill, or find a team to play with'
		},
		{
			label: 'Stats',
			icon: ChartColumn,
			href: href.stats(),
			text: 'See your rating at a glance and compare it with others'
		},
		{
			label: 'History',
			icon: History,
			href: href.history(),
			text: 'Every match you have played'
		}
	];
</script>

<PageTitle text="Home" />

<div class="mx-auto max-w-3xl space-y-8">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight wrap-break-word md:text-3xl">
		Welcome back, {data.user.username}! <span aria-hidden="true">👋</span>
	</h1>

	<StatusCard recent={data.recent} />

	<section aria-labelledby="home-games" class="space-y-3">
		<h2 id="home-games" class="text-lg font-semibold">Your games</h2>
		{#if rated.length > 0}
			<ul class="grid grid-cols-1 gap-3 sm:grid-cols-2">
				{#each rated as game (game.id)}
					<li>
						<LinkCard href={href.gameStats(game.id)}>
							<div class="flex items-center gap-3">
								<GameIcon icon={game.icon} name={game.name} />
								<div class="min-w-0">
									<p class="font-semibold">{game.name}</p>
									<RatingValue
										value={game.my_rating}
										provisional={game.my_rating_provisional}
									/>
								</div>
							</div>
						</LinkCard>
					</li>
				{/each}
			</ul>
		{:else}
			<EmptyState icon={Trophy} title="You haven't played yet.">
				{#snippet action()}
					<Button href={href.play()}>Find a match</Button>
				{/snippet}
			</EmptyState>
		{/if}
	</section>

	<section aria-labelledby="home-recent" class="space-y-3">
		<div class="flex items-center justify-between gap-3">
			<h2 id="home-recent" class="text-lg font-semibold">Recent matches</h2>
			{#if data.recent.length > 0}
				<a
					href={href.history()}
					class="inline-flex min-h-11 items-center font-semibold text-accent"
					aria-label="See all matches">See all</a
				>
			{/if}
		</div>
		{#if data.recent.length > 0}
			<ul class="space-y-3">
				{#each data.recent as match (match.id)}
					<li><MatchRow {match} /></li>
				{/each}
			</ul>
		{:else}
			<EmptyState icon={History} title="No matches yet.">
				Your matches will show up here.
			</EmptyState>
		{/if}
	</section>

	<section aria-labelledby="home-explore" class="space-y-3">
		<h2 id="home-explore" class="text-lg font-semibold">Explore</h2>
		<ul class="grid grid-cols-1 gap-3 sm:grid-cols-3">
			{#each explore as card (card.label)}
				<li class="flex">
					<LinkCard href={card.href} class="w-full">
						<card.icon class="mb-2 size-6 text-accent" />
						<p class="font-semibold">{card.label}</p>
						<p class="text-sm text-ink-muted">{card.text}</p>
					</LinkCard>
				</li>
			{/each}
		</ul>
	</section>
</div>
