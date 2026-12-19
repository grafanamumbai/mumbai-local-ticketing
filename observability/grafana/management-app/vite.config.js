import { defineConfig } from 'vite';

// Grafana 11.4 supplies these shared modules to SystemJS plugins at runtime.
const shared = new Set(['@grafana/data', '@grafana/runtime', '@grafana/ui',
  'react', 'react-dom', 'react-router-dom', 'rxjs', 'rxjs/operators', '@emotion/css']);

export default defineConfig({
  define: { 'process.env.NODE_ENV': '"production"' },
  esbuild: { jsx: 'transform', jsxFactory: 'React.createElement', jsxFragment: 'React.Fragment' },
  publicDir: 'public',
  build: {
    target: 'es2020',
    rollupOptions: {
      input: 'src/module.jsx',
      // Vite app builds drop entry exports by default; Grafana needs `export const plugin`
      preserveEntrySignatures: 'exports-only',
      external: (id) => shared.has(id),
      output: { format: 'system', entryFileNames: 'module.js', inlineDynamicImports: true },
      onwarn(warning, warn) {
        if (warning.code === 'UNRESOLVED_IMPORT') throw new Error(warning.message);
        warn(warning);
      }
    }
  }
});
