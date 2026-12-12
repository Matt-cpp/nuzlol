<script lang="ts">
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { champions } from '#lib/state.svelte.ts';
	import type { MemberStats } from '#lib/types.ts';

	let { stats, names }: { stats: MemberStats[]; names: Record<string, string> } = $props();

	const SOURCE = { starter: 'Starter', drop: 'Drop', wheel: 'Roue' };
	const pct = (wins: number, games: number) => (games ? `${Math.round((wins / games) * 100)} %` : '—');
</script>

{#each stats as member (member.member_id)}
	<section class="member">
		{#if stats.length > 1}<h3>{names[member.member_id] ?? 'Joueur'}</h3>{/if}
		<dl class="totals">
			<div><dt>Parties</dt><dd>{member.games}</dd></div>
			<div><dt>Victoires</dt><dd>{member.wins} <span class="faint">({pct(member.wins, member.games)})</span></dd></div>
			<div><dt>Kills</dt><dd>{member.kills}</dd></div>
			<div><dt>Captures</dt><dd>{member.captures}</dd></div>
			<div><dt>Morts</dt><dd>{member.deaths}</dd></div>
		</dl>
		{#if member.champions.length}
			<div class="table-wrap">
				<table>
					<thead>
						<tr>
							<th scope="col">Champion</th>
							<th scope="col">Obtenu</th>
							<th scope="col">Parties</th>
							<th scope="col">V – D</th>
							<th scope="col">Kills</th>
							<th scope="col" title="Champions capturés pendant ses parties">Captures</th>
							<th scope="col" title="Parties jouées par le joueur pendant qu'il était vivant">Durée de vie</th>
						</tr>
					</thead>
					<tbody>
						{#each member.champions as c (c.champion)}
							<tr class:dead={c.status === 'dead'}>
								<td><div class="champ"><ChampionIcon key={c.champion} size={28} dead={c.status === 'dead'} /> {champions.name(c.champion)}</div></td>
								<td>{SOURCE[c.source]}</td>
								<td>{c.games}</td>
								<td>{c.wins} – {c.losses}</td>
								<td>{c.kills}</td>
								<td>{c.captures}</td>
								<td>{c.lifetime_games} partie{c.lifetime_games > 1 ? 's' : ''}{c.status === 'dead' ? ' (mort)' : ''}</td>
							</tr>
						{/each}
					</tbody>
				</table>
			</div>
		{/if}
	</section>
{/each}

<style>
	.member + .member {
		margin-top: 1.5rem;
	}

	.totals {
		display: flex;
		flex-wrap: wrap;
		gap: 0.5rem 1.5rem;
		margin: 0 0 0.8rem;
	}

	.totals div {
		display: flex;
		flex-direction: column;
	}

	dt {
		font-size: 0.75rem;
		text-transform: uppercase;
		letter-spacing: 0.06em;
		color: var(--text-dim);
	}

	dd {
		margin: 0;
		font-size: 1.15rem;
		font-weight: 700;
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
		white-space: nowrap;
	}

	td {
		padding: 0.4rem 0.5rem;
		border-bottom: 1px solid var(--line);
		white-space: nowrap;
	}

	.champ {
		display: flex;
		align-items: center;
		gap: 0.5rem;
	}

	tr.dead td {
		color: var(--text-dim);
	}
</style>
