<script lang="ts" module>
	import CircleAlert from '@lucide/svelte/icons/circle-alert';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import Info from '@lucide/svelte/icons/info';
	import TriangleAlert from '@lucide/svelte/icons/triangle-alert';
	import type { Component } from 'svelte';
	import type { Tone } from './Badge.svelte';

	/** The look of a message in each tone; the icon means colour never carries the meaning alone. */
	export const MESSAGE_TONES: Record<
		Tone,
		{ classes: string; icon: Component<{ class?: string }> }
	> = {
		neutral: { classes: 'bg-surface-2 text-ink', icon: Info },
		accent: { classes: 'bg-accent-soft text-accent-soft-ink', icon: Info },
		success: { classes: 'bg-success-soft text-success-soft-ink', icon: CircleCheck },
		warning: { classes: 'bg-warning-soft text-warning-soft-ink', icon: TriangleAlert },
		danger: { classes: 'bg-danger-soft text-danger-soft-ink', icon: CircleAlert }
	};
</script>

<script lang="ts">
	import type { Snippet } from 'svelte';

	type Props = {
		/** `danger` is an error, announced at once; anything else is a polite notice. */
		tone: Tone;
		title?: string;
		/** A button or link next to the message, such as Reload. */
		action?: Snippet;
		children: Snippet;
	};

	let { tone, title, action, children }: Props = $props();

	const style = $derived(MESSAGE_TONES[tone]);
</script>

<div
	role={tone === 'danger' ? 'alert' : 'status'}
	class={['flex flex-wrap items-start gap-3 rounded-lg p-3', style.classes]}
>
	<style.icon class="mt-0.5 size-5 shrink-0" />
	<div class="min-w-0 flex-1 basis-48">
		{#if title}<p class="font-semibold">{title}</p>{/if}
		<div class="text-sm">{@render children()}</div>
	</div>
	{#if action}<div class="shrink-0">{@render action()}</div>{/if}
</div>
