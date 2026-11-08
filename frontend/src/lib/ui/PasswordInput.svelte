<script lang="ts">
	import Eye from '@lucide/svelte/icons/eye';
	import EyeOff from '@lucide/svelte/icons/eye-off';
	import type { ComponentProps } from 'svelte';
	import IconButton from './IconButton.svelte';
	import TextInput from './TextInput.svelte';

	type Props = Omit<ComponentProps<typeof TextInput>, 'type' | 'scale'>;

	let { value = $bindable(''), ref = $bindable(null), ...rest }: Props = $props();

	let shown = $state(false);
</script>

<div class="relative">
	<!-- Spellcheck would send a visible password to the browser's service -->
	<TextInput
		{...rest}
		bind:value
		bind:ref
		type={shown ? 'text' : 'password'}
		autocapitalize="none"
		autocorrect="off"
		spellcheck="false"
		class="pr-12 [&::-ms-reveal]:hidden"
	/>
	<div class="absolute inset-y-0 right-0 flex items-center">
		<!-- The name stays put: `aria-pressed` already says whether the password is showing -->
		<IconButton
			icon={shown ? EyeOff : Eye}
			label="Show password"
			aria-pressed={shown}
			onclick={() => (shown = !shown)}
		/>
	</div>
</div>
