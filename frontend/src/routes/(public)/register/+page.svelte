<script lang="ts">
	import { href } from '#lib/nav.ts';
</script>

<svelte:head>
	<title>Create an account · OpenLadder</title>
</svelte:head>

<div class="space-y-4">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight">Create an account</h1>
	<p class="text-ink-muted">
		Registration is coming soon.
		<a class="text-accent underline underline-offset-2" href={href.login()}>Sign in</a>
		instead.
	</p>
</div>
