<script lang="ts">
	import X from '@lucide/svelte/icons/x';
	import { MESSAGE_TONES } from './Alert.svelte';
	import Button from './Button.svelte';
	import { focusAfterSwap } from './focus';
	import IconButton from './IconButton.svelte';
	import { toasts, type Toast } from './toast.svelte.ts';

	let list = $state<HTMLElement | null>(null);
	let hovering = $state(false);
	let focused = $state(false);

	$effect(() => {
		if (hovering || focused) toasts.pause();
		else toasts.resume();
	});

	// A removed element sends no pointerleave or focusout, which would leave the countdowns stopped
	$effect(() => {
		focused = toasts.items.length > 0 && Boolean(list?.contains(document.activeElement));
		if (toasts.items.length === 0) hovering = false;
	});

	function remove(item: Toast) {
		const hadFocus = list?.contains(document.activeElement);
		toasts.dismiss(item.id);
		if (hadFocus) void focusAfterSwap(() => list?.querySelector('button'));
	}

	function act(item: Toast) {
		item.action?.onclick();
		remove(item);
	}
</script>

<!-- The app renders this once. Screen readers hear about toasts from `announce()` -->
<ol
	bind:this={list}
	aria-label="Notifications"
	onpointerenter={() => (hovering = true)}
	onpointerleave={() => (hovering = false)}
	onfocusin={() => (focused = true)}
	onfocusout={(event) =>
		(focused =
			event.relatedTarget instanceof Node && Boolean(list?.contains(event.relatedTarget)))}
	class="fixed right-4 bottom-[calc(var(--ol-fixed-bottom,0px)+1rem)] left-4 z-50 flex flex-col gap-2 empty:hidden md:left-auto md:w-96"
>
	{#each toasts.items as item (item.id)}
		{@const style = MESSAGE_TONES[item.tone]}
		<li
			class={[
				'flex items-center gap-2 rounded-xl border border-line py-1 pr-1 pl-3 shadow-sm',
				style.classes
			]}
		>
			<style.icon class="size-5 shrink-0" />
			<p class="min-w-0 flex-1 py-2 text-sm">{item.message}</p>
			{#if item.action}
				<Button variant="ghost" onclick={() => act(item)}>{item.action.label}</Button>
			{/if}
			<IconButton icon={X} label="Dismiss" onclick={() => remove(item)} />
		</li>
	{/each}
</ol>
