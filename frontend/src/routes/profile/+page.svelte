<!-- Pattern 2 — Détail : le profil du joueur (comptes Riot, records, champions non possédés). -->
<script lang="ts">
	import { goto } from '$app/navigation';
	import { ApiError, api, errorMessage } from '#lib/api.ts';
	import Icon from '#lib/components/Icon.svelte';
	import Tabs from '#lib/components/Tabs.svelte';
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { champions, confirmation, drafts, session, toasts } from '#lib/state.svelte.ts';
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
		if (!session.me || dirty) return;
		// Brouillon de la liste restauré s'il diffère de la liste enregistrée.
		const draft = drafts.load<number[]>('unowned');
		const savedList = session.me.user.unowned_champions;
		if (draft && [...draft].sort().join() !== [...savedList].sort().join()) {
			unowned = new Set(draft);
			dirty = true;
		} else {
			unowned = new Set(savedList);
		}
	});

	$effect(() => {
		if (dirty) drafts.save('unowned', [...unowned]);
	});

	let linkSubmitted = $state(false);
	let linking = $state(false);
	let saving = $state(false);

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
		const form = event.currentTarget as HTMLFormElement;
		linkSubmitted = true;
		if (!form.checkValidity()) {
			form.querySelector<HTMLElement>(':invalid')?.focus();
			return;
		}
		linking = true;
		try {
			setVerification(await api.post<Verification>('/riot-accounts/verifications', { riot_id: riotId }));
			linkSubmitted = false;
		} catch (error) {
			toasts.error(error);
		} finally {
			linking = false;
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
			if (!automatic || !pending) toasts.error(error);
		} finally {
			checking = false;
		}
	}

	async function unlink(account: RiotAccount) {
		const ok = await confirmation.ask({
			title: `Délier le compte « ${account.game_name}#${account.tag_line} » ?`,
			body: 'Ses prochaines parties ne seront plus suivies. Tu pourras le lier à nouveau en revérifiant son icône.',
			confirmLabel: 'Délier le compte'
		});
		if (!ok) return;
		try {
			await api.delete(`/riot-accounts/${account.id}`);
			await session.refresh();
		} catch (error) {
			toasts.error(error);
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
		if (!dirty) {
			toasts.push('Aucun changement à enregistrer', 'info');
			return;
		}
		saving = true;
		try {
			await api.put('/me/unowned', { champions: [...unowned] });
			dirty = false;
			drafts.clear('unowned');
			await session.refresh();
			toasts.push('Liste enregistrée', 'success');
		} catch (error) {
			toasts.error(error);
		} finally {
			saving = false;
		}
	}

	function discardUnowned() {
		drafts.clear('unowned');
		dirty = false;
		unowned = new Set(session.me?.user.unowned_champions ?? []);
	}

	const STATUS = { lobby: 'En préparation', active: 'En cours', finished: 'Terminée' } as const;
	const tabs = $derived([
		{ id: 'comptes', label: 'Comptes Riot', count: session.me?.riot_accounts.length },
		{ id: 'records', label: 'Records', count: records?.runs.length },
		{ id: 'non-possedes', label: 'Champions non possédés', count: unowned.size }
	]);

	const minutesLeft = (iso: string) => Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 60000));
</script>

