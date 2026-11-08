<script lang="ts">
	import type { Component, Snippet } from 'svelte';

	type Props = {
		icon: Component<{ class?: string }>;
		title: string;
		/** More detail, in one sentence. */
		children?: Snippet;
		/** At most one action. */
		action?: Snippet;
	};

	let { icon: Icon, title, children, action }: Props = $props();
</script>

<div class="flex flex-col items-center gap-3 px-4 py-8 text-center">
	<Icon class="size-8 text-ink-muted" />
	<p class="font-semibold">{title}</p>
	{#if children}<div class="text-sm text-ink-muted">{@render children()}</div>{/if}
	{#if action}{@render action()}{/if}
</div>
