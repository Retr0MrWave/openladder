<script lang="ts">
	import { page } from '$app/state';
	import { messages } from '#lib/api/messages.ts';
	import { safeNext } from '#lib/nav.ts';
	import Alert from '#lib/ui/Alert.svelte';

	// A stand-in until the sign-in form exists: the admin's login sets the same session cookie,
	// and its `next` brings the user back here
	const next = $derived(safeNext(page.url.searchParams.get('next')));
	const adminLogin = $derived(`/admin/login/?${new URLSearchParams({ next })}`);
	const expired = $derived(page.url.searchParams.get('reason') === 'expired');
	const signedOut = $derived(page.url.searchParams.has('signed_out'));
</script>

<svelte:head>
	<title>Sign in · OpenLadder</title>
</svelte:head>

<div class="space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight">Sign in</h1>
	{#if expired}
		<Alert tone="warning">{messages.unauthorized}</Alert>
	{:else if signedOut}
		<Alert tone="success">You've signed out.</Alert>
	{/if}
	<p class="text-ink-muted">
		Sign-in is coming soon. For now, sign in at
		<!-- A Django page, not a route of this app, so the browser loads it -->
		<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -->
		<a class="text-accent underline underline-offset-2" href={adminLogin} data-sveltekit-reload
			>/admin/login/</a
		>
		with a staff account, then come back.
	</p>
</div>
