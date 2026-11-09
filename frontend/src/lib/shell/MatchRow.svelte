<script lang="ts">
	import type { MatchSummaryOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import LinkCard from '#lib/ui/LinkCard.svelte';
	import MatchStatusBadge from '#lib/ui/MatchStatusBadge.svelte';
	import QueueLabel from '#lib/ui/QueueLabel.svelte';
	import RatingDelta from '#lib/ui/RatingDelta.svelte';
	import RelativeTime from '#lib/ui/RelativeTime.svelte';

	type Props = { match: MatchSummaryOut };

	let { match }: Props = $props();
</script>

<!-- One of my matches, linking to its room: the rating change once it's over, else what it needs -->
<LinkCard href={href.match(match.id)}>
	<div class="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
		<div class="min-w-0">
			<p class="font-semibold"><QueueLabel queue={match.queue} /></p>
			<p class="text-sm text-ink-muted">
				<RelativeTime iso={match.concluded_at ?? match.created_at} />
			</p>
		</div>
		{#if match.status === 'concluded'}
			<RatingDelta value={match.rating_delta} />
		{:else}
			<MatchStatusBadge
				status={match.status}
				needsMyConfirmation={match.needs_my_confirmation}
			/>
		{/if}
	</div>
</LinkCard>
