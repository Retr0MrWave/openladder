<script lang="ts">
	import { goto } from '$app/navigation';
	import { tick } from 'svelte';
	import { online } from 'svelte/reactivity/window';
	import { api } from '#lib/api/client.ts';
	import { run, type ApiProblem } from '#lib/api/result.ts';
	import { safeNext } from '#lib/nav.ts';
	import { session } from '#lib/stores/session.svelte.ts';
	import Button from '#lib/ui/Button.svelte';
	import Field from '#lib/ui/Field.svelte';
	import PasswordInput from '#lib/ui/PasswordInput.svelte';
	import TextInput from '#lib/ui/TextInput.svelte';
	import FormProblem from './FormProblem.svelte';

	type Props = {
		/** Where to go once signed in, as the query has it: an unsafe path goes Home instead. */
		next: string | null;
		reload?: () => void;
	};

	let { next, reload }: Props = $props();

	let username = $state('');
	let password = $state('');
	let usernameInput = $state<HTMLInputElement | null>(null);
	let passwordInput = $state<HTMLInputElement | null>(null);
	let errors = $state({ username: [] as string[], password: [] as string[] });
	let problem = $state<ApiProblem | null>(null);
	let busy = $state(false);

	const offline = $derived(online.current === false ? "You're offline" : undefined);

	/** Focuses the first field with an error, if any. */
	async function focusInvalid() {
		await tick();
		if (errors.username.length > 0) usernameInput?.focus();
		else if (errors.password.length > 0) passwordInput?.focus();
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;

		// Django's username field ignores surrounding spaces too; a password is taken as typed
		const name = username.trim();
		errors = {
			username: name ? [] : ['Enter your username'],
			password: password ? [] : ['Enter your password']
		};
		problem = null;
		if (!name || !password) return focusInvalid();

		busy = true;
		const result = await run(
			api.POST('/api/v1/auth/login', { body: { username: name, password } })
		);
		if (result.ok) {
			session.signedIn(result.data);
			try {
				await goto(safeNext(next), { replace: true });
			} finally {
				busy = false;
			}
			return;
		}

		busy = false;
		problem = result.problem;
		const { code, fields } = result.problem;
		if (code === 'invalid_credentials') {
			password = '';
			await tick();
			passwordInput?.focus();
		} else if (code === 'validation_error') {
			errors = { username: fields.username ?? [], password: fields.password ?? [] };
			await focusInvalid();
		}
	}
</script>

<form novalidate onsubmit={submit} class="space-y-4">
	<FormProblem {problem} {reload} />

	<Field label="Username" errors={errors.username}>
		<TextInput
			bind:value={username}
			bind:ref={usernameInput}
			name="username"
			autocomplete="username"
			autocapitalize="none"
			autocorrect="off"
			spellcheck="false"
			maxlength={150}
			oninput={() => (errors.username = [])}
		/>
	</Field>

	<Field label="Password" errors={errors.password}>
		<PasswordInput
			bind:value={password}
			bind:ref={passwordInput}
			name="password"
			autocomplete="current-password"
			oninput={() => (errors.password = [])}
		/>
	</Field>

	<!-- A grid stretches the button to the card's width on every screen -->
	<div class="grid">
		<Button
			type="submit"
			variant="primary"
			size="lg"
			loading={busy}
			loadingLabel="Signing in…"
			unavailable={offline}
		>
			Sign in
		</Button>
	</div>
</form>
