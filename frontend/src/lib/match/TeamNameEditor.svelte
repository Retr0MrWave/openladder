<script lang="ts">
	import Pencil from '@lucide/svelte/icons/pencil';
	import type { MatchOut } from '#lib/api/client.ts';
	import type { ApiResult } from '#lib/api/result.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';
	import Field from '#lib/ui/Field.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import IconButton from '#lib/ui/IconButton.svelte';
	import TextInput from '#lib/ui/TextInput.svelte';
	import { toast } from '#lib/ui/toast.svelte.ts';

	type Props = {
		/** My team's name, as the server last said. */
		name: string;
		/** The rename is being sent. */
		loading?: boolean;
		/** Another action is running. */
		waiting?: boolean;
		unavailable?: string;
		onsave: (name: string) => Promise<ApiResult<MatchOut>>;
		/** Takes focus when the editor has gone with the open match, such as after a 409. */
		fallbackFocus?: () => HTMLElement | null;
	};

	let {
		name,
		loading = false,
		waiting = false,
		unavailable,
		onsave,
		fallbackFocus
	}: Props = $props();

	let editing = $state(false);
	/** The name being typed. Polls never touch it. */
	let draft = $state('');
	/** The name when editing started, to notice a rename from elsewhere meanwhile. */
	let startedFrom = $state('');
	let errors = $state<string[]>([]);
	let failure = $state<string | null>(null);
	let pencil = $state<HTMLElement | null>(null);
	let input = $state<HTMLInputElement | null>(null);

	// No actor: MatchOut doesn't say who renamed the team
	const meanwhile = $derived(
		editing && name !== startedFrom
			? `Your team was renamed to '${name}' meanwhile.`
			: undefined
	);

	function open() {
		draft = startedFrom = name;
		errors = [];
		failure = null;
		editing = true;
		void focusAfterSwap(() => input);
	}

	function close() {
		editing = false;
		void focusAfterSwap(() => (pencil?.isConnected ? pencil : fallbackFocus?.()));
	}

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (loading || waiting || unavailable) return;
		const trimmed = draft.trim();
		if (!trimmed) {
			errors = ['Enter a team name'];
			input?.focus();
			return;
		}
		if (trimmed === name) {
			close();
			return;
		}

		errors = [];
		failure = null;
		const result = await onsave(trimmed);
		if (result.ok) {
			toast('Team renamed');
			close();
			return;
		}
		const { code, fields, form } = result.problem;
		if (code === 'aborted') return;
		if (code === 'match_concluded') {
			// The room explains it; the control goes away with the open match
			close();
		} else if (code === 'validation_error') {
			errors = fields.name ?? form;
			input?.focus();
		} else {
			failure = "Couldn't rename your team. Try again.";
		}
	}

	function keydown(event: KeyboardEvent) {
		if (event.key !== 'Escape') return;
		event.preventDefault();
		close();
	}
</script>

{#if editing}
	<!-- novalidate: an empty name gets our message, not the browser's -->
	<form novalidate class="w-full space-y-2" onsubmit={save}>
		<Field label="Team name" {errors} hint={meanwhile}>
			<TextInput
				bind:value={draft}
				bind:ref={input}
				maxlength={100}
				autocomplete="off"
				onkeydown={keydown}
			/>
		</Field>
		<div class="flex flex-wrap gap-2">
			<Button
				type="submit"
				variant="primary"
				{loading}
				loadingLabel="Saving…"
				aria-disabled={waiting}
				{unavailable}
			>
				Save
			</Button>
			<Button onclick={close}>Cancel</Button>
		</div>
		{#if failure}<Alert tone="danger">{failure}</Alert>{/if}
	</form>
{:else}
	<div class="flex min-w-0 items-center gap-1">
		<h2 class="min-w-0 text-lg font-semibold wrap-anywhere">{name}</h2>
		<IconButton bind:ref={pencil} label="Rename your team" icon={Pencil} onclick={open} />
	</div>
{/if}
