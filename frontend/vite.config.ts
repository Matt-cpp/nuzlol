import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import { defineConfig } from 'vitest/config';

// SPA servie en fichiers statiques ; l'API est sur la même origine (/api), via le proxy de
// Vite en développement et via Caddy / le reverse proxy en production.
export default defineConfig({
	plugins: [sveltekit({ adapter: adapter({ fallback: 'index.html' }) })],
	server: {
		proxy: {
			'/api': { target: process.env.API_URL ?? 'http://localhost:8000' }
		}
	},
	test: { include: ['src/**/*.test.ts'] }
});
