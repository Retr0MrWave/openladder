<script lang="ts">
	import './layout.css';
	import favicon from '#lib/assets/favicon.png';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();
</script>

<svelte:head>
	<title>OpenLadder</title>
	<link rel="icon" href={favicon} />
</svelte:head>

{@render children()}
