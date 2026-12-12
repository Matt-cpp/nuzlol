import { describe, expect, it } from 'vitest';
import { finalRotation, sectorPath, segmentAt, segments, stableOffset } from './wheel';

describe('segments', () => {
	it('répartit les 360° selon les poids', () => {
		const segs = segments([10, 20, 30], [1, 2, 1]);
		expect(segs.map((s) => [s.start, s.end])).toEqual([
			[0, 90],
			[90, 270],
			[270, 360]
		]);
	});

	it('ignore les poids nuls et gère le vide', () => {
		expect(segments([], [])).toEqual([]);
		expect(segments([1, 2], [0, 0])).toEqual([]);
		expect(segments([1, 2], [0, 3]).map((s) => s.end - s.start)).toEqual([0, 360]);
	});
});

describe('finalRotation', () => {
	const segs = segments([10, 20, 30, 40], [3, 1, 2, 1]);

	it('arrête toujours la roue sur le résultat du serveur', () => {
		for (const result of [10, 20, 30, 40]) {
			for (const offset of [-1, -0.5, 0, 0.5, 1]) {
				const rotation = finalRotation(segs, result, 6, offset);
				expect(segmentAt(segs, rotation)?.key).toBe(result);
				expect(rotation).toBeGreaterThanOrEqual(6 * 360);
			}
		}
	});

	it('refuse un résultat absent de la roue', () => {
		expect(() => finalRotation(segs, 99)).toThrow();
	});
});

describe('outils', () => {
	it('dessine un disque complet pour un seul candidat', () => {
		expect(sectorPath(50, 50, 40, 0, 360)).toContain('a 40 40');
	});

	it('produit un décalage stable dans [-1, 1]', () => {
		const a = stableOffset('EUW1_123');
		expect(a).toBe(stableOffset('EUW1_123'));
		expect(Math.abs(a)).toBeLessThanOrEqual(1);
		expect(a).not.toBe(stableOffset('EUW1_124'));
	});
});
