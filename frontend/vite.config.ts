import adapter from '@sveltejs/adapter-static';
import { sveltekit } from '@sveltejs/kit/vite';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

// La page d'accueil (/) est une page statique (static/index.html) : la vitrine du site.
// En développement, Vite la sert à la place de l'application pour « / » ; en production,
// Caddy la sert telle quelle et renvoie les autres routes vers le fallback de la SPA (200.html).
function landingPage(): Plugin {
	return {
		name: 'nuzlol-landing',
		configureServer(server) {
			server.middlewares.use((req, _res, next) => {
				if (req.url === '/' || req.url?.startsWith('/?')) req.url = `/index.html${req.url.slice(1)}`;
				next();
			});
		}
	};
}

// SPA servie en fichiers statiques ; l'API est sur la même origine (/api), via le proxy de
// Vite en développement et via Caddy / le reverse proxy en production.
export default defineConfig({
	plugins: [landingPage(), sveltekit({ adapter: adapter({ fallback: '200.html' }) })],
	server: {
		proxy: {
			'/api': { target: process.env.API_URL ?? 'http://localhost:8000' }
		}
	},
	test: { include: ['src/**/*.test.ts'] }
});
