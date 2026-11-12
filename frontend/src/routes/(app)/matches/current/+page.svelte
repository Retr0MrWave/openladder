<script lang="ts">
	import Swords from '@lucide/svelte/icons/swords';
	import { href } from '#lib/nav.ts';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
</script>

<!-- The load redirects to the room when there is a match, so this page only says there isn't -->
<PageTitle text="Your match" />

<div class="mx-auto max-w-3xl space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">Your match</h1>
	<EmptyState icon={Swords} title="You're not in a match right now.">
		{#snippet action()}
			<Button variant="primary" href={href.play()}>Find a match</Button>
		{/snippet}
	</EmptyState>
</div>
