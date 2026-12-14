<script lang="ts">
	import ChampionIcon from '#lib/components/ChampionIcon.svelte';
	import { champions } from '#lib/state.svelte.ts';
	import type { MemberStats } from '#lib/types.ts';

	let { stats, names }: { stats: MemberStats[]; names: Record<string, string> } = $props();

	const SOURCE = { starter: 'Starter', drop: 'Drop', wheel: 'Roue' };
	const pct = (wins: number, games: number) => (games ? `${Math.round((wins / games) * 100)} %` : '—');
</script>

<div class="all">
	{#each stats as member (member.member_id)}
		<section class="member">
			{#if stats.length > 1}<h3>{names[member.member_id] ?? 'Joueur'}</h3>{/if}
			<dl class="totals">
				<div><dt>Parties</dt><dd>{member.games}</dd></div>
				<div><dt>Victoires</dt><dd>{member.wins} <span class="pct">{pct(member.wins, member.games)}</span></dd></div>
				<div><dt>Kills</dt><dd>{member.kills}</dd></div>
				<div><dt>Captures</dt><dd>{member.captures}</dd></div>
				<div><dt>Morts</dt><dd>{member.deaths}</dd></div>
			</dl>
			{#if member.champions.length}
				<div class="table-frame">
					<div class="table-scroll">
						<table class="data">
							<thead>
								<tr>
									<th scope="col">Champion</th>
									<th scope="col">Obtenu</th>
									<th scope="col" class="num">Parties</th>
									<th scope="col" class="num">V – D</th>
									<th scope="col" class="num">Kills</th>
									<th scope="col" class="num">Captures</th>
									<th scope="col" class="num">Durée de vie</th>
								</tr>
							</thead>
							<tbody>
								{#each member.champions as c (c.champion)}
									<tr class:dead={c.status === 'dead'}>
										<td><span class="champ"><ChampionIcon key={c.champion} size={28} dead={c.status === 'dead'} />{champions.name(c.champion)}{#if c.status === 'dead'}<span class="meta">mort</span>{/if}</span></td>
										<td>{SOURCE[c.source]}</td>
										<td class="num">{c.games}</td>
										<td class="num">{c.wins} – {c.losses}</td>
										<td class="num">{c.kills}</td>
										<td class="num">{c.captures}</td>
										<td class="num">{c.lifetime_games} partie{c.lifetime_games > 1 ? 's' : ''}</td>
									</tr>
								{/each}
							</tbody>
						</table>
					</div>
				</div>
			{/if}
		</section>
	{/each}
</div>

<style>
	.all {
		display: flex;
		flex-direction: column;
		gap: var(--space-8);
	}

	.member {
		display: flex;
		flex-direction: column;
		gap: var(--space-4);
	}

	h3 {
		font-size: var(--text-body);
	}

	/* Cases séparées par des filets ; la dernière ligne s'étire (pas de case vide). */
	.totals {
		display: flex;
		flex-wrap: wrap;
		margin: 0;
		border: 1px solid var(--border-1);
		border-radius: var(--radius);
		background: var(--surface-1);
		overflow: hidden;
	}

	.totals div {
		display: flex;
		flex-direction: column;
		flex: 1 1 120px;
		gap: var(--space-1);
		margin: -1px 0 0 -1px;
		padding: var(--space-3) var(--space-4);
		border-top: 1px solid var(--border-1);
		border-left: 1px solid var(--border-1);
	}

	dt {
		font-size: var(--text-meta);
		line-height: var(--leading-meta);
		color: var(--fg-2);
	}

	dd {
		margin: 0;
		font-size: var(--text-h3);
		font-weight: var(--weight-semibold);
		line-height: var(--leading-tight);
		font-variant-numeric: tabular-nums;
	}

	.pct {
		color: var(--fg-3);
		font-size: var(--text-secondary);
		font-weight: var(--weight-regular);
	}

	.champ {
		display: inline-flex;
		align-items: center;
		gap: var(--space-2);
		white-space: nowrap;
	}

	td {
		white-space: nowrap;
	}

	tr.dead td {
		color: var(--fg-2);
	}
</style>
