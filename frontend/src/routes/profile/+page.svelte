<script lang="ts">
	import { goto } from '$app/navigation';
	import { ApiError, api, errorMessage } from '#lib/api.ts';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { champions, session, toasts } from '#lib/state.svelte.ts';
	import type { Records, RiotAccount, Verification } from '#lib/types.ts';

	let riotId = $state('');
	let verification = $state<Verification | null>(null);
	let checking = $state(false);
	let search = $state('');
	let unowned = $state<Set<number>>(new Set());
	let dirty = $state(false);
	let records = $state<Records | null>(null);

	$effect(() => {
		if (session.me) api.get<Records>('/me/records').then((r) => (records = r));
	});

	$effect(() => {
		if (session.loaded && !session.me) goto('/', { replaceState: true });
	});

	$effect(() => {
		if (session.me && !dirty) unowned = new Set(session.me.user.unowned_champions);
	});

	const filtered = $derived(
		champions.list
			.filter((c) => c.name.toLowerCase().includes(search.trim().toLowerCase()))
			.sort((a, b) => a.name.localeCompare(b.name, 'fr'))
	);

	// La vérification en cours survit à un rechargement de la page.
	const STORED = 'nuzlol:verification';
	let checkStatus = $state('');

	$effect(() => {
		const saved = sessionStorage.getItem(STORED);
		if (!saved) return;
		const restored = JSON.parse(saved) as Verification;
		if (new Date(restored.expires_at).getTime() > Date.now()) verification = restored;
		else sessionStorage.removeItem(STORED);
	});

	function setVerification(value: Verification | null) {
		verification = value;
		checkStatus = '';
		if (value) sessionStorage.setItem(STORED, JSON.stringify(value));
		else sessionStorage.removeItem(STORED);
	}

	// Riot met parfois une à deux minutes à voir la nouvelle icône : on revérifie tout seul.
	$effect(() => {
		if (!verification) return;
		const timer = setInterval(() => check(true), 10_000);
		return () => clearInterval(timer);
	});

	async function startLink(event: SubmitEvent) {
		event.preventDefault();
		try {
			setVerification(await api.post<Verification>('/riot-accounts/verifications', { riot_id: riotId }));
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	async function check(automatic = false) {
		if (!verification || checking) return;
		checking = true;
		try {
			const account = await api.post<RiotAccount>(`/riot-accounts/verifications/${verification.id}/check`);
			toasts.push(`${account.game_name}#${account.tag_line} est lié à ton profil`, 'success');
			setVerification(null);
			riotId = '';
			await session.refresh();
		} catch (error) {
			const pending = error instanceof ApiError && (error.code === 'icon_mismatch' || error.status === 503);
			if (pending) checkStatus = errorMessage(error);
			else setVerification(null);
			if (!automatic || !pending) toasts.push(errorMessage(error), 'error');
		} finally {
			checking = false;
		}
	}

	async function unlink(account: RiotAccount) {
		if (!confirm(`Délier ${account.game_name}#${account.tag_line} ?`)) return;
		try {
			await api.delete(`/riot-accounts/${account.id}`);
			await session.refresh();
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	function toggle(key: number) {
		const next = new Set(unowned);
		if (next.has(key)) next.delete(key);
		else next.add(key);
		unowned = next;
		dirty = true;
	}

	async function saveUnowned() {
		try {
			await api.put('/me/unowned', { champions: [...unowned] });
			await session.refresh();
			dirty = false;
			toasts.push('Liste enregistrée', 'success');
		} catch (error) {
			toasts.push(errorMessage(error), 'error');
		}
	}

	const minutesLeft = (iso: string) => Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60000));
</script>

{#if session.me}
	<h1>Profil</h1>

	<section class="card stack">
		<h2>Comptes Riot</h2>
		{#each session.me.riot_accounts as account (account.id)}
			<div class="row account">
				{#if account.profile_icon_id !== null}
					<img src={champions.profileIcon(account.profile_icon_id)} alt="" width="44" height="44" />
				{/if}
				<div>
					<strong>{account.game_name}#{account.tag_line}</strong>
					<div class="faint">{account.platform.toUpperCase()} · niveau {account.summoner_level ?? '?'}</div>
				</div>
				<button class="btn small danger" onclick={() => unlink(account)}>Délier</button>
			</div>
		{:else}
			<p class="muted">Aucun compte lié. Tes parties ne peuvent pas être suivies tant qu'aucun compte n'est vérifié.</p>
		{/each}

		{#if verification}
			<div class="verify">
				<p>
					Pour prouver que <strong>{verification.game_name}#{verification.tag_line}</strong> t'appartient,
					mets cette icône d'invocateur dans le client League of Legends, puis clique sur « Vérifier ».
				</p>
				<div class="row">
					<img class="icon" src={champions.profileIcon(verification.expected_icon_id)} alt="Icône n°{verification.expected_icon_id}" width="72" height="72" />
					<div class="faint">Icône n°{verification.expected_icon_id}<br />Expire dans {minutesLeft(verification.expires_at)} min</div>
				</div>
				<div class="row">
					<button class="btn primary" onclick={() => check()} disabled={checking}>Vérifier</button>
					<button class="btn ghost" onclick={() => setVerification(null)}>Annuler</button>
				</div>
				<p class="faint" aria-live="polite">
					{checkStatus || 'Vérification automatique toutes les 10 secondes.'}
				</p>
				<p class="faint">Tu pourras remettre ton icône habituelle juste après.</p>
			</div>
		{:else}
			<form class="row" onsubmit={startLink}>
				<label class="sr-only" for="riot-id">Riot ID</label>
				<input id="riot-id" type="text" placeholder="Nom#TAG" bind:value={riotId} required maxlength="64" />
				<button class="btn" type="submit">Lier un compte</button>
			</form>
		{/if}
	</section>

	{#if records && records.runs.length}
		<section class="card stack">
			<h2>Mes runs et records</h2>
			<div class="table-wrap">
				<table>
					<thead>
						<tr><th scope="col">Run</th><th scope="col">Statut</th><th scope="col">Parties</th><th scope="col">Victoires</th><th scope="col">Captures</th><th scope="col">Morts</th></tr>
					</thead>
					<tbody>
						{#each records.runs as run (run.run_id)}
							<tr>
								<td>
									<a href="/runs/{run.run_id}">{run.name}</a>
									{#if run.previous_run_id}<span class="badge">Relance</span>{/if}
									{#if run.run_id === records.longest_run}<span class="badge gold">Plus longue run</span>{/if}
									{#if run.run_id === records.most_captures}<span class="badge capture">Record de captures</span>{/if}
								</td>
								<td>{{ lobby: 'En préparation', active: 'En cours', finished: 'Terminée' }[run.status]}</td>
								<td>{run.games}</td>
								<td>{run.wins}</td>
								<td>{run.captures}</td>
								<td>{run.deaths}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
			{#if records.champions.length}
				<h3>Mes champions les plus joués</h3>
				<div class="top">
					{#each records.champions.slice(0, 8) as c (c.champion)}
						<div class="top-item">
							<ChampionIcon key={c.champion} size={40} />
							<div>
								<strong>{champions.name(c.champion)}</strong>
								<div class="faint">{c.games} partie{c.games > 1 ? 's' : ''} · {Math.round((c.wins / c.games) * 100)} % de victoires · {c.kills} kills</div>
							</div>
						</div>
					{/each}
				</div>
			{/if}
		</section>
	{/if}

	<section class="card stack">
		<div class="row between">
			<h2>Champions que je ne possède pas</h2>
			<button class="btn primary small" onclick={saveUnowned} disabled={!dirty}>Enregistrer ({unowned.size})</button>
		</div>
		<p class="muted">Ils ne te seront jamais proposés en starter, ni donnés par un drop ou la roue.</p>
		<input type="search" placeholder="Rechercher un champion" bind:value={search} />
		<div class="grid">
			{#each filtered as champion (champion.key)}
				<button class="champ" class:off={unowned.has(champion.key)} onclick={() => toggle(champion.key)} aria-pressed={unowned.has(champion.key)}>
					<ChampionIcon key={champion.key} size={48} dead={unowned.has(champion.key)} label />
				</button>
			{/each}
		</div>
	</section>
{/if}

<style>
	section {
		margin-bottom: 1.5rem;
	}

	.account img,
	.icon {
		border-radius: var(--radius-small);
		border: 1px solid var(--line-strong);
	}

	.account button {
		margin-left: auto;
	}

	.verify {
		border: 1px dashed var(--gold);
		border-radius: var(--radius-small);
		padding: 1rem;
		display: grid;
		gap: 0.75rem;
	}

	.verify p {
		margin: 0;
	}

	.between {
		justify-content: space-between;
	}

	.between h2 {
		margin: 0;
	}

	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(84px, 1fr));
		gap: 0.75rem;
		max-height: 520px;
		overflow-y: auto;
		padding: 0.25rem;
	}

	.champ {
		background: none;
		border: 1px solid transparent;
		border-radius: var(--radius-small);
		padding: 0.4rem 0;
		display: flex;
		justify-content: center;
	}

	.champ:hover {
		border-color: var(--line-strong);
	}

	.table-wrap {
		overflow-x: auto;
	}

	table {
		width: 100%;
		border-collapse: collapse;
		font-size: 0.9rem;
	}

	th {
		text-align: left;
		font-size: 0.75rem;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--text-dim);
		padding: 0.35rem 0.5rem;
		border-bottom: 1px solid var(--line);
	}

	td {
		padding: 0.45rem 0.5rem;
		border-bottom: 1px solid var(--line);
	}

	td .badge {
		margin-left: 0.4rem;
	}

	.top {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
		gap: 0.75rem;
	}

	.top-item {
		display: flex;
		gap: 0.6rem;
		align-items: center;
	}

	.champ.off {
		border-color: rgb(226 93 93 / 0.4);
	}
</style>
