<script lang="ts">
	type Props = {
		/** The size of what it stands in for, so the layout doesn't shift. */
		class?: string;
	};

	let { class: className }: Props = $props();
</script>

<!-- Two elements, because the delayed fade-in and the pulse both animate opacity -->
<div aria-hidden="true" class={['animate-appear', className]}>
	<div class="size-full rounded-lg bg-surface-2 motion-safe:animate-pulse"></div>
</div>
