<script lang="ts">
	import { onMount } from 'svelte';
	import { MediaQuery } from 'svelte/reactivity';
	import { invalidate } from '$app/navigation';
	import { page } from '$app/state';
	import { browserEnv } from '#lib/live/env.ts';
	import { live } from '#lib/live/index.ts';
	import { href } from '#lib/nav.ts';
	import BottomNav from '#lib/shell/BottomNav.svelte';
	import { connectShell } from '#lib/shell/connect.ts';
	import Header from '#lib/shell/Header.svelte';
	import QueueBar from '#lib/shell/QueueBar.svelte';
	import SiteFooter from '#lib/shell/SiteFooter.svelte';
	import SkipLink from '#lib/shell/SkipLink.svelte';
	import { queue } from '#lib/stores/queue.svelte.ts';
	import { session } from '#lib/stores/session.svelte.ts';
	import type { LayoutProps } from './$types';

	let { data, children }: LayoutProps = $props();

	// onMount runs untracked, so the loop isn't restarted by the state it reads
	onMount(() =>
		connectShell({
			queue,
			session,
			env: browserEnv,
			live,
			refresh: () => void invalidate('app:data')
		})
	);

	// Opening the room of a new match is the acknowledgement: the title and bar stop shouting
	$effect(() => {
		const id = queue.foundMatchId;
		if (id !== null && page.url.pathname === href.match(id)) queue.acknowledge(id);
	});

	// The bars' heights, so a focused element is never hidden under them, whatever the text size
	const desktop = new MediaQuery('(min-width: 48rem)');
	let stickyHeight = $state(0);
	let fixedHeight = $state(0);
	$effect(() => {
		const style = document.documentElement.style;
		style.setProperty('--ol-fixed-bottom', `${desktop.current ? 0 : fixedHeight}px`);
		style.setProperty('--ol-sticky-top', `${desktop.current ? stickyHeight : 0}px`);
		return () => {
			style.removeProperty('--ol-fixed-bottom');
			style.removeProperty('--ol-sticky-top');
		};
	});
</script>

<SkipLink />

<div class="flex min-h-dvh flex-col">
	<!-- Phones: the header scrolls away, and the queue bar sits fixed above the tab bar. From md:
	the header and the queue bar stick to the top together, and the tab bar is gone -->
	<div bind:clientHeight={stickyHeight} class="contents md:sticky md:top-0 md:z-40 md:block">
		<Header user={data.user} />
		<div
			bind:clientHeight={fixedHeight}
			class="fixed inset-x-0 bottom-0 z-40 shadow-sm md:static md:shadow-none"
		>
			<QueueBar />
			<BottomNav />
		</div>
	</div>

	<main id="content" tabindex="-1" class="flex-1 px-4 pt-6 pb-8 outline-none md:px-6 md:pb-10">
		{@render children()}
	</main>

	<!-- As wide as the header's content; on phones its padding keeps it clear of the fixed bars -->
	<SiteFooter
		class="mx-auto w-full max-w-5xl px-4 pb-[calc(var(--ol-fixed-bottom,0px)+0.5rem)] md:px-6 md:pb-4"
	/>
</div>
