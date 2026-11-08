<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLAttributes } from 'svelte/elements';

	type Props = HTMLAttributes<HTMLDivElement> & { children: Snippet };

	let { class: className, children, ...rest }: Props = $props();
</script>

<div {...rest} class={['rounded-xl border border-line bg-surface p-4 md:p-5', className]}>
	{@render children()}
</div>
