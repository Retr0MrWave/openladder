<script lang="ts" module>
	import { formatDelta } from '#lib/format.ts';

	function shown(value: number) {
		if (value === 0) return formatDelta(value);
		return `${formatDelta(value)} ${value > 0 ? '▲' : '▼'}`;
	}

	function spoken(value: number) {
		if (value === 0) return 'no change';
		return value > 0 ? `up ${value}` : `down ${-value}`;
	}
</script>

<script lang="ts">
	type Props = {
		/** `null` for a match rated before the data for a change was stored. */
		value: number | null;
	};

	let { value }: Props = $props();
</script>

{#if value === null}
	<span class="text-ink-muted">
		<span aria-hidden="true">—</span>
		<span class="sr-only">unknown</span>
	</span>
{:else}
	<span
		class={[
			'font-medium whitespace-nowrap tabular-nums',
			value > 0 && 'text-success',
			value < 0 && 'text-danger',
			value === 0 && 'text-ink-muted'
		]}
	>
		<span aria-hidden="true">{shown(value)}</span>
		<span class="sr-only">{spoken(value)}</span>
	</span>
{/if}
