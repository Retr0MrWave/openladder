<script lang="ts">
	import { page } from '$app/state';
	import RegisterForm from '#lib/auth/RegisterForm.svelte';
	import { href, safeNext, withQuery } from '#lib/nav.ts';

	const next = $derived(page.url.searchParams.get('next') || null);

	/** `next` for the link to sign-in, once it is known to be safe; Home needs none. */
	const keptNext = $derived.by(() => {
		const path = safeNext(next);
		return path === href.home() ? undefined : path;
	});
</script>

<svelte:head>
	<title>Create an account · OpenLadder</title>
</svelte:head>

<div class="space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight">Create an account</h1>

	<RegisterForm {next} />

	<p class="text-ink-muted">
		Already have an account?
		<a
			class="inline-flex min-h-11 items-center font-semibold text-accent underline underline-offset-2"
			href={withQuery(href.login(), { next: keptNext })}>Sign in</a
		>
	</p>
</div>
