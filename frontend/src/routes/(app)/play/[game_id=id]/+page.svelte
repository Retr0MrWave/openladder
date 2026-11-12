<script lang="ts">
	import QueuePicker from '#lib/play/QueuePicker.svelte';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<PageTitle text="Play {data.game.name}" />

<div class="mx-auto max-w-3xl">
	<!-- Kit keeps this page when only the game changes: a new picker forgets the last one's state -->
	{#key data.game.id}
		<QueuePicker game={data.game} />
	{/key}
</div>
