<script lang="ts">
	import { page } from '$app/state';
	import { errorCopy } from '#lib/shell/error-copy.ts';
	import ErrorView from '#lib/shell/ErrorView.svelte';
	import Wordmark from '#lib/shell/Wordmark.svelte';

	// Errors outside the shell, such as the guard failing to reach the server
	const copy = $derived(errorCopy({ status: page.status, code: page.error?.code }));
</script>

<svelte:head>
	<title>{copy.title} · OpenLadder</title>
</svelte:head>

<main id="content" tabindex="-1" class="mx-auto w-full max-w-md px-4 py-10 outline-none md:py-16">
	<p class="mb-6 text-2xl"><Wordmark /></p>
	<ErrorView {copy} />
</main>
