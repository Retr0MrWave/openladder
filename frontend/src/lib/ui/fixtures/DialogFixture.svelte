<script lang="ts">
	import ConfirmDialog from '../ConfirmDialog.svelte';

	type Props = {
		onconfirm: () => void | Promise<void>;
		tone?: 'primary' | 'danger';
		/** `fallback`: the Fallback button; `missing`: a target that has gone. */
		returnFocus?: 'fallback' | 'missing';
		/** Confirming removes the opener, as an action that swaps its panel does. */
		swapOnConfirm?: boolean;
	};

	let { onconfirm, tone, returnFocus, swapOnConfirm = false }: Props = $props();

	let open = $state(false);
	let swapped = $state(false);
	let fallback = $state<HTMLElement | null>(null);

	const targets = { fallback: () => fallback, missing: () => null };

	async function confirm() {
		await onconfirm();
		if (swapOnConfirm) swapped = true;
	}
</script>

<h1 tabindex="-1">Match</h1>
{#if !swapped}<button onclick={() => (open = true)}>Open</button>{/if}
<button bind:this={fallback}>Fallback</button>
<span data-testid="open">{open}</span>

<ConfirmDialog
	bind:open
	title="Reject 11 – 7?"
	confirmLabel="Reject"
	{tone}
	onconfirm={confirm}
	returnFocus={returnFocus && targets[returnFocus]}
>
	The score is cleared for everyone.
</ConfirmDialog>
