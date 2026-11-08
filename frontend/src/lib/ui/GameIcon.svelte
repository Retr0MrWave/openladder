<script lang="ts">
	import Users from '@lucide/svelte/icons/users';
	import { iconCssUrl, iconInitial } from './icons';

	type Props = {
		/** The key from the API. An unknown key or `null` falls back by `kind`. */
		icon: string | null;
		kind?: 'game' | 'queue';
		/** The game or queue's name, for the letter tile. */
		name: string;
	};

	let { icon, kind = 'game', name }: Props = $props();

	const image = $derived(iconCssUrl(icon));
</script>

<!-- Decorative: the name is always next to it -->
<span
	aria-hidden="true"
	class="inline-flex size-10 shrink-0 items-center justify-center rounded-lg bg-surface-2 text-ink"
>
	{#if image}
		<span class="mask size-7" style:--icon={image}></span>
	{:else if kind === 'queue'}
		<Users class="size-6" />
	{:else}
		<span class="text-lg font-bold">{iconInitial(name)}</span>
	{/if}
</span>

<style>
	/* -webkit-mask for Chrome before 120 */
	.mask {
		background: currentColor;
		-webkit-mask: var(--icon) center / contain no-repeat;
		mask: var(--icon) center / contain no-repeat;
	}
</style>
