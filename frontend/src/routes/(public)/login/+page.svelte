<script lang="ts">
	import { page } from '$app/state';
	import { messages } from '#lib/api/messages.ts';
	import LoginForm from '#lib/auth/LoginForm.svelte';
	import { href, safeNext } from '#lib/nav.ts';
	import Alert from '#lib/ui/Alert.svelte';

	const query = $derived(page.url.searchParams);
	const next = $derived(query.get('next') || null);
	const expired = $derived(query.get('reason') === 'expired');
	const signedOut = $derived(query.has('signed_out'));

	/** `next` for the link to registration, once it is known to be safe; Home needs none. */
	const keptNext = $derived.by(() => {
		const path = safeNext(next);
		return path === href.home() ? undefined : path;
	});
</script>

<svelte:head>
	<title>Sign in · OpenLadder</title>
</svelte:head>

<div class="space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight">Sign in</h1>

	{#if expired}
		<Alert tone="warning">{messages.unauthorized}</Alert>
	{:else if next}
		<Alert tone="accent">Please sign in to continue.</Alert>
	{:else if signedOut}
		<Alert tone="success">
			Thanks for playing, see you later! <span aria-hidden="true">👋</span>
		</Alert>
	{/if}

	<LoginForm {next} />

	<p class="text-ink-muted">
		Don't have an account?
		<a
			class="inline-flex min-h-11 items-center font-semibold text-accent underline underline-offset-2"
			href={href.register(keptNext)}>Create one</a
		>
	</p>
</div>
