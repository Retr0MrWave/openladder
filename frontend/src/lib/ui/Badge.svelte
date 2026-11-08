<script lang="ts" module>
	export type Tone = 'neutral' | 'accent' | 'success' | 'warning' | 'danger';

	const TONES: Record<Tone, string> = {
		neutral: 'bg-surface-2 text-ink-muted',
		accent: 'bg-accent-soft text-accent-soft-ink',
		success: 'bg-success-soft text-success-soft-ink',
		warning: 'bg-warning-soft text-warning-soft-ink',
		danger: 'bg-danger-soft text-danger-soft-ink'
	};
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';
	import type { HTMLAttributes } from 'svelte/elements';

	type Props = HTMLAttributes<HTMLSpanElement> & { tone?: Tone; children: Snippet };

	let { tone = 'neutral', class: className, children, ...rest }: Props = $props();
</script>

<span
	{...rest}
	class={[
		'inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-semibold',
		TONES[tone],
		className
	]}
>
	{@render children()}
</span>
