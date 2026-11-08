<script lang="ts">
	import WifiOff from '@lucide/svelte/icons/wifi-off';
	import { online } from 'svelte/reactivity/window';
	import { announce } from '#lib/ui/announce.svelte.ts';

	type Props = {
		/** Overrides the browser's own online state, for specs. */
		offline?: boolean;
	};

	let { offline }: Props = $props();

	const shown = $derived(offline ?? online.current === false);

	// Only changes are announced: being online is the normal state
	let wasShown = false;
	$effect(() => {
		if (shown !== wasShown) {
			announce(
				shown ? "You're offline. We'll reconnect automatically." : "You're back online."
			);
			wasShown = shown;
		}
	});
</script>

{#if shown}
	<div class="bg-warning-soft px-4 py-2 text-sm text-warning-soft-ink">
		<p class="mx-auto flex max-w-5xl items-center justify-center gap-2 text-center">
			<WifiOff class="size-5 shrink-0" />
			You're offline. We'll reconnect automatically.
		</p>
	</div>
{/if}
