<script lang="ts">
	import { PUBLIC_SOURCE_URL } from '$app/env/public';
	import Wordmark from '#lib/shell/Wordmark.svelte';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
</script>

<div class="flex min-h-dvh flex-col items-center px-4 py-10 md:py-16">
	<main id="content" tabindex="-1" class="w-full max-w-sm outline-none">
		<p class="mb-6 text-center text-2xl"><Wordmark /></p>
		<div class="rounded-xl border border-line bg-surface p-4 md:p-5">
			{@render children()}
		</div>
	</main>
	<footer class="mt-auto pt-10 text-sm text-ink-muted">
		<a
			class="inline-flex min-h-11 items-center underline underline-offset-2"
			href={PUBLIC_SOURCE_URL}
			rel="external">Source code</a
		>
	</footer>
</div>
