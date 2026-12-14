<script lang="ts">
	import { goto } from '$app/navigation';
	import { api } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import { session, toasts } from '#lib/state.svelte.ts';
	import type { AuthConfig, RunSummary } from '#lib/types.ts';

	let config = $state<AuthConfig | null>(null);
	let devName = $state('');
	let choosing = $state(false);
	let routed = false; // décision prise une seule fois par arrivée sur la page

	const openRuns = $derived((session.me?.runs ?? []).filter((r) => r.status !== 'finished'));

	$effect(() => {
		if (!session.me) {
			// Déconnecté : la page d'accueil statique (/) présente le site et la connexion Discord.
			// Seule la connexion de développement, sans Discord, se fait ici.
			api.get<AuthConfig>('/auth/config').then((c) => {
				if (c.dev_login) config = c;
				else location.replace('/');
			});
			return;
		}
		if (routed) return;
		routed = true;
		// En arrivant : une seule run en cours → on y va directement (et elle devient active).
		if (openRuns.length === 0) goto('/runs', { replaceState: true });
		else if (openRuns.length === 1) choose(openRuns[0]!);
		else choosing = true;
	});

	async function choose(run: RunSummary) {
		try {
			if (!run.is_active) await api.put('/me/active-run', { run_id: run.id });
			await session.refresh();
			goto(`/runs/${run.id}`, { replaceState: true });
		} catch (error) {
			toasts.error(error);
		}
	}

	const kindLabel = (run: RunSummary) => (run.kind === 'solo' ? 'Solo' : `Équipe · ${run.member_count} joueurs`);

	async function devLogin(event: SubmitEvent) {
		event.preventDefault();
		const form = event.currentTarget as HTMLFormElement;
		if (!form.checkValidity()) {
			form.classList.add('submitted');
			form.querySelector<HTMLElement>(':invalid')?.focus();
			return;
		}
		try {
			await api.post('/auth/dev-login', { display_name: devName });
			await session.refresh();
		} catch (error) {
			toasts.error(error);
		}
	}
</script>

{#if !session.me}
	{#if config?.dev_login}
		<div class="page dev-page">
			<header class="titles">
				<h1>Connexion de développement</h1>
				<p class="lede">Ce serveur accepte une connexion locale sans Discord. Choisis un pseudo pour commencer.</p>
			</header>
			<form class="dev card" onsubmit={devLogin} novalidate>
				<div class="field">
					<label for="dev-name">Pseudo</label>
					<div class="row nowrap">
						<input id="dev-name" type="text" bind:value={devName} required maxlength="40" autocomplete="nickname" />
						<button class="btn primary" type="submit">Se connecter</button>
					</div>
					<p class="error">Indique un pseudo pour te connecter.</p>
				</div>
				{#if config.discord}
					<a class="btn" href="/api/auth/discord/login" data-sveltekit-reload>Se connecter avec Discord</a>
				{/if}
			</form>
		</div>
	{/if}
{:else if choosing}
	<div class="page choose">
		<header class="titles">
			<h1>Sur quelle run joues-tu aujourd'hui ?</h1>
			<p class="lede">Tes prochaines parties compteront pour la run choisie. Tu pourras en changer à tout moment.</p>
		</header>
		<ul class="picker" aria-label="Runs en cours">
			{#each openRuns as run (run.id)}
				<li>
					<button class="pick" onclick={() => choose(run)}>
						<span class="pick-text">
							<span class="pick-name">{run.name}</span>
							<span class="meta-line">
								<span>{kindLabel(run)}</span>
								<span class="status" class:success={run.status === 'active'}>{run.status === 'lobby' ? 'En préparation' : 'En cours'}</span>
								{#if run.is_active}<span class="status accent">Run active</span>{/if}
							</span>
						</span>
						<Icon name="chevronRight" size={20} />
					</button>
				</li>
			{/each}
		</ul>
	</div>
{/if}

<style>
	.dev-page,
	.choose {
		max-width: 640px;
		margin: 0 auto;
	}

	.dev {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		padding: var(--space-6);
	}

	.nowrap {
		flex-wrap: nowrap;
	}

	.nowrap input {
		flex: 1;
	}

	.picker {
		list-style: none;
		margin: 0;
		padding: 0;
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		background: var(--surface-1);
		overflow: hidden;
	}

	.picker li + li {
		border-top: 1px solid var(--border-1);
	}

	.pick {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-4);
		width: 100%;
		min-height: 72px;
		padding: var(--space-4) var(--space-6);
		border: 0;
		background: none;
		text-align: left;
		color: var(--fg-3);
		transition: background-color var(--motion-150) ease;
	}

	.pick:hover {
		background: var(--surface-2);
		color: var(--accent);
	}

	.pick-text {
		display: flex;
		flex-direction: column;
		gap: var(--space-1);
	}

	.pick-name {
		color: var(--fg);
		font-weight: var(--weight-medium);
	}
</style>
