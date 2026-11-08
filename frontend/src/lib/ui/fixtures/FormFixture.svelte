<script lang="ts">
	import Field from '../Field.svelte';
	import NumberInput from '../NumberInput.svelte';
	import PasswordInput from '../PasswordInput.svelte';
	import Select from '../Select.svelte';
	import TextInput from '../TextInput.svelte';

	type Props = {
		kind?: 'text' | 'password' | 'number' | 'select';
		label?: string;
		hint?: string;
		errors?: string[];
		value?: string;
	};

	let {
		kind = 'text',
		label = 'Username',
		hint,
		errors = [],
		value = $bindable('')
	}: Props = $props();
</script>

<Field {label} {hint} {errors}>
	{#if kind === 'text'}
		<TextInput bind:value />
	{:else if kind === 'password'}
		<PasswordInput bind:value autocomplete="current-password" />
	{:else if kind === 'number'}
		<NumberInput bind:value />
	{:else}
		<Select bind:value>
			<option value="a">Tennis</option>
			<option value="b">Chess</option>
		</Select>
	{/if}
</Field>
