<script lang="ts" module>
	import type { QueueRefOut } from '#lib/api/client.ts';

	/** "Tennis · Singles", for text that isn't markup, such as announcements. */
	export function queueLabel(queue: QueueRefOut): string {
		return `${queue.game.name} · ${queue.name}`;
	}
</script>

<script lang="ts">
	type Props = { queue: QueueRefOut };

	let { queue }: Props = $props();
</script>

<span>{queueLabel(queue)}</span>
