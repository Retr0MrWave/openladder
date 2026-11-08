<script lang="ts">
	import { page } from '$app/state';
	import { errorCopy } from '#lib/shell/error-copy.ts';
	import ErrorView from '#lib/shell/ErrorView.svelte';
	import PageTitle from '#lib/shell/PageTitle.svelte';

	// Errors inside the shell, which stays usable around them. Each page's 404 has its own copy
	const copy = $derived(
		errorCopy({ status: page.status, code: page.error?.code, routeId: page.route.id })
	);
</script>

<PageTitle text={copy.title} />

<div class="mx-auto max-w-3xl">
	<ErrorView {copy} />
</div>
