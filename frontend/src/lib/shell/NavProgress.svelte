<script lang="ts">
	import { navigating } from '$app/state';
</script>

<!-- Kit's route announcer tells screen readers about the new page, so this is only for the eye.
	It shows after 150 ms, so a fast navigation never flashes it -->
{#if navigating.to}
	<div aria-hidden="true" class="fixed inset-x-0 top-0 z-50 h-0.5 animate-appear overflow-hidden">
		<div class="bar h-full w-1/3 bg-accent"></div>
	</div>
{/if}

<style>
	@media (prefers-reduced-motion: no-preference) {
		.bar {
			animation: ol-nav-progress 1.2s ease-in-out infinite;
		}
	}
	@keyframes ol-nav-progress {
		from {
			transform: translateX(-100%);
		}
		to {
			transform: translateX(300%);
		}
	}
</style>
