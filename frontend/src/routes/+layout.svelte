<script lang="ts">
	import './layout.css';
	import { onMount } from 'svelte';
	import favicon from '#lib/assets/favicon.png';
	import NavProgress from '#lib/shell/NavProgress.svelte';
	import OfflineBanner from '#lib/shell/OfflineBanner.svelte';
	import UpdateBar from '#lib/shell/UpdateBar.svelte';
	import Announcer from '#lib/ui/Announcer.svelte';
	import Toaster from '#lib/ui/Toaster.svelte';
	import type { LayoutProps } from './$types';

	let { children }: LayoutProps = $props();

	// app.html shows "Loading OpenLadder…" until Kit mounts this, after the first loads
	onMount(() => document.getElementById('boot')?.remove());
</script>

<svelte:head>
	<title>OpenLadder</title>
	<link rel="icon" href={favicon} />
</svelte:head>

<NavProgress />
<OfflineBanner />
<UpdateBar />

{@render children()}

<!-- The app's only toaster and live regions: pages never render their own -->
<Toaster />
<Announcer />
