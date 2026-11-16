import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [react()],
  define: {
    __APP_VERSION__: JSON.stringify('0.1.0-alpha'),
    __BUILD_TIME__: JSON.stringify(new Date().toISOString()),
  },
})
