<script lang="ts">
	import type { ComponentProps } from 'svelte';
	import TextInput from './TextInput.svelte';

	/**
	 * `value` is the draft text; the caller parses and validates it. Never `type="number"`, where
	 * scrolling and locale quirks corrupt scores, and no `pattern` or `required`: the browser's
	 * validation bubble would block the submit event before the custom messages run.
	 */
	type Props = Omit<
		ComponentProps<typeof TextInput>,
		'type' | 'inputmode' | 'autocomplete' | 'pattern' | 'required'
	>;

	let {
		value = $bindable(''),
		ref = $bindable(null),
		class: className,
		...rest
	}: Props = $props();
</script>

<TextInput
	{...rest}
	bind:value
	bind:ref
	type="text"
	inputmode="numeric"
	autocomplete="off"
	class={['tabular-nums', className]}
/>
