<script lang="ts">
	import { onMount } from 'svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import type { CurrentUserOut } from '#lib/api/client.ts';
	import { queue } from '#lib/stores/queue.svelte.ts';
	import { session } from '#lib/stores/session.svelte.ts';
	import Dropdown from '#lib/ui/Dropdown.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import { toast } from '#lib/ui/toast.svelte.ts';
	import SignOutDialog from './SignOutDialog.svelte';

	type Props = { user: CurrentUserOut };

	let { user }: Props = $props();

	let menuButton = $state<HTMLElement | null>(null);
	let confirming = $state(false);

	const item =
		'flex min-h-11 w-full items-center rounded-lg px-3 text-left font-medium hover:bg-surface-2';

	// Django's admin, outside the app: `rel="external"` makes it a full page load
	const ADMIN_URL = '/admin/';

	function signOut() {
		if (queue.phase === 'searching' || queue.phase === 'paused') confirming = true;
		else void leaveApp();
	}

	// A match found while the question is open answers it: the user stays, and the shell shows
	// the match. One that stopping reveals is handled by `stopAndSignOut`
	onMount(() =>
		queue.on('matched', ({ duringLeave }) => {
			if (!duringLeave) confirming = false;
		})
	);

	/** The dialog's confirm: it stays open, busy, until this settles. */
	async function stopAndSignOut() {
		const result = await queue.leave();
		if (!result.ok) {
			if (result.problem.code !== 'aborted') {
				toast("Couldn't stop searching. Try again.", { tone: 'danger' });
			}
			return;
		}
		// Matched just before: the user stays, and the shell shows the match
		if (result.data.newMatchId !== null) return;
		await leaveApp();
	}

	async function leaveApp() {
		const result = await session.logout();
		if (result.ok) {
			await goto(resolve('/(public)/login?signed_out=1'), { replace: true });
			return;
		}
		toast("Couldn't sign out. Try again.", { tone: 'danger' });
		void focusAfterSwap(menuButton);
	}
</script>

<Dropdown label="{user.username}, account menu" bind:triggerRef={menuButton}>
	{#snippet trigger()}
		<span class="max-w-[min(8rem,30vw)] truncate">{user.username}</span>
	{/snippet}
	{#snippet panel(close)}
		<p class="px-3 py-2 text-sm text-ink-muted">
			Signed in as <span class="font-semibold wrap-break-word text-ink">{user.username}</span>
		</p>
		{#if user.is_staff}
			<a href={ADMIN_URL} rel="external" class={item}>Admin</a>
		{/if}
		<button
			type="button"
			class={item}
			onclick={() => {
				close();
				signOut();
			}}
		>
			Sign out
		</button>
	{/snippet}
</Dropdown>

<SignOutDialog
	bind:open={confirming}
	queue={queue.ticket?.queue ?? null}
	onconfirm={stopAndSignOut}
	returnFocus={() => menuButton}
/>
