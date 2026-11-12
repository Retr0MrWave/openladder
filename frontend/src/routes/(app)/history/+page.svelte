<script lang="ts">
	import { goto } from '$app/navigation';
	import { navigating, page } from '$app/state';
	import { href } from '#lib/nav.ts';
	import PageTitle from '#lib/shell/PageTitle.svelte';
	import HistoryList from '#lib/stats/HistoryList.svelte';
	import Field from '#lib/ui/Field.svelte';
	import Select from '#lib/ui/Select.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();

	const filter = $derived(
		data.game === null
			? null
			: {
					id: data.game,
					name: data.games.find((game) => game.id === data.game)?.name ?? null
				}
	);
	// A filter or page change loading: the old list stays, dimmed
	const loading = $derived(navigating.to?.url.pathname === page.url.pathname);

	function choose(event: Event & { currentTarget: HTMLSelectElement }) {
		const game = event.currentTarget.value ? Number(event.currentTarget.value) : undefined;
		// Back to the first page; keep the focus on the filter and the scroll where they are
		goto(href.history({ game }), { reset: false });
	}
</script>

<PageTitle text="History" />

<div class="mx-auto max-w-3xl space-y-6">
	<h1 tabindex="-1" class="text-2xl font-bold tracking-tight md:text-3xl">Match history</h1>

	{#if data.games.length > 1 || filter}
		<div class="sm:max-w-xs">
			<Field label="Game">
				<Select value={String(data.game ?? '')} onchange={choose}>
					<option value="">All games</option>
					{#each data.games as game (game.id)}
						<option value={String(game.id)}>{game.name}</option>
					{/each}
				</Select>
			</Field>
		</div>
	{/if}

	<div aria-busy={loading ? 'true' : undefined} class={[loading && 'opacity-60']}>
		<HistoryList history={data.history} {filter} />
	</div>
</div>
