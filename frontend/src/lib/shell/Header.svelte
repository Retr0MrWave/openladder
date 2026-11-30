<script lang="ts">
	import { page } from '$app/state';
	import type { CurrentUserOut } from '#lib/api/client.ts';
	import { href } from '#lib/nav.ts';
	import AccountMenu from './AccountMenu.svelte';
	import { navItems } from './nav-items.ts';
	import Wordmark from './Wordmark.svelte';

	type Props = { user: CurrentUserOut };

	let { user }: Props = $props();

	const items = navItems();
</script>

<header class="border-b border-line bg-surface">
	<div class="mx-auto flex min-h-14 max-w-5xl flex-wrap items-center gap-x-4 px-4 md:px-6">
		<a href={href.home()} class="inline-flex min-h-11 items-center text-xl">
			<Wordmark />
		</a>

		<!-- Below md the bottom tab bar has the same links -->
		<nav aria-label="Main" class="hidden md:block">
			<ul class="flex gap-1">
				{#each items as item (item.label)}
					{@const current = item.current(page.url.pathname)}
					<li>
						<a
							href={item.href}
							aria-current={current ? 'page' : undefined}
							class={[
								'inline-flex min-h-11 items-center rounded-lg px-3 font-medium transition-colors duration-150 hover:bg-surface-2',
								current ? 'text-accent' : 'text-ink-muted'
							]}
						>
							{item.label}
						</a>
					</li>
				{/each}
			</ul>
		</nav>

		<div class="ml-auto">
			<AccountMenu {user} />
		</div>
	</div>
</header>
