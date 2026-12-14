<!-- Icônes monochromes au trait (style Lucide), décoratives par défaut. -->
<script lang="ts" module>
	const PATHS = {
		menu: 'M4 6h16M4 12h16M4 18h16',
		close: 'M6 6l12 12M18 6L6 18',
		search: 'M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4',
		chevronRight: 'M9 6l6 6-6 6',
		chevronLeft: 'M15 6l-6 6 6 6',
		chevronDown: 'M6 9l6 6 6-6',
		arrowUp: 'M12 19V5M6 11l6-6 6 6',
		arrowDown: 'M12 5v14M6 13l6 6 6-6',
		plus: 'M12 5v14M5 12h14',
		copy: 'M9 9h10v10H9zM5 15V5h10',
		refresh: 'M20 11a8 8 0 0 0-14.9-3M4 4v4h4M4 13a8 8 0 0 0 14.9 3M20 20v-4h-4',
		replay: 'M12 3a9 9 0 1 1-9 9M3 4v5h5M12 8v4l3 2',
		logout: 'M15 4h4v16h-4M10 8l-4 4 4 4M6 12h11',
		trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 13h10l1-13M9 7V4h6v3'
	} as const;
	export type IconName = keyof typeof PATHS;
</script>

<script lang="ts">
	let { name, size = 16 }: { name: IconName; size?: number } = $props();
</script>

<svg
	width={size}
	height={size}
	viewBox="0 0 24 24"
	fill="none"
	stroke="currentColor"
	stroke-width="1.75"
	stroke-linecap="round"
	stroke-linejoin="round"
	aria-hidden="true"
	focusable="false"
>
	<path d={PATHS[name]} />
</svg>
