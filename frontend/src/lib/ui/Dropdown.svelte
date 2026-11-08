<script lang="ts">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import type { Snippet } from 'svelte';
	import Button from './Button.svelte';

	type Props = {
		/** The trigger's accessible name. It must contain any text the trigger shows. */
		label: string;
		trigger: Snippet;
		/** Ordinary links and buttons, in tab order. It gets a `close` that returns to the trigger. */
		panel: Snippet<[close: () => void]>;
		triggerRef?: HTMLElement | null;
	};

	let { label, trigger, panel, triggerRef = $bindable(null) }: Props = $props();

	const uid = $props.id();

	let root = $state<HTMLElement | null>(null);
	let open = $state(false);

	function close() {
		open = false;
		triggerRef?.focus();
	}

	function onkeydown(event: KeyboardEvent) {
		if (open && event.key === 'Escape') close();
	}

	function onpointerdown(event: PointerEvent) {
		if (event.target instanceof Node && !root?.contains(event.target)) open = false;
	}

	function onfocusout(event: FocusEvent) {
		// No related target means focus left the page, or a click landed on plain text inside
		if (event.relatedTarget instanceof Node && !root?.contains(event.relatedTarget))
			open = false;
	}
</script>

<svelte:document {onkeydown} {onpointerdown} />

<!-- A disclosure, not role="menu": its items stay ordinary links and buttons -->
<div bind:this={root} class="relative inline-block" {onfocusout}>
	<Button
		variant="ghost"
		bind:ref={triggerRef}
		aria-label={label}
		aria-expanded={open}
		aria-controls={open ? uid : undefined}
		onclick={() => (open = !open)}
	>
		{@render trigger()}
		<ChevronDown class={['size-5', open && 'rotate-180']} />
	</Button>
	{#if open}
		<div
			id={uid}
			class="absolute top-full right-0 z-50 mt-2 w-56 max-w-[calc(100vw-2rem)] rounded-xl border border-line bg-surface p-2 shadow-sm"
		>
			{@render panel(close)}
		</div>
	{/if}
</div>
