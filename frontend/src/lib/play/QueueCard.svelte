<script lang="ts" module>
	import { formatTeamSizes } from '#lib/format.ts';

	/** "2 v 2 · 4 players": the format, and how many people one match needs. */
	export function queueFormat(teamSizes: readonly number[]): string {
		const players = teamSizes.reduce((sum, size) => sum + size, 0);
		return `${formatTeamSizes(teamSizes)} · ${players} ${players === 1 ? 'player' : 'players'}`;
	}
</script>

<script lang="ts">
	import { online } from 'svelte/reactivity/window';
	import type { MatchmakingStatusOut, QueueOut } from '#lib/api/client.ts';
	import type { ApiResult } from '#lib/api/result.ts';
	import { queue as appQueue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import { announce } from '#lib/ui/announce.svelte.ts';
	import Button from '#lib/ui/Button.svelte';
	import Card from '#lib/ui/Card.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import { queueLabel } from '#lib/ui/QueueLabel.svelte';
	import Skeleton from '#lib/ui/Skeleton.svelte';
	import Timer from '#lib/ui/Timer.svelte';
	import { toast } from '#lib/ui/toast.svelte.ts';

	type Props = {
		queue: QueueOut;
		store?: QueueStore;
		/** The queue was deleted after the page loaded: the picker says so and reloads. */
		ongone?: () => void;
		/** Overrides the browser's own online state, for specs. */
		offline?: boolean;
	};

	let { queue, store = appQueue, ongone, offline }: Props = $props();

	const uid = $props.id();

	let findButton = $state<HTMLElement | null>(null);
	let stopButton = $state<HTMLElement | null>(null);
	/** The action this card started, for its spinner. Other cards' buttons wait meanwhile. */
	let pending = $state<null | 'join' | 'leave' | 'resume'>(null);
	let failure = $state<string | null>(null);

	const ticket = $derived(store.ticket);
	const mine = $derived(ticket?.queue.id === queue.id);
	/** What this card offers, from the queue store. */
	const offer = $derived.by(() => {
		const phase = store.phase;
		if (phase === 'unknown') return 'unknown';
		if (phase === 'idle') return 'idle';
		if (!mine) return 'switch';
		return phase;
	});
	const unavailable = $derived(
		(offline ?? online.current === false) ? "You're offline" : undefined
	);

	const loading = (kind: NonNullable<typeof pending>) => pending === kind;
	/** Another action is running, here or anywhere else, so this button waits. */
	const waiting = (kind: NonNullable<typeof pending>) => store.busy !== null && pending !== kind;

	/** Runs a store action, and shows a failure under the card. `null` means it failed. */
	async function act<T>(
		kind: NonNullable<typeof pending>,
		action: () => Promise<ApiResult<T>>,
		error: string
	): Promise<T | null> {
		if (store.busy) return null;
		failure = null;
		pending = kind;
		const result = await action();
		pending = null;
		if (result.ok) return result.data;

		const { code, fields } = result.problem;
		if (code === 'aborted') return null;
		if (code === 'validation_error' && fields.queue_id) {
			ongone?.();
			return null;
		}
		failure = error;
		// The request may have reached the server: ask it where things stand
		store.refresh();
		return null;
	}

	function searching(status: MatchmakingStatusOut) {
		if (status.ticket) announce(`Searching for ${queueLabel(status.ticket.queue)}`);
		void focusAfterSwap(() => stopButton);
	}

	async function join() {
		const status = await act(
			'join',
			() => store.join(queue.id),
			"Couldn't start searching. Try again."
		);
		if (status) searching(status);
	}

	async function resume() {
		const status = await act(
			'resume',
			() => store.resume(),
			"Couldn't resume searching. Try again."
		);
		if (status) searching(status);
	}

	async function stop() {
		const left = await act('leave', () => store.leave(), "Couldn't stop searching. Try again.");
		if (!left) return;
		// A match revealed by stopping is announced by the shell instead
		if (left.newMatchId === null) toast('Search stopped');
		void focusAfterSwap(() => findButton);
	}
</script>

<Card class="flex w-full flex-col gap-4">
	<div class="flex items-center gap-3">
		<GameIcon icon={queue.icon} kind="queue" name={queue.name} />
		<div class="min-w-0 wrap-break-word">
			<h2 class="font-semibold">{queue.name}</h2>
			<p class="text-sm text-ink-muted">{queueFormat(queue.team_sizes)}</p>
		</div>
	</div>

	<div class="mt-auto flex flex-wrap items-center gap-3">
		{#if offer === 'unknown'}
			<Skeleton class="h-11 w-32" />
		{:else if offer === 'idle'}
			<Button
				bind:ref={findButton}
				variant="primary"
				loading={loading('join')}
				loadingLabel="Joining…"
				aria-disabled={waiting('join')}
				{unavailable}
				onclick={join}
			>
				Find match
			</Button>
		{:else if offer === 'searching'}
			<p class="flex min-w-0 flex-1 basis-32 items-center gap-2">
				<span class="size-2.5 shrink-0 rounded-full bg-accent motion-safe:animate-pulse"
				></span>
				<span class="font-semibold">Searching</span>
				<Timer seconds={store.waitedSeconds ?? 0} />
			</p>
			<Button
				bind:ref={stopButton}
				loading={loading('leave')}
				loadingLabel="Stopping…"
				aria-disabled={waiting('leave')}
				{unavailable}
				onclick={stop}
			>
				Stop searching
			</Button>
		{:else if offer === 'paused'}
			<Button
				variant="primary"
				loading={loading('resume')}
				loadingLabel="Resuming…"
				aria-disabled={waiting('resume')}
				aria-describedby="{uid}-note"
				{unavailable}
				onclick={resume}
			>
				Resume
			</Button>
			<Button
				loading={loading('leave')}
				loadingLabel="Stopping…"
				aria-disabled={waiting('leave')}
				{unavailable}
				onclick={stop}
			>
				Cancel
			</Button>
			<p id="{uid}-note" class="basis-full text-sm text-ink-muted">Your wait restarts.</p>
		{:else if offer === 'switch' && ticket}
			<Button
				bind:ref={findButton}
				loading={loading('join')}
				loadingLabel="Joining…"
				aria-disabled={waiting('join')}
				aria-describedby="{uid}-note"
				{unavailable}
				onclick={join}
			>
				Switch to this queue
			</Button>
			<p id="{uid}-note" class="basis-full text-sm text-ink-muted">
				You'll leave {queueLabel(ticket.queue)} and your wait restarts.
			</p>
		{/if}
	</div>

	{#if failure}<Alert tone="danger">{failure}</Alert>{/if}
</Card>
