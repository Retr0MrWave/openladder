<script lang="ts">
	import MatchRoomView from '#lib/match/MatchRoomView.svelte';
	import type { PageProps } from './$types';

	let { data }: PageProps = $props();
</script>

<!-- Kit keeps this page when only the id changes. Everything that belongs to one match lives in
	the view, which the key re-creates; it also renders the page title, which follows the match -->
{#key data.match.id}
	<MatchRoomView initial={data.match} user={data.user} />
{/key}
