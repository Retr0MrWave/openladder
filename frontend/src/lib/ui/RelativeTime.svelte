<script lang="ts">
	import { formatDate, formatRelative } from '#lib/format.ts';

	type Props = { iso: string };

	let { iso }: Props = $props();
</script>

<time datetime={iso} title={formatDate(iso)}>{formatRelative(iso)}</time>
