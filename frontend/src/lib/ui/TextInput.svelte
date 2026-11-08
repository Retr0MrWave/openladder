<script lang="ts" module>
	export type InputScale = 'md' | 'score';

	const SCALES: Record<InputScale, string> = {
		md: 'min-h-11 px-3 text-base',
		score: 'min-h-20 px-2 text-center text-5xl font-extrabold tabular-nums'
	};
</script>

<script lang="ts">
	import type { HTMLInputAttributes } from 'svelte/elements';
	import { fieldAttributes } from './Field.svelte';

	type Props = Omit<HTMLInputAttributes, 'value' | 'disabled' | 'bind:value'> & {
		value?: string;
		/** `score` is for numbers read at arm's length. */
		scale?: InputScale;
		ref?: HTMLInputElement | null;
	};

	let {
		value = $bindable(''),
		scale = 'md',
		ref = $bindable(null),
		id,
		class: className,
		'aria-describedby': describedBy,
		...rest
	}: Props = $props();

	const wired = fieldAttributes(() => ({ id, describedBy }));
</script>

<!-- `type` comes through the spread, because PasswordInput changes it -->
<input
	{...rest}
	bind:this={ref}
	bind:value
	id={wired.id}
	aria-describedby={wired['aria-describedby']}
	aria-invalid={wired['aria-invalid']}
	class={[
		'w-full rounded-lg border border-control bg-surface text-ink placeholder:text-ink-muted aria-invalid:border-danger aria-invalid:ring-1 aria-invalid:ring-danger',
		SCALES[scale],
		className
	]}
/>
