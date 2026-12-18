import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// The dashboard reads one aggregate file from ../reports (tracked, listener-free).
export default defineConfig({
  plugins: [react()],
  server: { fs: { allow: ['..'] } },
  test: { environment: 'node', include: ['src/**/*.test.ts'] },
})
