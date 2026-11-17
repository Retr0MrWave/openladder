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
	import { toast } from '#lib/ui/toast.svelte.ts';
	import FormProblem from './FormProblem.svelte';
	import PasswordChecklist from './PasswordChecklist.svelte';

	type Props = {
		/** Where to go once registered, as the query has it: an unsafe path goes Home instead. */
		next: string | null;
		reload?: () => void;
	};

	let { next, reload }: Props = $props();

	const uid = $props.id();
	const rulesId = `${uid}-rules`;

	let username = $state('');
	let password = $state('');
	let confirm = $state('');
	const inputs = $state<Record<'username' | 'password' | 'confirm', HTMLInputElement | null>>({
		username: null,
		password: null,
		confirm: null
	});
	let errors = $state({
		username: [] as string[],
		password: [] as string[],
		confirm: [] as string[]
	});
	let problem = $state<ApiProblem | null>(null);
	let busy = $state(false);

	const offline = $derived(online.current === false ? "You're offline" : undefined);

	/** Focuses the first field with an error, if any. */
	async function focusInvalid() {
		await tick();
		const first = (['username', 'password', 'confirm'] as const).find(
			(field) => errors[field].length > 0
		);
		if (first) inputs[first]?.focus();
	}

	/** The password is sent once, so the confirmation is only ever checked here. */
	function confirmErrors(): string[] {
		if (!confirm) return ['Enter the password again'];
		return confirm === password ? [] : ["Passwords don't match"];
	}

	async function submit(event: SubmitEvent) {
		event.preventDefault();
		if (busy) return;

		// Checked here, so these show without a round trip; the server checks everything else
		const name = username.trim();
		errors = {
			username: name ? [] : ['Enter a username'],
			password: password ? [] : ['Enter a password'],
			confirm: confirmErrors()
		};
		problem = null;
		if (Object.values(errors).some((messages) => messages.length > 0)) return focusInvalid();

		busy = true;
		const result = await run(
			api.POST('/api/v1/auth/register', { body: { username: name, password } })
		);
		if (result.ok) {
			session.signedIn(result.data);
			toast(`Welcome to OpenLadder, ${result.data.username}!`, { tone: 'success' });
			try {
				await goto(safeNext(next), { replace: true });
			} finally {
				busy = false;
			}
			return;
		}

		busy = false;
		problem = result.problem;
		if (result.problem.code === 'validation_error') {
			// Every problem with each field at once, in the server's order
			const { fields } = result.problem;
			errors = {
				username: fields.username ?? [],
				password: fields.password ?? [],
				confirm: []
			};
			await focusInvalid();
		}
	}
</script>

<form novalidate onsubmit={submit} class="space-y-4">
	<FormProblem {problem} {reload} />

	<Field
		label="Username"
		hint="Letters, digits and @ . + - _ only. Case-sensitive."
		errors={errors.username}
	>
		<TextInput
			bind:value={username}
			bind:ref={inputs.username}
			name="username"
			autocomplete="username"
			autocapitalize="none"
			autocorrect="off"
			spellcheck="false"
			maxlength={150}
			oninput={() => (errors.username = [])}
		/>
	</Field>

	<div class="space-y-2">
		<Field label="Password" errors={errors.password}>
			<PasswordInput
				bind:value={password}
				bind:ref={inputs.password}
				name="password"
				autocomplete="new-password"
				aria-describedby={rulesId}
				oninput={() => {
					errors.password = [];
					errors.confirm = [];
				}}
			/>
		</Field>
		<PasswordChecklist {password} id={rulesId} />
	</div>

	<Field label="Confirm password" errors={errors.confirm}>
		<PasswordInput
			bind:value={confirm}
			bind:ref={inputs.confirm}
			name="confirm-password"
			autocomplete="new-password"
			toggleLabel="Show password confirmation"
			oninput={() => (errors.confirm = [])}
		/>
	</Field>

	<!-- A grid stretches the button to the card's width on every screen -->
	<div class="grid">
		<Button
			type="submit"
			variant="primary"
			size="lg"
			loading={busy}
			loadingLabel="Creating account…"
			unavailable={offline}
		>
			Create account
		</Button>
	</div>
</form>
