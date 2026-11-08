<script lang="ts">
	import ChevronRight from '@lucide/svelte/icons/chevron-right';
	import type { Snippet } from 'svelte';
	import type { HTMLAnchorAttributes } from 'svelte/elements';

	type Props = Omit<HTMLAnchorAttributes, 'href'> & {
		/** A resolved path, such as an `href.*()` value. */
		href: string;
		children: Snippet;
	};

	let { href, class: className, children, ...rest }: Props = $props();

	// `min-w-0` lets it shrink in a grid or flex row, and long names wrap, so large text never
	// scrolls the page sideways
	const card =
		'group flex min-w-0 items-center gap-3 rounded-xl border border-line bg-surface p-4 transition-colors duration-150 hover:bg-surface-2 active:bg-surface-2 md:p-5';
</script>

<!-- The whole card is one link: one target, one focus ring -->
<!-- eslint-disable-next-line svelte/no-navigation-without-resolve -- the caller resolved it -->
<a {href} {...rest} class={[card, className]}>
	<div class="min-w-0 flex-1 wrap-break-word">{@render children()}</div>
	<ChevronRight
		class="size-5 shrink-0 text-ink-muted transition-transform duration-150 motion-safe:group-hover:translate-x-0.5"
	/>
</a>
