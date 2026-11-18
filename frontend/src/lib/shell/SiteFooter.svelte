<script lang="ts">
	import Code from '@lucide/svelte/icons/code';
	import { isGitHub, sourceUrl } from './source.ts';

	type Props = { class?: string };

	let { class: className = '' }: Props = $props();

	// The project began in 2023. Its contributors hold the copyright and license it under the AGPL
	const FIRST_YEAR = 2023;
	const year = new Date().getFullYear();
	const years = year > FIRST_YEAR ? `${FIRST_YEAR}–${year}` : `${FIRST_YEAR}`;

	const url = sourceUrl();
	const onGitHub = isGitHub(url);
	const label = onGitHub ? 'Source code on GitHub' : 'Source code';
</script>

<footer class="flex items-center justify-between gap-4 text-sm text-ink-muted {className}">
	<!-- Gabarito draws © small and raised; the system font's is the usual size -->
	<p><span class="[font-family:system-ui]">©</span> {years} OpenLadder contributors</p>
	<a
		href={url}
		rel="external"
		class="-mr-3 inline-flex size-11 shrink-0 items-center justify-center rounded-lg hover:text-ink"
		aria-label={label}
		title={label}
	>
		{#if onGitHub}
			<!-- GitHub's mark, from Octicons (MIT License, © GitHub Inc.) -->
			<svg viewBox="0 0 16 16" class="size-5" fill="currentColor" aria-hidden="true">
				<path
					d="M6.766 11.328c-2.063-.25-3.516-1.734-3.516-3.656 0-.781.281-1.625.75-2.188-.203-.515-.172-1.609.063-2.062.625-.078 1.468.25 1.968.703.594-.187 1.219-.281 1.985-.281.765 0 1.39.094 1.953.265.484-.437 1.344-.765 1.969-.687.218.422.25 1.515.046 2.047.5.593.766 1.39.766 2.203 0 1.922-1.453 3.375-3.547 3.64.531.344.89 1.094.89 1.954v1.625c0 .468.391.734.86.547C13.781 14.359 16 11.53 16 8.03 16 3.61 12.406 0 7.984 0 3.563 0 0 3.61 0 8.031a7.88 7.88 0 0 0 5.172 7.422c.422.156.828-.125.828-.547v-1.25c-.219.094-.5.156-.75.156-1.031 0-1.64-.562-2.078-1.609-.172-.422-.36-.672-.719-.719-.187-.015-.25-.093-.25-.187 0-.188.313-.328.625-.328.453 0 .844.281 1.25.86.313.452.64.655 1.031.655s.641-.14 1-.5c.266-.265.47-.5.657-.656"
				/>
			</svg>
		{:else}
			<Code class="size-5" aria-hidden="true" />
		{/if}
	</a>
</footer>
