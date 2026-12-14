<!--
	Onglets d'une page Détail : l'onglet courant vit dans l'URL (?onglet=…), donc un rechargement
	ou un lien partagé ouvre le bon onglet. Flèches gauche/droite, Début/Fin au clavier.
-->
<script lang="ts">
	import type { Snippet } from 'svelte';
	import { page } from '$app/state';
	import { goto } from '$app/navigation';

	let {
		tabs,
		label,
		children
	}: {
		tabs: { id: string; label: string; count?: number }[];
		label: string;
		children: Snippet<[string]>;
	} = $props();

	const current = $derived.by(() => {
		const wanted = page.url.searchParams.get('onglet');
		return tabs.some((t) => t.id === wanted) ? (wanted as string) : (tabs[0]?.id ?? '');
	});

	let list: HTMLDivElement;

	function select(id: string, focus = false) {
		const url = new URL(page.url.href);
		if (id === tabs[0]?.id) url.searchParams.delete('onglet');
		else url.searchParams.set('onglet', id);
		goto(url, { replace: true, reset: false });
		if (focus) list.querySelector<HTMLButtonElement>(`#tab-${id}`)?.focus();
	}

	function onkeydown(event: KeyboardEvent) {
		const index = tabs.findIndex((t) => t.id === current);
		const moves: Record<string, number> = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 };
		if (!(event.key in moves)) return;
		event.preventDefault();
		const next = tabs[(moves[event.key]! + tabs.length) % tabs.length];
		if (next) select(next.id, true);
	}
</script>

<div class="tabs" role="tablist" aria-label={label} bind:this={list} tabindex="-1" {onkeydown}>
	{#each tabs as tab (tab.id)}
		<button
			type="button"
			role="tab"
			id="tab-{tab.id}"
			aria-selected={tab.id === current}
			aria-controls="panel-{tab.id}"
			tabindex={tab.id === current ? 0 : -1}
			onclick={() => select(tab.id)}
		>
			{tab.label}
			{#if tab.count !== undefined}<span class="count">{tab.count}</span>{/if}
		</button>
	{/each}
</div>
<div class="panel-body" role="tabpanel" id="panel-{current}" aria-labelledby="tab-{current}">
	{@render children(current)}
</div>
