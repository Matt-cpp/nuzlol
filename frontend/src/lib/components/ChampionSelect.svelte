<script lang="ts">
	import { champions } from '#lib/state.svelte.ts';

	let {
		value = $bindable(),
		label,
		only
	}: { value: number; label: string; only?: number[] } = $props();

	const options = $derived(
		(only ? champions.list.filter((c) => only.includes(c.key)) : champions.list)
			.slice()
			.sort((a, b) => a.name.localeCompare(b.name, 'fr'))
	);
</script>

<select bind:value aria-label={label}>
	<option value={0} disabled>— Champion —</option>
	{#each options as champion (champion.key)}
		<option value={champion.key}>{champion.name}</option>
	{/each}
</select>
