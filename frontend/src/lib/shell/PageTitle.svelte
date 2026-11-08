<script lang="ts">
	import { page } from '$app/state';
	import { href } from '#lib/nav.ts';
	import { queue, type QueueStore } from '#lib/stores/queue.svelte.ts';

	type Props = {
		/** The page's name, such as "Play" or "Tennis · Singles". */
		text: string;
		store?: QueueStore;
	};

	let { text, store = queue }: Props = $props();

	// A new match the user hasn't opened shows in every tab title, except on its own room
	const prefix = $derived(
		store.foundMatchId !== null && page.url.pathname !== href.match(store.foundMatchId)
			? 'Match found · '
			: ''
	);
</script>

<svelte:head>
	<title>{prefix}{text} · OpenLadder</title>
</svelte:head>
