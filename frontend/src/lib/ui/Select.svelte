<script lang="ts" generics="T">
	import ChevronDown from '@lucide/svelte/icons/chevron-down';
	import type { Snippet } from 'svelte';
	import type { HTMLSelectAttributes } from 'svelte/elements';
	import { fieldAttributes } from './Field.svelte';

	type Props = Omit<HTMLSelectAttributes, 'value' | 'disabled' | 'bind:value' | 'children'> & {
		value?: T;
		ref?: HTMLSelectElement | null;
		/** The `<option>`s. */
		children: Snippet;
	};

	let {
		value = $bindable(),
		ref = $bindable(null),
		id,
		class: className,
		'aria-describedby': describedBy,
		children,
		...rest
	}: Props = $props();

	const wired = fieldAttributes(() => ({ id, describedBy }));
</script>

<div class={['relative', className]}>
	<select
		{...rest}
		bind:this={ref}
		bind:value
		id={wired.id}
		aria-describedby={wired['aria-describedby']}
		aria-invalid={wired['aria-invalid']}
		class="min-h-11 w-full appearance-none rounded-lg border border-control bg-surface py-2 pr-10 pl-3 text-base text-ink aria-invalid:border-danger aria-invalid:ring-1 aria-invalid:ring-danger"
	>
		{@render children()}
	</select>
	<ChevronDown
		class="pointer-events-none absolute top-1/2 right-3 size-5 -translate-y-1/2 text-ink-muted"
	/>
</div>
