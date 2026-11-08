<script lang="ts">
	import type { Snippet } from 'svelte';
	import Button from './Button.svelte';
	import { focusAfterSwap } from './focus';

	type Props = {
		title: string;
		/** The body: what confirming will do. */
		children: Snippet;
		confirmLabel: string;
		cancelLabel?: string;
		tone?: 'primary' | 'danger';
		open?: boolean;
		/** Runs on confirm. A returned promise keeps the dialog open, busy, until it settles. */
		onconfirm: () => void | Promise<void>;
		/**
		 * Where focus goes on closing: for an opener that may be gone, such as a dropdown item,
		 * or for the control an action swaps in. It is looked up once the dialog has closed, so
		 * the swap has rendered. Without it the browser returns focus to the element that had it
		 * before. Either way, a target that has gone falls back to the page's `h1`.
		 */
		returnFocus?: () => HTMLElement | null;
	};

	let {
		title,
		children,
		confirmLabel,
		cancelLabel = 'Cancel',
		tone = 'primary',
		open = $bindable(false),
		onconfirm,
		returnFocus
	}: Props = $props();

	const uid = $props.id();
	const titleId = `${uid}-title`;
	const bodyId = `${uid}-body`;

	let dialog = $state<HTMLDialogElement | null>(null);
	let busy = $state(false);

	$effect(() => {
		if (open && !dialog?.open) dialog?.showModal();
		else if (!open && dialog?.open) dialog.close();
	});

	async function confirm() {
		busy = true;
		try {
			await onconfirm();
		} finally {
			busy = false;
			open = false;
		}
	}

	function closed() {
		open = false;
		// By now the browser has returned focus to the opener, unless the opener has gone: then
		// focus is still on the closed dialog's button, or on <body>
		const active = document.activeElement;
		const dropped = !active || active === document.body || Boolean(dialog?.contains(active));
		if (returnFocus || dropped) void focusAfterSwap(returnFocus);
	}
</script>

<!-- Native showModal() gives the focus trap, Escape and the inert background. Cancel comes first,
	so the safe choice has focus when the dialog opens -->
<dialog
	bind:this={dialog}
	aria-labelledby={titleId}
	aria-describedby={bodyId}
	oncancel={(event) => {
		if (busy) event.preventDefault();
	}}
	onclose={closed}
	class="m-auto w-[calc(100%-2rem)] max-w-sm rounded-xl border border-line bg-surface p-4 text-ink shadow-sm md:p-5"
>
	<h2 id={titleId} class="text-lg font-semibold">{title}</h2>
	<div id={bodyId} class="mt-2 text-ink-muted">{@render children()}</div>
	<div class="mt-4 flex flex-wrap justify-end gap-2">
		<Button aria-disabled={busy} onclick={() => (open = false)}>{cancelLabel}</Button>
		<Button variant={tone} loading={busy} onclick={confirm}>{confirmLabel}</Button>
	</div>
</dialog>
