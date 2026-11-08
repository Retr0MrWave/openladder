<script lang="ts">
	import type { Component, ComponentProps } from 'svelte';
	import Button from './Button.svelte';

	type Props = Omit<ComponentProps<typeof Button>, 'size' | 'children' | 'loadingLabel'> & {
		/** The accessible name: an icon alone has none. */
		label: string;
		icon: Component<{ class?: string }>;
	};

	let { label, icon: Icon, variant = 'ghost', ref = $bindable(null), ...rest }: Props = $props();
</script>

<Button {...rest} {variant} bind:ref size="icon" aria-label={label}>
	<Icon class="size-6" />
</Button>
