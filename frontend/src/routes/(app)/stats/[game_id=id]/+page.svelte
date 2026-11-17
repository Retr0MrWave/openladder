<script lang="ts">
	import { tick } from 'svelte';
	import { invalidate } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import type { RatingHistoryOut } from '#lib/api/client.ts';
	import type { ApiResult } from '#lib/api/result.ts';
	import { href } from '#lib/nav.ts';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import Leaderboard from '#lib/stats/Leaderboard.svelte';
	import RatingChart from '#lib/stats/RatingChart.svelte';
	import Alert from '#lib/ui/Alert.svelte';
	import Button from '#lib/ui/Button.svelte';
	import { focusAfterSwap } from '#lib/ui/focus.ts';
	import GameIcon from '#lib/ui/GameIcon.svelte';
	import RankBadge from '#lib/ui/RankBadge.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import Skeleton from '#lib/ui/Skeleton.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	/** The last rating history that settled, and for which game. */
	let history = $state.raw<{ gameId: number; result: ApiResult<RatingHistoryOut> } | null>(null);
	let retrying = $state(false);
	let graphHeading = $state<HTMLElement>();

	// Not {#await}: each refresh brings a new promise, and {#await} would unmount the graph, close
	// its table and drop focus inside it every time. The graph keeps the last result instead, and
	// takes the next one when it settles, if it is still the current one
	$effect(() => {
		const gameId = data.game.id;
		let current = true;
		data.history.then((result) => {
			if (!current) return;
			// A failed refresh keeps the points on screen
			if (!result.ok && history?.gameId === gameId && history.result.ok) return;
			history = { gameId, result };
		});
		return () => void (current = false);
	});

	// Kit keeps this page when only the game changes: never show one game's points under another
	const shown = $derived(history?.gameId === data.game.id ? history.result : null);
	const me = $derived(data.leaderboard.me);
	// A leaderboard page loading: the old one stays, dimmed
	const loading = $derived(navigating.to?.url.pathname === page.url.pathname);

	async function retry() {
		if (retrying) return;
		retrying = true;
		try {
			await invalidate('app:data');
			await data.history;
		} finally {
			retrying = false;
		}
		// The graph replaced the alert, and the button that had focus with it
		await tick();
		if (!document.activeElement || document.activeElement === document.body) {
			await focusAfterSwap(graphHeading);
		}
	}
</script>

<PageTitle text="{data.game.name} stats" />

<div class="mx-auto max-w-5xl space-y-8">
	<div class="flex items-center gap-3">
		<GameIcon icon={data.game.icon} name={data.game.name} />
		<h1
			tabindex="-1"
			class="min-w-0 text-2xl font-bold tracking-tight wrap-break-word md:text-3xl"
		>
			{data.game.name}
		</h1>
	</div>

	<div class="grid grid-cols-1 gap-6 lg:grid-cols-3">
		<section
			aria-labelledby="game-position"
			class="space-y-4 self-start rounded-xl border border-line bg-surface p-4 md:p-5"
		>
			<h2 id="game-position" class="text-lg font-semibold">Your position</h2>
			<dl class="flex flex-wrap gap-x-8 gap-y-3">
				<div class="min-w-0">
					<dt class="text-sm text-ink-muted">Your rating</dt>
					<dd>
						<RatingValue
							value={data.game.my_rating}
							provisional={data.game.my_rating_provisional}
							size="lg"
						/>
					</dd>
				</div>
				<div>
					<dt class="text-sm text-ink-muted">Your rank</dt>
					<dd class="flex min-h-9 items-center md:min-h-10">
						{#if !me}
							<span class="text-ink-muted">Not rated yet</span>
						{:else if me.rank === null}
							<!-- The rating already carries the Provisional badge -->
							<span class="text-ink-muted">Not ranked yet</span>
						{:else}
							<RankBadge rank={me.rank} />
						{/if}
					</dd>
				</div>
			</dl>
			<Button variant="primary" size="lg" href={href.game(data.game.id)}>
				Play {data.game.name}
			</Button>
		</section>

		<section aria-labelledby="game-graph" class="min-w-0 space-y-3 lg:col-span-2">
			<h2
				id="game-graph"
				bind:this={graphHeading}
				tabindex="-1"
				class="text-lg font-semibold"
			>
				Your rating over time
			</h2>
			{#if shown === null}
				<Skeleton class="h-60" />
			{:else if shown.ok}
				<RatingChart points={shown.data.points} gameName={data.game.name} />
			{:else}
				<Alert tone="danger">
					Couldn't load your rating history.
					{#snippet action()}
						<Button onclick={retry} loading={retrying} loadingLabel="Retrying…"
							>Retry</Button
						>
					{/snippet}
				</Alert>
			{/if}
		</section>
	</div>

	<section aria-labelledby="game-leaderboard" class="space-y-3">
		<h2 id="game-leaderboard" class="text-lg font-semibold">Leaderboard</h2>
		<div aria-busy={loading ? 'true' : undefined} class={[loading && 'opacity-60']}>
			<Leaderboard leaderboard={data.leaderboard} game={data.game} userId={data.user.id} />
		</div>
	</section>
</div>
