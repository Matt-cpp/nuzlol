// Géométrie de la roue de capture. Le résultat est décidé par le serveur ; ces fonctions ne
// servent qu'à dessiner les secteurs et à calculer la rotation qui s'arrête sur le résultat.
// Angles en degrés, mesurés dans le sens horaire depuis le haut (où se trouve le pointeur).

export interface Segment {
	key: number;
	weight: number;
	start: number;
	end: number;
}

export function segments(candidates: number[], weights: number[]): Segment[] {
	const total = weights.reduce((sum, w) => sum + Math.max(w, 0), 0);
	if (candidates.length === 0 || total <= 0) return [];
	let angle = 0;
	return candidates.map((key, i) => {
		const weight = Math.max(weights[i] ?? 0, 0);
		const span = (weight / total) * 360;
		const segment = { key, weight, start: angle, end: angle + span };
		angle += span;
		return segment;
	});
}

/**
 * Rotation finale de la roue (sens horaire) pour que le pointeur, en haut, désigne `result`.
 * `offset` ∈ [-1, 1] décale le point d'arrêt dans le secteur (sans jamais en sortir).
 */
export function finalRotation(segs: Segment[], result: number, turns = 6, offset = 0): number {
	const target = segs.find((s) => s.key === result);
	if (!target) throw new Error(`Résultat ${result} absent de la roue`);
	const half = (target.end - target.start) / 2;
	const point = target.start + half + Math.max(-1, Math.min(1, offset)) * half * 0.7;
	return turns * 360 + ((360 - point) % 360);
}

/** Secteur de la roue qui se trouve sous le pointeur après une rotation donnée. */
export function segmentAt(segs: Segment[], rotation: number): Segment | undefined {
	const point = (((360 - (rotation % 360)) % 360) + 360) % 360;
	return segs.find((s) => point >= s.start && point < s.end) ?? segs.at(-1);
}

function polar(cx: number, cy: number, r: number, angle: number): [number, number] {
	const rad = ((angle - 90) * Math.PI) / 180;
	return [cx + r * Math.cos(rad), cy + r * Math.sin(rad)];
}

/** Chemin SVG d'un secteur (un secteur de 360° devient un disque complet). */
export function sectorPath(cx: number, cy: number, r: number, start: number, end: number): string {
	if (end - start >= 359.999) {
		return `M ${cx - r} ${cy} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0 Z`;
	}
	const [x1, y1] = polar(cx, cy, r, start);
	const [x2, y2] = polar(cx, cy, r, end);
	const large = end - start > 180 ? 1 : 0;
	return `M ${cx} ${cy} L ${x1} ${y1} A ${r} ${r} 0 ${large} 1 ${x2} ${y2} Z`;
}

/** Position du libellé d'un secteur (au milieu de l'arc, à `ratio` du rayon). */
export function labelPosition(
	cx: number,
	cy: number,
	r: number,
	seg: Segment,
	ratio = 0.68
): [number, number] {
	return polar(cx, cy, r * ratio, (seg.start + seg.end) / 2);
}

/** Décalage stable dans [-1, 1] dérivé d'une chaîne (même match → même animation). */
export function stableOffset(seed: string): number {
	let hash = 2166136261;
	for (let i = 0; i < seed.length; i++) {
		hash ^= seed.charCodeAt(i);
		hash = Math.imul(hash, 16777619);
	}
	return ((hash >>> 0) / 0xffffffff) * 2 - 1;
}
