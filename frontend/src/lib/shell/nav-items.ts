import ChartColumn from '@lucide/svelte/icons/chart-column';
import History from '@lucide/svelte/icons/history';
import House from '@lucide/svelte/icons/house';
import Swords from '@lucide/svelte/icons/swords';
import type { ResolvedPathname } from '$app/types';
import type { Component } from 'svelte';
import { href } from '#lib/nav.ts';

export type NavItem = {
	label: string;
	icon: Component<{ class?: string }>;
	href: ResolvedPathname;
	/** Whether `pathname` is this section, for `aria-current`. */
	current: (pathname: string) => boolean;
};

const section = (path: ResolvedPathname) => (pathname: string) =>
	pathname === path || pathname.startsWith(`${path}/`);

/** The main navigation: the header's from `md`, the bottom tab bar's below it. */
export function navItems(): NavItem[] {
	const home = href.home();
	return [
		{ label: 'Home', icon: House, href: home, current: (pathname) => pathname === home },
		{ label: 'Play', icon: Swords, href: href.play(), current: section(href.play()) },
		{ label: 'History', icon: History, href: href.history(), current: section(href.history()) },
		{ label: 'Stats', icon: ChartColumn, href: href.stats(), current: section(href.stats()) }
	];
}
