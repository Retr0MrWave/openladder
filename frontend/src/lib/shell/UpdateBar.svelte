<script lang="ts">
	import { updated } from '$app/state';
	import Button from '#lib/ui/Button.svelte';

	type Props = {
		/** Default: reloads the page. Specs pass a fake, since `location.reload` can't be stubbed. */
		reload?: () => void;
	};

	let { reload = () => location.reload() }: Props = $props();
</script>

<!-- Kit checks for a new deploy every hour, and on focus -->
{#if updated.current}
	<div class="bg-accent-soft px-4 py-2 text-accent-soft-ink">
		<div class="mx-auto flex max-w-5xl flex-wrap items-center justify-center gap-x-4 gap-y-1">
			<p class="text-sm">A new version of OpenLadder is available.</p>
			<Button variant="ghost" onclick={reload}>Reload</Button>
		</div>
	</div>
{/if}
