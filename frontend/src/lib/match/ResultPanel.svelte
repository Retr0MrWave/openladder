<script lang="ts">
	import { goto } from '$app/navigation';
	import type { MatchOut } from '#lib/api/client.ts';
	import { formatScoreLine, SETTLE_MATCHES } from '#lib/format.ts';
	import { href } from '#lib/nav.ts';
	import { queue as appQueue, type QueueStore } from '#lib/stores/queue.svelte.ts';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import { resultOf } from './changes.ts';

	type Props = {
		match: MatchOut;
		/** The viewer's user id. */
		me: number;
		/** The id of the panel's heading, which the room focuses after a swap. */
		headingId: string;
		store?: QueueStore;
		unavailable?: string;
	};

	let { match, me, headingId, store = appQueue, unavailable }: Props = $props();

	let joining = $state(false);
	let failure = $state<string | null>(null);

	const players = $derived(match.teams.flatMap((team) => team.players));
	const mine = $derived(players.find((player) => player.user.id === me) ?? null);
	// No winner label: MatchOut doesn't say who won, and a new rating can rise after a loss
	const line = $derived(formatScoreLine(resultOf(match) ?? []));
	const settling = $derived(
		mine?.provisional === true && mine.rating_delta !== null && mine.rating_delta > 0
	);
	const game = $derived(match.queue.game);

	async function playAgain() {
		if (joining || store.busy) return;
		failure = null;
		joining = true;
		const result = await store.join(match.queue.id);
		joining = false;
		if (result.ok) {
			// Home shows the search and its timer
			await goto(href.home());
			return;
		}
		const { code, fields } = result.problem;
		if (code === 'aborted') return;
		failure =
			code === 'validation_error' && fields.queue_id
				? "This queue isn't available any more. Find another match."
				: "Couldn't start searching. Try again.";
	}
</script>

<div class="space-y-4">
	<h2 id={headingId} tabindex="-1" class="text-lg font-semibold">Final result</h2>
	<p>
		<span class="block text-ink-muted">Final score</span>
		<span class="text-5xl font-extrabold tabular-nums">{line}</span>
	</p>

	<!-- Stacked two-line rows below md, as every table but the leaderboard. The roles only look
		redundant: Safari drops a table's semantics when its display changes, and they keep them -->
	<!-- svelte-ignore a11y_no_redundant_roles -->
	<table role="table" class="w-full text-left max-md:block">
		<caption class="sr-only">Rating changes</caption>
		<thead role="rowgroup" class="text-sm text-ink-muted max-md:sr-only">
			<tr role="row">
				<th role="columnheader" scope="col" class="py-1 pr-3 font-medium">Player</th>
				<th role="columnheader" scope="col" class="py-1 pr-3 text-right font-medium">
					Rating
				</th>
				<th role="columnheader" scope="col" class="py-1 text-right font-medium">Change</th>
			</tr>
		</thead>
		<tbody role="rowgroup" class="max-md:block">
			{#each players as player (player.user.id)}
				{@const isMe = player.user.id === me}
				<tr
					role="row"
					aria-current={isMe ? 'true' : undefined}
					class={[
						'border-t border-line max-md:flex max-md:flex-wrap max-md:items-center max-md:gap-x-3 max-md:px-1 max-md:py-2',
						isMe && 'bg-accent-soft'
					]}
				>
					<th
						role="rowheader"
						scope="row"
						class="py-2 pr-3 pl-1 font-medium wrap-anywhere max-md:basis-full max-md:p-0"
					>
						{player.user.username}
						{#if isMe}<span class="font-normal text-ink-muted">(you)</span>{/if}
					</th>
					<td role="cell" class="py-2 pr-3 text-right max-md:p-0 max-md:text-left">
						{#if player.rating_after === null}
							<span class="text-ink-muted">
								<span aria-hidden="true">—</span><span class="sr-only"
									>No rating</span
								>
							</span>
						{:else}
							<RatingValue
								value={player.rating_after}
								provisional={player.provisional}
							/>
						{/if}
					</td>
					<td role="cell" class="py-2 pr-1 text-right max-md:p-0">
						<RatingDelta value={player.rating_delta} />
					</td>
				</tr>
			{/each}
		</tbody>
	</table>

	{#if settling}
		<p class="text-sm text-ink-muted">
			New ratings settle over your first {SETTLE_MATCHES} matches, so they can rise even after a
			loss.
		</p>
	{/if}

	<div class="flex flex-wrap items-start gap-3">
		<Button
			variant="primary"
			size="lg"
			loading={joining}
			loadingLabel="Joining…"
			aria-disabled={!joining && store.busy !== null}
			{unavailable}
			onclick={playAgain}
		>
			Play again
		</Button>
		<Button href={href.game(game.id)}>Find another match</Button>
		<Button href={href.gameStats(game.id)}>See stats</Button>
	</div>
	{#if failure}<Alert tone="danger">{failure}</Alert>{/if}
</div>
