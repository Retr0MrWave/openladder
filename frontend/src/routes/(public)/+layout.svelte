<script lang="ts">
	import SiteFooter from '#lib/shell/SiteFooter.svelte';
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
	<SiteFooter class="mt-auto w-full max-w-sm pt-10" />
</div>
