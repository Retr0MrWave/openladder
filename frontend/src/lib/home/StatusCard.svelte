<script lang="ts">
	import { online } from 'svelte/reactivity/window';
	import type { MatchSummaryOut } from '#lib/api/client.ts';
	import type { ApiResult } from '#lib/api/result.ts';
	import { wakeLockSupported } from '#lib/live/wake-lock.svelte.ts';
	import { href } from '#lib/nav.ts';
	import { queue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import MatchStatusBadge from '#lib/ui/MatchStatusBadge.svelte';
	import QueueLabel from '#lib/ui/QueueLabel.svelte';
	import Skeleton from '#lib/ui/Skeleton.svelte';
	import Timer from '#lib/ui/Timer.svelte';
	import { toast } from '#lib/ui/toast.svelte.ts';

	type Props = {
		/** My latest matches, newest first: they name the current match and "Play again". */
		recent: MatchSummaryOut[];
		store?: QueueStore;
		/** Whether the screen can be kept on; it changes the hint while searching. */
		canKeepScreenOn?: boolean;
	};

	let { recent, store = queue, canKeepScreenOn = wakeLockSupported() }: Props = $props();

	let findButton = $state<HTMLElement | null>(null);
	let cancelButton = $state<HTMLElement | null>(null);
	let failure = $state<string | null>(null);

	const found = $derived(store.found);
	const currentId = $derived(store.currentMatchId);
	const current = $derived(recent.find((match) => match.id === currentId) ?? null);
	const showsMatch = $derived(found !== null || currentId !== null);
	const ticket = $derived(store.ticket);
	const last = $derived(recent[0] ?? null);
	const offline = $derived(online.current === false ? "You're offline" : undefined);

	/** The current match's button says what the match needs from me. */
	const currentAction = $derived.by(() => {
		if (current?.status === 'awaiting_scores') return 'Report score';
		if (current?.needs_my_confirmation) return 'Confirm result';
		return 'Open match';
	});

	/** Runs a store action; a failure shows next to the card, and `null` means it failed. */
	async function act<T>(action: () => Promise<ApiResult<T>>, error: string): Promise<T | null> {
		failure = null;
		const result = await action();
		if (result.ok) return result.data;
		if (result.problem.code !== 'aborted') failure = error;
		return null;
	}

	async function playAgain(queueId: number) {
		const joined = await act(() => store.join(queueId), "Couldn't start searching. Try again.");
		if (joined) void focusAfterSwap(() => cancelButton);
	}

	async function resume() {
		const resumed = await act(() => store.resume(), "Couldn't resume searching. Try again.");
		if (resumed) void focusAfterSwap(() => cancelButton);
	}

	async function cancel() {
		const left = await act(() => store.leave(), "Couldn't stop searching. Try again.");
		if (!left) return;
		// A match revealed by the cancel is announced by the shell instead
		if (left.newMatchId === null) toast('Search stopped');
		void focusAfterSwap(() => findButton);
	}

	const busyOther = (kind: NonNullable<QueueStore['busy']>) =>
		store.busy !== null && store.busy !== kind;
</script>

{#snippet cancelAction(label: string)}
	<Button
		bind:ref={cancelButton}
		loading={store.busy === 'leave'}
		loadingLabel="Stopping…"
		aria-disabled={busyOther('leave')}
		unavailable={offline}
		onclick={cancel}
	>
		{label}
	</Button>
{/snippet}

<section aria-label="Your status" class="overflow-hidden rounded-xl border border-line bg-surface">
	{#if found}
		<div
			class="space-y-3 bg-success-soft p-4 text-success-soft-ink motion-safe:animate-found md:p-5"
		>
			<div>
				<h2 class="text-2xl font-bold">Match found!</h2>
				{#if found.queue}<p><QueueLabel queue={found.queue} /></p>{/if}
			</div>
			<Button variant="success" size="lg" href={href.match(found.matchId)}>Open match</Button>
		</div>
	{:else if currentId !== null}
		<div class="space-y-3 p-4 md:p-5">
			<div class="flex flex-wrap items-center gap-x-3 gap-y-1">
				{#if current}
					<h2 class="text-lg font-semibold">
						Your match · <QueueLabel queue={current.queue} />
					</h2>
					<MatchStatusBadge
						status={current.status}
						needsMyConfirmation={current.needs_my_confirmation}
					/>
				{:else}
					<h2 class="text-lg font-semibold">Unfinished match</h2>
				{/if}
			</div>
			<Button variant="primary" size="lg" href={href.match(currentId)}>{currentAction}</Button
			>
		</div>
	{/if}

	<div class={['space-y-3 p-4 md:p-5', showsMatch && 'border-t border-line']}>
		{#if store.phase === 'unknown'}
			<Skeleton class="h-28 w-full" />
			<!-- The queue bar stays hidden until the first answer, so this is the only sign of trouble -->
			{#if store.connection === 'retrying'}
				<p class="text-sm text-ink-muted">Reconnecting…</p>
			{/if}
		{:else if store.phase === 'searching' && ticket}
			<p class="text-5xl font-extrabold">
				<Timer seconds={store.waitedSeconds ?? 0} />
			</p>
			<p class="font-semibold">Searching for <QueueLabel queue={ticket.queue} /></p>
			<p class="text-sm text-ink-muted">
				{canKeepScreenOn
					? 'Keep this screen open. Your match shows up here.'
					: 'Keep the app open. Searches pause if your phone locks for 30 seconds.'}
			</p>
			{@render cancelAction('Cancel search')}
		{:else if store.phase === 'paused' && ticket}
			<h2 class="text-lg font-semibold">Search paused</h2>
			<p class="text-ink-muted">
				Your search for <QueueLabel queue={ticket.queue} /> paused because this page stopped checking
				in. Resuming restarts your wait.
			</p>
			<div class="flex flex-wrap gap-3">
				<Button
					variant="primary"
					loading={store.busy === 'resume'}
					loadingLabel="Resuming…"
					aria-disabled={busyOther('resume')}
					unavailable={offline}
					onclick={resume}
				>
					Resume
				</Button>
				{@render cancelAction('Cancel')}
			</div>
		{:else if showsMatch}
			<!-- Searching during an unfinished match is allowed, but it isn't the main thing here -->
			<Button bind:ref={findButton} href={href.play()}>Find a match</Button>
		{:else}
			<h2 class="text-lg font-semibold">Ready to play?</h2>
			<div class="flex flex-wrap gap-3">
				<Button bind:ref={findButton} variant="primary" size="lg" href={href.play()}>
					Find a match
				</Button>
				{#if last}
					<Button
						size="lg"
						loading={store.busy === 'join'}
						loadingLabel="Joining…"
						aria-disabled={busyOther('join')}
						unavailable={offline}
						onclick={() => playAgain(last.queue.id)}
					>
						Play again: <QueueLabel queue={last.queue} />
					</Button>
				{/if}
			</div>
		{/if}

		{#if failure}<Alert tone="danger">{failure}</Alert>{/if}
	</div>
</section>
