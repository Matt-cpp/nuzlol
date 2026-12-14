<script lang="ts">
	import { champions } from '#lib/state.svelte.ts';

	let {
		value = $bindable(),
		id,
		labelledby,
		invalid = false,
		onblur,
		only
	}: {
		value: number;
		/** Associe le champ à un <label for> visible… */
		id?: string;
		/** …ou à un intitulé visible existant (en-tête de colonne). */
		labelledby?: string;
		invalid?: boolean;
		onblur?: () => void;
		only?: number[];
	} = $props();

	const options = $derived(
		(only ? champions.list.filter((c) => only.includes(c.key)) : champions.list)
			.slice()
			.sort((a, b) => a.name.localeCompare(b.name, 'fr'))
	);
</script>

<select bind:value {id} aria-labelledby={labelledby} aria-invalid={invalid || undefined} {onblur}>
	<option value={0} disabled>Choisir un champion</option>
	{#each options as champion (champion.key)}
		<option value={champion.key}>{champion.name}</option>
	{/each}
</select>
