<script lang="ts">
	import { page } from '$app/state';
	import { navItems } from './nav-items.ts';

	const items = navItems();
</script>

<!-- Phones only: from md the header has the same links. The inset keeps it above the home bar -->
<nav
	aria-label="Main"
	class="border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden"
>
	<ul class="grid grid-cols-4">
		{#each items as item (item.label)}
			{@const current = item.current(page.url.pathname)}
			<li>
				<a
					href={item.href}
					aria-current={current ? 'page' : undefined}
					class={[
						'flex min-h-14 flex-col items-center justify-center gap-0.5 px-1 py-1 text-xs font-medium',
						current ? 'text-accent' : 'text-ink-muted'
					]}
				>
					<item.icon class="size-6" />
					{item.label}
				</a>
			</li>
		{/each}
	</ul>
</nav>
