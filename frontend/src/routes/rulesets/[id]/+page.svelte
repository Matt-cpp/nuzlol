<!-- Pattern 3 — Formulaire (page) : édition d'un ruleset, colonne étroite, actions collantes. -->
<script lang="ts">
	import { page } from '$app/state';
	import { beforeNavigate, goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import RulesetForm from '#lib/components/RulesetForm.svelte';
	import { confirmation, drafts, toasts } from '#lib/state.svelte.ts';
	import type { JsonSchema as Schema, RulesetConfig, RulesetRecord } from '#lib/types.ts';

	const id = $derived(page.params.id ?? '');
	let schema = $state<Schema | null>(null);
	let config = $state<RulesetConfig | null>(null);
	let saved = $state('');
	let saving = $state(false);
	let submitted = $state(false);
	let restored = $state(false);
	let error = $state<string | null>(null);

	const draftKey = $derived(`ruleset:${id}`);
	const dirty = $derived(config !== null && JSON.stringify(config) !== saved);

	$effect(() => {
		const rulesetId = id;
		Promise.all([api.get<Schema>('/rulesets/schema'), api.get<RulesetRecord>(`/rulesets/${rulesetId}`)])
			.then(([s, record]) => {
				schema = s;
				saved = JSON.stringify(record.config);
				const draft = drafts.load<RulesetConfig>(`ruleset:${rulesetId}`);
				restored = draft !== null && JSON.stringify(draft) !== saved;
				config = restored ? draft : record.config;
			})
			.catch((e) => {
				toasts.error(e);
				goto('/rulesets');
			});
	});

	// Brouillon : chaque modification est conservée dans le navigateur jusqu'à l'enregistrement.
	$effect(() => {
		if (!config) return;
		if (dirty) drafts.save(draftKey, config);
		else drafts.clear(draftKey);
	});

	function discardDraft() {
		config = JSON.parse(saved) as RulesetConfig;
		restored = false;
	}

	beforeNavigate((navigation) => {
		if (!dirty || saving || navigation.type === 'leave') return;
		const to = navigation.to?.url;
		navigation.cancel();
		confirmation
			.ask({
				title: 'Quitter sans enregistrer ?',
				body: 'Tes modifications restent en brouillon dans ce navigateur : tu les retrouveras en rouvrant ce ruleset.',
				confirmLabel: 'Quitter la page',
				tone: 'primary'
			})
			.then((ok) => {
				if (ok && to) {
					saved = JSON.stringify(config);
					goto(to);
				}
			});
	});

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (!config) return;
		const form = event.currentTarget as HTMLFormElement;
		submitted = true;
		if (!form.checkValidity()) {
			const first = form.querySelector<HTMLElement>(':invalid');
			first?.focus();
			first?.scrollIntoView({ block: 'center' });
			return;
		}
		saving = true;
		error = null;
		try {
			const result = await api.put<RulesetRecord>(`/rulesets/${id}`, { name: config.name, config });
			config = result.config;
			saved = JSON.stringify(result.config);
			restored = false;
			submitted = false;
			drafts.clear(draftKey);
			toasts.push('Ruleset enregistré', 'success');
		} catch (e) {
			error = e instanceof Error ? e.message : String(e);
			toasts.error(e);
		} finally {
			saving = false;
		}
	}
</script>

<div class="page form-page">
	<header class="titles">
		<nav class="crumbs" aria-label="Fil d'Ariane">
			<a href="/rulesets">Mes règles</a><Icon name="chevronRight" size={12} /><span aria-current="page">{config?.name || 'Ruleset'}</span>
		</nav>
		<h1>{config?.name || 'Ruleset'}</h1>
		<p class="lede">Les champs vides prennent la valeur par défaut. Les runs déjà créées ne changent pas.</p>
	</header>

	{#if restored}
		<div class="callout accent">
			<span>Brouillon non enregistré restauré.</span>
			<button class="btn small ghost" onclick={discardDraft}>Abandonner le brouillon</button>
		</div>
	{/if}

	{#if schema && config}
		<form onsubmit={save} class:submitted novalidate>
			{#if error}<p class="callout danger" role="alert">{error}</p>{/if}
			<RulesetForm {schema} bind:config />
			<div class="sticky-actions">
				<span class="meta">{dirty ? 'Modifications non enregistrées' : 'Tout est enregistré'}</span>
				<div class="row">
					<a class="btn" href="/rulesets">Annuler</a>
					<button class="btn primary" type="submit" aria-busy={saving} disabled={saving}>Enregistrer le ruleset</button>
				</div>
			</div>
		</form>
	{:else}
		<div class="stack" aria-busy="true" aria-label="Chargement">
			<div class="skeleton" style="height: 120px"></div>
			<div class="skeleton" style="height: 320px"></div>
		</div>
	{/if}
</div>

<style>
	.form-page {
		max-width: 720px;
		margin: 0 auto;
	}

	.titles {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}

	.sticky-actions {
		position: sticky;
		bottom: 0;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		margin-top: var(--space-6);
		padding: var(--space-4) 0;
		border-top: 1px solid var(--border-1);
		background: var(--surface-0);
	}
</style>
