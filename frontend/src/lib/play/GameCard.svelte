<script lang="ts">
	import type { GameOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import { queue as appQueue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Badge from '#lib/ui/Badge.svelte';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';

	type Props = { game: GameOut; store?: QueueStore };

	let { game, store = appQueue }: Props = $props();

	const playable = $derived(game.queues.length > 0);
	/** Whether my search, running or paused, is in one of this game's queues. */
	const search = $derived(
		store.ticket?.queue.game.id === game.id
			? store.ticket.is_active
				? 'active'
				: 'paused'
			: null
	);
</script>

{#snippet content()}
	<div class="flex items-center gap-3">
		<GameIcon icon={game.icon} name={game.name} />
		<div class="min-w-0 flex-1 space-y-1">
			<p class="flex flex-wrap items-center gap-x-2 gap-y-1">
				<!-- min-w-0, so a long name wraps instead of widening the page -->
				<span class="min-w-0 text-lg font-semibold">{game.name}</span>
				{#if search === 'active'}
					<Badge tone="accent">Searching</Badge>
				{:else if search === 'paused'}
					<Badge tone="warning">Search paused</Badge>
				{/if}
			</p>
			<p class="flex flex-wrap items-center gap-x-2 text-sm">
				{#if game.my_rating !== null}<span class="text-ink-muted">Your rating</span>{/if}
				<RatingValue value={game.my_rating} provisional={game.my_rating_provisional} />
			</p>
			<p class="text-sm text-ink-muted">
				{playable ? game.queues.map((queue) => queue.name).join(' · ') : 'No queues yet'}
			</p>
		</div>
	</div>
{/snippet}

<!-- A game without queues has nothing to choose: dimmed, and not a link -->
{#if playable}
	<LinkCard href={href.game(game.id)} class="w-full">{@render content()}</LinkCard>
{:else}
	<div
		class="w-full min-w-0 rounded-xl border border-dashed border-line p-4 wrap-break-word text-ink-muted md:p-5"
	>
		{@render content()}
	</div>
{/if}
