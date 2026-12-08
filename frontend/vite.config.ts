import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import { viteSingleFile } from 'vite-plugin-singlefile';

const isMcpBuild = process.env.CRIVO_MCP_BUILD === '1';

export default defineConfig({
  define: {
    'import.meta.env.VITE_CRIVO_MCP_BUILD': JSON.stringify(isMcpBuild ? '1' : '0'),
  },
  plugins: [
    react(),
    tailwindcss(),
    ...(isMcpBuild ? [viteSingleFile()] : []),
  ],
  build: {
    outDir: isMcpBuild ? 'dist-mcp' : 'dist',
    emptyOutDir: true,
    cssCodeSplit: !isMcpBuild,
    assetsInlineLimit: isMcpBuild ? 10_000_000 : 4096,
  },
  server: {
    port: 5173,
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8000',
        changeOrigin: true,
      },
    },
  },
});
