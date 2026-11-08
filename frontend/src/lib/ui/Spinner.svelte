<script lang="ts">
	import LoaderCircle from '@lucide/svelte/icons/loader-circle';

	type Props = {
		/** Read by screen readers. Empty when the surroundings already say what is happening. */
		label?: string;
		class?: string;
	};

	let { label = 'Loading', class: className }: Props = $props();
</script>

<span class={['inline-flex', className]}>
	<LoaderCircle class="size-5 motion-safe:animate-spin" />
	{#if label}<span class="sr-only">{label}</span>{/if}
</span>
