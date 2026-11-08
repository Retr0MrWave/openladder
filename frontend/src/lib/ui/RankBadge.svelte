<script lang="ts" module>
	const MEDALS: Record<number, { name: string; classes: string }> = {
		1: { name: 'gold', classes: 'bg-medal-gold' },
		2: { name: 'silver', classes: 'bg-medal-silver' },
		3: { name: 'bronze', classes: 'bg-medal-bronze' }
	};
</script>

<script lang="ts">
	import Badge from './Badge.svelte';

	type Props = {
		/** `null` for a provisional player, who has no rank yet. */
		rank: number | null;
	};

	let { rank }: Props = $props();

	const medal = $derived(rank === null ? undefined : MEDALS[rank]);
</script>

{#if rank === null}
	<Badge tone="warning">Provisional</Badge>
{:else if medal}
	<span
		class={[
			'inline-flex rounded-full px-2 py-0.5 text-sm font-bold text-on-medal tabular-nums',
			medal.classes
		]}
	>
		#{rank}<span class="sr-only">, {medal.name}</span>
	</span>
{:else}
	<span class="px-2 py-0.5 text-sm font-semibold tabular-nums">#{rank}</span>
{/if}
