<script lang="ts">
	type Props = { class?: string };

	let { class: className }: Props = $props();
</script>

<span class={['font-bold tracking-tight text-accent', className]}>OpenLadder</span>
