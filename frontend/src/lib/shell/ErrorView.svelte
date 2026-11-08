<script lang="ts">
	import { refreshAll } from '$app/navigation';
	import { href } from '#lib/nav.ts';
	import Button from '#lib/ui/Button.svelte';
	import type { ErrorCopy } from './error-copy.ts';

	type Props = { copy: ErrorCopy };

	let { copy }: Props = $props();

	let retrying = $state(false);

	async function retry() {
		retrying = true;
		try {
			await refreshAll();
		} finally {
			retrying = false;
		}
	}
</script>

<div class="space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">{copy.title}</h1>
	{#if copy.text}<p class="text-ink-muted">{copy.text}</p>{/if}
	<div class="flex flex-wrap gap-3">
		{#if copy.retry}
			<Button
				variant="primary"
				loading={retrying}
				loadingLabel="Trying again…"
				onclick={retry}
			>
				Try again
			</Button>
		{/if}
		{#if copy.back}
			<Button variant={copy.retry ? 'secondary' : 'primary'} href={href[copy.back.to]()}>
				{copy.back.label}
			</Button>
		{/if}
		<Button href={href.home()}>Home</Button>
	</div>
</div>
