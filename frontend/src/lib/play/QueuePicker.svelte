<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import Users from '@lucide/svelte/icons/users';
	import { tick } from 'svelte';
	import { invalidate } from '$app/navigation';
	import type { GameOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import { queue as appQueue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import QueueCard from './QueueCard.svelte';

	type Props = {
		game: GameOut;
		store?: QueueStore;
		/** Overrides the browser's own online state, for specs. */
		offline?: boolean;
	};

	let { game, store = appQueue, offline }: Props = $props();

	/** A queue was deleted after the page loaded. The alert stays when the reload removes its card. */
	let gone = $state(false);

	const currentMatchId = $derived(store.currentMatchId);

	async function queueGone() {
		gone = true;
		await invalidate('app:data');
		// The reload took the card away, and the button that had focus with it
		await tick();
		if (!document.activeElement || document.activeElement === document.body) {
			await focusAfterSwap();
		}
	}
</script>

<div class="space-y-6">
	<div class="flex items-start gap-3">
		<GameIcon icon={game.icon} name={game.name} />
		<div class="min-w-0 flex-1 space-y-1 wrap-break-word">
			<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">
				Choose a queue for {game.name}
			</h1>
			<p class="flex flex-wrap items-center gap-x-2">
				{#if game.my_rating !== null}<span class="text-ink-muted">Your rating</span>{/if}
				<RatingValue value={game.my_rating} provisional={game.my_rating_provisional} />
			</p>
			<a
				href={href.gameStats(game.id)}
				class="inline-flex min-h-11 max-w-full items-center gap-1 font-semibold text-accent"
			>
				<span class="min-w-0">Stats for {game.name}</span><ChevronRight
					class="size-5 shrink-0"
				/>
			</a>
		</div>
	</div>

	{#if currentMatchId !== null}
		<!-- Searching during an unfinished match is allowed, but the match still needs a result -->
		<Alert tone="accent">
			You have an unfinished match. Report it so your rating updates.
			{#snippet action()}
				<Button href={href.match(currentMatchId)}>Open match</Button>
			{/snippet}
		</Alert>
	{/if}

	{#if gone}<Alert tone="danger">That queue no longer exists.</Alert>{/if}

	{#if game.queues.length > 0}
		<ul class="grid grid-cols-1 gap-3 sm:grid-cols-2">
			{#each game.queues as item (item.id)}
				<li class="flex">
					<QueueCard queue={item} {store} {offline} ongone={queueGone} />
				</li>
			{/each}
		</ul>
	{:else}
		<EmptyState icon={Users} title="This game has no queues yet." />
	{/if}
</div>
