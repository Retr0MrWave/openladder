<script lang="ts">
	import type { QueueRefOut } from '#lib/api/client.ts';
	import ConfirmDialog from '#lib/ui/ConfirmDialog.svelte';
	import { queueLabel } from '#lib/ui/QueueLabel.svelte';

	type Props = {
		open: boolean;
		/** The search that signing out would stop. */
		queue: QueueRefOut | null;
		onconfirm: () => Promise<void>;
		returnFocus: () => HTMLElement | null;
	};

	let { open = $bindable(false), queue, onconfirm, returnFocus }: Props = $props();
</script>

<!-- Signing out keeps the ticket, so without this the user could be matched after leaving -->
<ConfirmDialog
	bind:open
	title="Stop searching and sign out?"
	confirmLabel="Stop and sign out"
	tone="danger"
	{onconfirm}
	{returnFocus}
>
	{#if queue}You're searching for {queueLabel(queue)}.{:else}You're searching for a match.{/if}
</ConfirmDialog>
