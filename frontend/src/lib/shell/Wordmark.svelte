<script lang="ts">
	type Props = { class?: string };

	let { class: className }: Props = $props();
</script>

<!-- The old site's logo gradient, readable in both themes -->
<span
	class={[
		'bg-linear-to-r from-wordmark-from to-wordmark-to bg-clip-text font-bold tracking-tight text-transparent',
		className
	]}
>
	OpenLadder
</span>