{#if session.me}
	{@const me = session.me}
	<div class="page">
		<header class="page-head">
			<div class="identity">
				{#if me.user.avatar_url}
					<img class="avatar" src={me.user.avatar_url} alt="" width="56" height="56" />
				{:else}
					<span class="avatar placeholder" aria-hidden="true">{me.user.display_name.slice(0, 1)}</span>
				{/if}
				<div class="titles">
					<h1>{me.user.display_name}</h1>
					<div class="meta-line">
						<span class="status" class:success={me.riot_accounts.length > 0} class:warning={me.riot_accounts.length === 0}>
							{me.riot_accounts.length
								? `${me.riot_accounts.length} compte${me.riot_accounts.length > 1 ? 's' : ''} Riot lié${me.riot_accounts.length > 1 ? 's' : ''}`
								: 'Aucun compte Riot lié'}
						</span>
						<span>{me.runs.length} run{me.runs.length > 1 ? 's' : ''}</span>
					</div>
				</div>
			</div>
		</header>

		<Tabs {tabs} label="Sections du profil">
			{#snippet children(tab)}
				{#if tab === 'comptes'}
					<div class="stack narrow">
						<div class="table-frame">
							{#each me.riot_accounts as account (account.id)}
								<div class="account">
									{#if account.profile_icon_id !== null}
										<img src={champions.profileIcon(account.profile_icon_id)} alt="" width="40" height="40" />
									{/if}
									<div class="account-text">
										<strong>{account.game_name}#{account.tag_line}</strong>
										<span class="meta">{account.platform.toUpperCase()} · niveau {account.summoner_level ?? '?'}</span>
									</div>
									<button class="btn small danger-ghost" onclick={() => unlink(account)} aria-label="Délier le compte {account.game_name}#{account.tag_line}">Délier</button>
								</div>
							{:else}
								<div class="empty">
									<h3>Aucun compte Riot lié</h3>
									<p>Tes parties ne peuvent pas être suivies tant qu'aucun compte n'est vérifié. Lie ton compte ci-dessous : ça prend une minute.</p>
								</div>
							{/each}
						</div>

						{#if verification}
							<section class="panel verify" aria-labelledby="verify-title">
								<h2 id="verify-title">Vérifier {verification.game_name}#{verification.tag_line}</h2>
								<p class="muted">
									Pour prouver que ce compte t'appartient, mets cette icône d'invocateur dans le client
									League of Legends, puis vérifie. Tu pourras remettre ton icône habituelle juste après.
								</p>
								<div class="row">
									<img class="expected" src={champions.profileIcon(verification.expected_icon_id)} alt="Icône n°{verification.expected_icon_id}" width="72" height="72" />
									<div class="secondary">
										<div>Icône n°{verification.expected_icon_id}</div>
										<div class="muted">Expire dans {minutesLeft(verification.expires_at)} min</div>
									</div>
								</div>
								<p class="meta" aria-live="polite">{checkStatus || 'Vérification automatique toutes les 10 secondes.'}</p>
								<div class="row">
									<button class="btn primary" onclick={() => check()} disabled={checking} aria-busy={checking}>Vérifier l'icône</button>
									<button class="btn ghost" onclick={() => setVerification(null)}>Annuler</button>
								</div>
							</section>
						{:else}
							<form class="link" class:submitted={linkSubmitted} onsubmit={startLink} novalidate>
								<div class="field">
									<label for="riot-id">Lier un compte Riot</label>
									<div class="row nowrap">
										<input id="riot-id" type="text" placeholder="Pseudo#EUW" bind:value={riotId} required maxlength="64" pattern=".+#.+" autocomplete="off" />
										<button class="btn" type="submit" disabled={linking} aria-busy={linking}>Lier le compte</button>
									</div>
									<p class="hint">Ton Riot ID, tel qu'il apparaît dans le client : pseudo, # et tag.</p>
									<p class="error">Écris le Riot ID sous la forme Pseudo#TAG, par exemple Faker#KR1.</p>
								</div>
							</form>
						{/if}
					</div>
				{:else if tab === 'records'}
					{#if records && records.runs.length}
						<div class="stack">
							<div class="table-frame">
								<div class="table-scroll">
									<table class="data">
										<thead>
											<tr>
												<th scope="col">Run</th>
												<th scope="col">Statut</th>
												<th scope="col" class="num">Parties</th>
												<th scope="col" class="num">Victoires</th>
												<th scope="col" class="num">Captures</th>
												<th scope="col" class="num">Morts</th>
											</tr>
										</thead>
										<tbody>
											{#each records.runs as run (run.run_id)}
												<tr>
													<td>
														<a class="row-link" href="/runs/{run.run_id}">{run.name}<Icon name="chevronRight" size={14} /></a>
														<div class="meta">
															{[
																run.previous_run_id ? 'Relance' : '',
																run.run_id === records.longest_run ? 'Plus longue run' : '',
																run.run_id === records.most_captures ? 'Record de captures' : ''
															]
																.filter(Boolean)
																.join(' · ')}
														</div>
													</td>
													<td><span class="status" class:success={run.status === 'active'} class:hollow={run.status === 'lobby'}>{STATUS[run.status]}</span></td>
													<td class="num">{run.games}</td>
													<td class="num">{run.wins}</td>
													<td class="num">{run.captures}</td>
													<td class="num">{run.deaths}</td>
												</tr>
											{/each}
										</tbody>
									</table>
								</div>
							</div>
							{#if records.champions.length}
								<section class="stack" aria-labelledby="top-title">
									<h2 id="top-title" class="sub">Champions les plus joués</h2>
									<ul class="top">
										{#each records.champions.slice(0, 8) as c (c.champion)}
											<li>
												<ChampionIcon key={c.champion} size={40} />
												<div>
													<div class="top-name">{champions.name(c.champion)}</div>
													<div class="meta">{c.games} partie{c.games > 1 ? 's' : ''} · {Math.round((c.wins / c.games) * 100)} % de victoires · {c.kills} kills</div>
												</div>
											</li>
										{/each}
									</ul>
								</section>
							{/if}
						</div>
					{:else if records}
						<div class="panel empty">
							<h3>Pas encore de records</h3>
							<p>Tes runs, victoires et captures s'afficheront ici dès ta première partie comptée.</p>
							<a class="btn" href="/runs">Voir mes runs</a>
						</div>
					{:else}
						<div class="skeleton" style="height: 240px" aria-busy="true" aria-label="Chargement"></div>
					{/if}
				{:else if tab === 'non-possedes'}
					<div class="stack">
						<p class="lede">Ces champions ne te seront jamais proposés en starter, ni donnés par un drop ou la roue. Sélectionne ceux que tu ne possèdes pas.</p>
						<div class="list-toolbar">
							<div class="field search-field">
								<label for="champion-search">Rechercher un champion</label>
								<div class="search">
									<Icon name="search" />
									<input id="champion-search" type="search" bind:value={search} placeholder="Nom du champion" />
								</div>
							</div>
						</div>
						<div class="table-frame">
							{#if filtered.length}
								<div class="grid">
									{#each filtered as champion (champion.key)}
										<button class="champ" class:off={unowned.has(champion.key)} onclick={() => toggle(champion.key)} aria-pressed={unowned.has(champion.key)}>
											<ChampionIcon key={champion.key} size={48} dead={unowned.has(champion.key)} label />
										</button>
									{/each}
								</div>
							{:else}
								<div class="empty">
									<h3>Aucun champion ne correspond</h3>
									<p>Aucun nom ne contient « {search.trim()} ».</p>
									<button class="btn" onclick={() => (search = '')}>Effacer la recherche</button>
								</div>
							{/if}
							<div class="save-bar">
								<span class="secondary muted">
									{unowned.size} champion{unowned.size > 1 ? 's' : ''} non possédé{unowned.size > 1 ? 's' : ''}{dirty ? ' · modifications non enregistrées' : ''}
								</span>
								<div class="row">
									{#if dirty}<button class="btn ghost" onclick={discardUnowned}>Annuler les modifications</button>{/if}
									<button class="btn primary" onclick={saveUnowned} disabled={saving} aria-busy={saving}>Enregistrer la liste</button>
								</div>
							</div>
						</div>
					</div>
				{/if}
			{/snippet}
		</Tabs>
	</div>
{/if}

<style>
	.identity {
		display: flex;
		align-items: center;
		gap: var(--space-4);
	}

	.avatar {
		width: 56px;
		height: 56px;
		border-radius: 50%;
		flex: none;
	}

	.placeholder {
		display: grid;
		place-items: center;
		background: var(--surface-2);
		border: 1px solid var(--border-2);
		font-size: var(--text-h2);
		font-weight: var(--weight-semibold);
	}

	.titles {
		display: flex;
		flex-direction: column;
		gap: var(--space-2);
	}

	.narrow {
		max-width: 720px;
	}

	.account {
		display: flex;
		align-items: center;
		gap: var(--space-3);
		padding: var(--space-3) var(--space-4);
	}

	.account + .account {
		border-top: 1px solid var(--border-1);
	}

	.account img,
	.expected {
		border-radius: var(--radius-small);
		border: 1px solid var(--border-2);
	}

	.account-text {
		display: flex;
		flex-direction: column;
		flex: 1;
		min-width: 0;
	}

	.account-text strong {
		font-weight: var(--weight-medium);
	}

	.verify {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
		border-color: color-mix(in srgb, var(--accent) 40%, transparent);
	}

	.verify h2 {
		font-size: var(--text-h3);
	}

	.link .nowrap {
		flex-wrap: nowrap;
	}

	.link input {
		flex: 1;
	}

	.sub {
		font-size: var(--text-h3);
	}

	.top {
		list-style: none;
		margin: 0;
		padding: 0;
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
		gap: var(--space-4);
	}

	.top li {
		display: flex;
		gap: var(--space-3);
		align-items: center;
	}

	.top-name {
		font-weight: var(--weight-medium);
	}

	.grid {
		display: grid;
		grid-template-columns: repeat(auto-fill, minmax(88px, 1fr));
		gap: var(--space-2);
		max-height: 520px;
		overflow-y: auto;
		padding: var(--space-4);
	}

	.champ {
		display: flex;
		justify-content: center;
		padding: var(--space-2) 0;
		border: 1px solid transparent;
		border-radius: var(--radius-small);
		background: none;
		transition:
			background-color var(--motion-150) ease,
			border-color var(--motion-150) ease;
	}

	.champ:hover {
		background: var(--surface-2);
		border-color: var(--border-1);
	}

	.champ.off {
		border-color: color-mix(in srgb, var(--danger) 45%, transparent);
		background: color-mix(in srgb, var(--danger) 6%, transparent);
	}

	.save-bar {
		position: sticky;
		bottom: 0;
		display: flex;
		flex-wrap: wrap;
		align-items: center;
		justify-content: space-between;
		gap: var(--space-3);
		padding: var(--space-3) var(--space-4);
		border-top: 1px solid var(--border-1);
		background: var(--surface-1);
	}
</style>
