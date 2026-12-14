<!--
	Formulaire généré à partir du JSON Schema du ruleset (GET /api/rulesets/schema).
	Une règle ajoutée côté serveur apparaît ici sans modifier le front.
-->
<script lang="ts">
	import { QUEUES } from '#lib/feed.ts';
	import type { JsonSchema as Schema, RulesetConfig } from '#lib/types.ts';

	let { schema, config = $bindable() }: { schema: Schema; config: RulesetConfig } = $props();

	const ENUM_LABELS: Record<string, string> = {
		linear: 'Linéaire (chance × kills)',
		compound: 'Composée (1 − (1 − chance)^kills)',
		kills: 'Pondérée par les kills',
		uniform: 'Chances égales',
		player: 'Un compteur par joueur',
		team: "Compteur partagé par l'équipe"
	};

	const HEADER = new Set(['schema_version', 'name', 'description']);

	function resolve(node: Schema): Schema {
		if (node.$ref) return schema.$defs?.[node.$ref.split('/').pop() ?? ''] ?? node;
		return node;
	}

	const sections = $derived(
		Object.entries(schema.properties ?? {})
			.filter(([key]) => !HEADER.has(key))
			.map(([key, node]) => ({ key, def: resolve(node) }))
	);

	// La configuration reçue du serveur est toujours complète (valeurs par défaut incluses).
	function section(key: string): Record<string, unknown> {
		return (config[key] ?? {}) as Record<string, unknown>;
	}

	function kindOf(field: Schema): 'bool' | 'int' | 'number' | 'enum' | 'nullable-int' | 'int-list' | 'text' {
		if (field.enum) return 'enum';
		if (field.anyOf) {
			const inner = field.anyOf.find((s) => s.type !== 'null');
			if (inner?.type === 'integer' || inner?.type === 'number') return 'nullable-int';
		}
		if (field.type === 'boolean') return 'bool';
		if (field.type === 'integer') return 'int';
		if (field.type === 'number') return 'number';
		if (field.type === 'array' && field.items?.type === 'integer') return 'int-list';
		return 'text';
	}

	function bounds(field: Schema): Schema {
		return field.anyOf?.find((s) => s.type !== 'null') ?? field;
	}

	function setNullable(target: Record<string, unknown>, key: string, raw: string) {
		target[key] = raw.trim() === '' ? null : Number(raw);
	}

	function range(field: Schema): string {
		const { minimum: min, maximum: max } = field;
		if (min !== undefined && max !== undefined) return `Indique une valeur entre ${min} et ${max}.`;
		if (min !== undefined) return `Indique une valeur d'au moins ${min}.`;
		return 'Indique une valeur numérique.';
	}

	function toggleInList(target: Record<string, unknown>, key: string, id: number, on: boolean) {
		const list = new Set((target[key] as number[] | undefined) ?? []);
		if (on) list.add(id);
		else list.delete(id);
		target[key] = [...list].sort((a, b) => a - b);
	}
</script>

<div class="form">
	<section class="group">
		<div class="field">
			<label for="ruleset-name">Nom</label>
			<input id="ruleset-name" type="text" bind:value={config.name} maxlength="80" required />
			<p class="error">Donne un nom au ruleset pour le retrouver à la création d'une run.</p>
		</div>
		<div class="field">
			<label for="ruleset-description">Description <span class="optional">(facultatif)</span></label>
			<textarea id="ruleset-description" bind:value={config.description} maxlength="2000" rows="2"></textarea>
		</div>
	</section>

	{#each sections as { key, def } (key)}
		{@const values = section(key)}
		<fieldset class="group">
			<legend>{def.title ?? key}</legend>
			{#each Object.entries(def.properties ?? {}) as [name, field] (name)}
				{@const kind = kindOf(field)}
				{@const id = `${key}-${name}`}
				{#if kind === 'bool'}
					<label class="choice">
						<input {id} type="checkbox" bind:checked={() => Boolean(values[name]), (v) => (values[name] = v)} />
						<span>{field.description ?? name}</span>
					</label>
				{:else}
					<div class="field">
						{#if kind === 'int-list'}
							<span class="label" id={id}>{field.description ?? name}</span>
						{:else}
							<label for={id}>{field.description ?? name}{#if kind === 'nullable-int'}<span class="optional">{' (facultatif)'}</span>{/if}</label>
						{/if}
						{#if kind === 'enum'}
							<select {id} bind:value={values[name]}>
								{#each field.enum ?? [] as option (option)}
									<option value={option}>{ENUM_LABELS[String(option)] ?? option}</option>
								{/each}
							</select>
						{:else if kind === 'int' || kind === 'number'}
							<input
								{id}
								type="number"
								required
								min={field.minimum}
								max={field.maximum}
								step={kind === 'number' ? 0.01 : 1}
								bind:value={() => values[name] as number, (v) => (values[name] = v)}
							/>
							<p class="error">{range(field)}</p>
						{:else if kind === 'nullable-int'}
							<input
								{id}
								type="number"
								min={bounds(field).minimum}
								max={bounds(field).maximum}
								value={values[name] ?? ''}
								oninput={(e) => setNullable(values, name, e.currentTarget.value)}
							/>
							<p class="hint">Laisse vide pour la valeur par défaut.</p>
							<p class="error">{range(bounds(field))}</p>
						{:else if kind === 'int-list'}
							<div class="choices" role="group" aria-labelledby={id}>
								{#each Object.entries(QUEUES) as [queueId, label] (queueId)}
									<label class="choice">
										<input
											type="checkbox"
											checked={((values[name] as number[] | undefined) ?? []).includes(Number(queueId))}
											onchange={(e) => toggleInList(values, name, Number(queueId), e.currentTarget.checked)}
										/>
										<span>{label} <span class="optional">({queueId})</span></span>
									</label>
								{/each}
							</div>
						{:else}
							<input {id} type="text" bind:value={() => String(values[name] ?? ''), (v) => (values[name] = v)} />
						{/if}
					</div>
				{/if}
			{/each}
		</fieldset>
	{/each}
</div>

<style>
	.form {
		display: flex;
		flex-direction: column;
	}

	.group {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		padding: var(--space-6) 0;
		border-top: 1px solid var(--border-1);
	}

	.group:first-child {
		border-top: 0;
		padding-top: 0;
	}

	legend {
		float: left;
		width: 100%;
		margin: 0;
		font-size: var(--text-body);
		font-weight: var(--weight-semibold);
	}

	legend + * {
		clear: both;
	}

	input[type='number'] {
		max-width: 10rem;
	}

	.choices {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
		gap: 0 var(--space-4);
	}
</style>
