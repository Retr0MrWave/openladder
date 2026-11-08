<script lang="ts">
	import ConfirmDialog from '../ConfirmDialog.svelte';

	type Props = {
		onconfirm: () => void | Promise<void>;
		tone?: 'primary' | 'danger';
		useReturnFocus?: boolean;
	};

	let { onconfirm, tone, useReturnFocus = false }: Props = $props();

	let open = $state(false);
	let fallback = $state<HTMLElement | null>(null);
</script>

<button onclick={() => (open = true)}>Open</button>
<button bind:this={fallback}>Fallback</button>
<span data-testid="open">{open}</span>

<ConfirmDialog
	bind:open
	title="Reject 11 – 7?"
	confirmLabel="Reject"
	{tone}
	{onconfirm}
	returnFocus={useReturnFocus ? () => fallback : undefined}
>
	The score is cleared for everyone.
</ConfirmDialog>
