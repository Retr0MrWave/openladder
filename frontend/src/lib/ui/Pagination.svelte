<script lang="ts">
	import Button from './Button.svelte';

	type Props = {
		page: number;
		numPages: number;
		/** The link to a page, such as `(page) => href.history({ page })`. */
		href: (page: number) => string;
	};

	let { page, numPages, href }: Props = $props();
</script>

{#snippet end(label: string)}
	<span class="inline-flex min-h-11 items-center px-4 font-semibold text-ink-muted opacity-60">
		{label}
	</span>
{/snippet}

{#if numPages > 1}
	<!-- Wraps at large text sizes rather than scrolling sideways -->
	<nav aria-label="Pagination" class="flex flex-wrap items-center justify-between gap-2">
		{#if page > 1}
			<!-- From a page past the end, such as a stale link, back to the last one -->
			<Button href={href(Math.min(page - 1, numPages))} rel="prev">Previous</Button>
		{:else}
			{@render end('Previous')}
		{/if}
		<span aria-current="page" class="text-sm text-ink-muted tabular-nums">
			Page {page} of {numPages}
		</span>
		{#if page < numPages}
			<Button href={href(page + 1)} rel="next">Next</Button>
		{:else}
			{@render end('Next')}
		{/if}
	</nav>
{/if}
