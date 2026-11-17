<script lang="ts">
	import History from '@lucide/svelte/icons/history';
	import type { MatchHistoryPageOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import Button from '#lib/ui/Button.svelte';
	import EmptyState from '#lib/ui/EmptyState.svelte';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import MatchStatusBadge from '#lib/ui/MatchStatusBadge.svelte';
	import Pagination from '#lib/ui/Pagination.svelte';
	import QueueLabel from '#lib/ui/QueueLabel.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import RatingValue from '#lib/ui/RatingValue.svelte';
	import RelativeTime from '#lib/ui/RelativeTime.svelte';

	type Props = {
		history: MatchHistoryPageOut;
		/** The game the list is filtered by, if any. Its name is `null` when it isn't known. */
		filter?: { id: number; name: string | null } | null;
	};

	let { history, filter = null }: Props = $props();

	const pageHref = (page: number) => href.history({ game: filter?.id, page });
</script>

{#if history.count === 0 && filter}
	<EmptyState
		icon={History}
		title={filter.name ? `No ${filter.name} matches yet.` : 'No matches in this game yet.'}
	>
		{#snippet action()}
			<Button href={href.history()}>Show all games</Button>
		{/snippet}
	</EmptyState>
{:else if history.count === 0}
	<EmptyState icon={History} title="No matches yet.">
		{#snippet action()}
			<Button variant="primary" href={href.play()}>Find a match</Button>
		{/snippet}
	</EmptyState>
{:else if history.items.length === 0}
	<EmptyState icon={History} title="Nothing on this page.">
		{#snippet action()}
			<Button href={pageHref(1)}>First page</Button>
		{/snippet}
	</EmptyState>
{:else}
	<div class="space-y-4">
		<ul class="space-y-3">
			{#each history.items as match (match.id)}
				<li>
					<!-- One of my matches, linking to its room: my rating after it, or what it needs -->
					<LinkCard href={href.match(match.id)}>
						<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
							<div class="min-w-0">
								<p class="font-semibold"><QueueLabel queue={match.queue} /></p>
								<p class="text-sm text-ink-muted">
									<RelativeTime iso={match.concluded_at ?? match.created_at} />
								</p>
							</div>
							{#if match.status === 'concluded'}
								<p class="flex flex-wrap items-center justify-end gap-x-3 gap-y-1">
									{#if match.rating_after !== null}
										<RatingValue
											value={match.rating_after}
											provisional={match.provisional}
										/>
									{/if}
									<RatingDelta value={match.rating_delta} />
								</p>
							{:else}
								<MatchStatusBadge
									status={match.status}
									needsMyConfirmation={match.needs_my_confirmation}
								/>
							{/if}
						</div>
					</LinkCard>
				</li>
			{/each}
		</ul>
		<Pagination page={history.page} numPages={history.num_pages} href={pageHref} />
	</div>
{/if}
