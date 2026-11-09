<script lang="ts">
	import CircleCheck from '@lucide/svelte/icons/circle-check';
	import { page } from '$app/state';
	import { online } from 'svelte/reactivity/window';
	import { href } from '#lib/nav.ts';
	import { queue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Button from '#lib/ui/Button.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import QueueLabel, { queueLabel } from '#lib/ui/QueueLabel.svelte';
	import Timer from '#lib/ui/Timer.svelte';
	import { toast } from '#lib/ui/toast.svelte.ts';

	type Props = { store?: QueueStore };

	let { store = queue }: Props = $props();

	let openLink = $state<HTMLElement | null>(null);
	let cancelButton = $state<HTMLElement | null>(null);

	const found = $derived(store.found);
	const matchId = $derived(found?.matchId ?? store.currentMatchId);
	// On the match's own room the room is the status, and the space goes to its actions
	const showMatch = $derived(matchId !== null && page.url.pathname !== href.match(matchId));
	const ticket = $derived(store.ticket);
	const phase = $derived(store.phase);
	const searching = $derived(phase === 'searching' || phase === 'paused');
	const offline = $derived(online.current === false ? "You're offline" : undefined);

	async function cancel() {
		const result = await store.leave();
		if (!result.ok) {
			if (result.problem.code !== 'aborted') {
				toast("Couldn't stop searching. Try again.", { tone: 'danger' });
			}
			return;
		}
		// A match revealed by the cancel is announced by the shell instead
		if (result.data.newMatchId === null) toast('Search stopped');
		void focusAfterSwap(() => openLink);
	}

	async function resume() {
		const result = await store.resume();
		if (!result.ok) {
			if (result.problem.code !== 'aborted') {
				toast("Couldn't resume searching. Try again.", { tone: 'danger' });
			}
			return;
		}
		void focusAfterSwap(() => cancelButton);
	}
</script>

{#snippet cancelAction()}
	<Button
		bind:ref={cancelButton}
		aria-label="Cancel search"
		loading={store.busy === 'leave'}
		aria-disabled={store.busy !== null && store.busy !== 'leave'}
		unavailable={offline}
		onclick={cancel}
	>
		Cancel
	</Button>
{/snippet}

<!-- Not a live region: transitions are announced once, by the shell -->
{#if showMatch || searching}
	<section
		aria-label="Matchmaking"
		class="border-t border-line bg-surface md:border-t-0 md:border-b"
	>
		{#if showMatch && matchId !== null}
			<div
				class={[
					'px-4 py-2',
					found && 'bg-success-soft text-success-soft-ink motion-safe:animate-found'
				]}
			>
				<div class="mx-auto flex max-w-5xl flex-wrap items-center gap-x-3 gap-y-1">
					{#if found}<CircleCheck class="size-5 shrink-0" />{/if}
					<p class="min-w-0 flex-1 basis-48 font-semibold">
						{#if found}
							Match found!{found.queue ? ` · ${queueLabel(found.queue)}` : ''}
						{:else}
							Unfinished match
						{/if}
					</p>
					{#if found}
						<Button bind:ref={openLink} variant="success" href={href.match(matchId)}>
							Open match
						</Button>
					{:else}
						<Button
							bind:ref={openLink}
							href={href.match(matchId)}
							aria-label="Open your unfinished match"
						>
							Open
						</Button>
					{/if}
				</div>
			</div>
		{/if}

		{#if phase === 'searching' && ticket}
			<div class="bg-accent-soft px-4 py-2 text-accent-soft-ink">
				<div class="mx-auto flex max-w-5xl flex-wrap items-center gap-x-3 gap-y-1">
					<span class="size-2.5 shrink-0 rounded-full bg-accent motion-safe:animate-pulse"
					></span>
					<p class="min-w-0 flex-1 basis-48">
						<span class="font-semibold">Searching</span> · <QueueLabel
							queue={ticket.queue}
						/>
						<span class="ml-1 font-semibold"
							><Timer seconds={store.waitedSeconds ?? 0} /></span
						>
					</p>
					{@render cancelAction()}
				</div>
			</div>
		{:else if phase === 'paused' && ticket}
			<div class="bg-warning-soft px-4 py-2 text-warning-soft-ink">
				<div class="mx-auto flex max-w-5xl flex-wrap items-center gap-x-3 gap-y-2">
					<div class="min-w-0 flex-1 basis-48">
						<p>
							<span class="font-semibold">Search paused</span> · <QueueLabel
								queue={ticket.queue}
							/>
						</p>
						<p class="text-sm">Resuming restarts your wait.</p>
					</div>
					<div class="flex flex-wrap gap-2">
						<Button
							variant="primary"
							loading={store.busy === 'resume'}
							aria-disabled={store.busy !== null && store.busy !== 'resume'}
							unavailable={offline}
							onclick={resume}
						>
							Resume
						</Button>
						{@render cancelAction()}
					</div>
				</div>
			</div>
		{/if}

		{#if store.connection === 'retrying'}
			<p class="mx-auto max-w-5xl px-4 py-1 text-sm text-ink-muted">Reconnecting…</p>
		{/if}
	</section>
{/if}
