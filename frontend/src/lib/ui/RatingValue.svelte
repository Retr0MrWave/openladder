<script lang="ts">
	import { SETTLE_MATCHES } from '#lib/format.ts';
	import Badge from './Badge.svelte';

	type Props = {
		value: number | null;
		/** `null` means the source doesn't say, which shows no badge. */
		provisional?: boolean | null;
		size?: 'md' | 'lg';
	};

	let { value, provisional = null, size = 'md' }: Props = $props();

	const explanation = `This rating is still settling. It counts for rank after about ${SETTLE_MATCHES} matches.`;
</script>

{#if value === null}
	<span class="text-ink-muted">No rating yet</span>
{:else}
	<span class="inline-flex flex-wrap items-center gap-x-2 gap-y-1">
		<span
			class={[
				'tabular-nums',
				size === 'lg' ? 'text-3xl font-bold md:text-4xl' : 'font-semibold'
			]}
		>
			{value}
		</span>
		{#if provisional}
			<!-- The title is for a mouse; touch and screen readers can't rely on it -->
			<Badge tone="warning" title={explanation}>
				Provisional<span class="sr-only">. {explanation}</span>
			</Badge>
		{/if}
	</span>
{/if}
