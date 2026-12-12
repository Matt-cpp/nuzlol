<script lang="ts">
	import { page } from '$app/state';
	import { goto } from '$app/navigation';
	import { api, errorMessage } from '#lib/api.ts';
	import RulesetForm from '#lib/components/RulesetForm.svelte';
	import { toasts } from '#lib/state.svelte.ts';
	import type { JsonSchema as Schema, RulesetConfig, RulesetRecord } from '#lib/types.ts';

	const id = $derived(page.params.id ?? '');
	let schema = $state<Schema | null>(null);
	let config = $state<RulesetConfig | null>(null);
	let saving = $state(false);
	let error = $state<string | null>(null);

	$effect(() => {
		const rulesetId = id;
		Promise.all([api.get<Schema>('/rulesets/schema'), api.get<RulesetRecord>(`/rulesets/${rulesetId}`)])
			.then(([s, record]) => {
				schema = s;
				config = record.config;
			})
			.catch((e) => {
				toasts.push(errorMessage(e), 'error');
				goto('/rulesets');
			});
	});

	async function save(event: SubmitEvent) {
		event.preventDefault();
		if (!config) return;
		saving = true;
		error = null;
		try {
			const saved = await api.put<RulesetRecord>(`/rulesets/${id}`, { name: config.name, config });
			config = saved.config;
			toasts.push('Ruleset enregistré', 'success');
		} catch (e) {
			error = errorMessage(e);
		} finally {
			saving = false;
		}
	}
</script>

<p><a href="/rulesets">← Mes règles</a></p>

{#if schema && config}
	<form onsubmit={save} class="stack">
		<div class="row head">
			<h1>{config.name || 'Ruleset'}</h1>
			<button class="btn primary" type="submit" disabled={saving}>Enregistrer</button>
		</div>
		{#if error}<p class="card error" role="alert">{error}</p>{/if}
		<RulesetForm {schema} bind:config />
		<div class="row end">
			<button class="btn primary" type="submit" disabled={saving}>Enregistrer</button>
		</div>
	</form>
{:else}
	<p class="muted">Chargement…</p>
{/if}

<style>
	.head {
		justify-content: space-between;
	}

	.head h1 {
		margin: 0;
	}

	.end {
		justify-content: flex-end;
	}

	.error {
		border-color: var(--loss);
		color: var(--loss);
	}
</style>
