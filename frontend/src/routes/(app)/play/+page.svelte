<script lang="ts">
	import Gamepad2 from '@lucide/svelte/icons/gamepad-2';
	import GameCard from '#lib/play/GameCard.svelte';
	import QueuePicker from '#lib/play/QueuePicker.svelte';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	// With a single game there is nothing to choose: its queues come straight away
	const only = $derived(data.games.length === 1 ? data.games[0] : null);
</script>

<PageTitle text="Play" />

<div class="mx-auto max-w-3xl space-y-6">
	{#if only}
		{#key only.id}
			<QueuePicker game={only} />
		{/key}
	{:else}
		<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">Choose a game</h1>
		{#if data.games.length > 0}
			<ul class="grid grid-cols-1 gap-3 sm:grid-cols-2">
				{#each data.games as game (game.id)}
					<li class="flex"><GameCard {game} /></li>
				{/each}
			</ul>
		{:else}
			<EmptyState icon={Gamepad2} title="No games yet.">
				An admin can add games in the admin.
			</EmptyState>
		{/if}
	{/if}
</div>
