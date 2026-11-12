<script lang="ts">
	import Circle from '@lucide/svelte/icons/circle';
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import { checkPassword } from './password-rules.ts';

	type Props = {
		password: string;
		/** For the password field's `aria-describedby`, which is how screen readers reach it. */
		id: string;
	};

	let { password, id }: Props = $props();

	const rules = $derived(checkPassword(password));

	// The icons show whether each rule is met; screen readers hear it. The text starts with a space:
	// Chrome's accessible descriptions add one before the hidden text anyway, but `textContent` doesn't
	const DONE = ' (done).';
	const NOT_YET = ' (not yet).';
</script>

<!-- Advice only, so ticking a rule while typing is never announced -->
<ul {id} aria-live="off" class="space-y-1 text-sm">
	{#each rules as rule (rule.id)}
		{@const Icon = rule.met ? CircleCheck : Circle}
		<li class={['flex items-center gap-2', rule.met ? 'text-success' : 'text-ink-muted']}>
			<Icon class="size-4 shrink-0" aria-hidden="true" />
			<span>{rule.label}<span class="sr-only">{rule.met ? DONE : NOT_YET}</span></span>
		</li>
	{/each}
</ul>
