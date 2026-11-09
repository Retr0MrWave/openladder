<script lang="ts">
	import { messages } from '#lib/api/messages.ts';
	import type { ApiProblem } from '#lib/api/result.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';

	type Props = {
		/** Why the last submit failed. Errors in one field show under it, not here. */
		problem: ApiProblem | null;
		/** Reloads the page, for a CSRF failure the transport's retry couldn't fix. */
		reload?: () => void;
	};

	let { problem, reload = () => location.reload() }: Props = $props();

	const lines = $derived.by(() => {
		if (!problem || problem.code === 'aborted') return [];
		if (problem.code === 'validation_error') return problem.form;
		return [messages[problem.code]];
	});
</script>

{#snippet reloadAction()}
	<Button onclick={reload}>Reload</Button>
{/snippet}

{#if problem && lines.length > 0}
	<Alert
		tone="danger"
		title={problem.code === 'invalid_credentials' ? lines[0] : undefined}
		action={problem.code === 'csrf_failed' ? reloadAction : undefined}
	>
		{#if problem.code === 'invalid_credentials'}
			Usernames are case-sensitive.
		{:else if lines.length === 1}
			{lines[0]}
		{:else}
			<ul class="list-disc pl-5">
				{#each lines as line, index (index)}<li>{line}</li>{/each}
			</ul>
		{/if}
	</Alert>
{/if}
