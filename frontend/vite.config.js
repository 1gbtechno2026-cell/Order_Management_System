import react from '@vitejs/plugin-react'
import { defineConfig } from 'vite'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  // Listen on the LAN interface, not just localhost, so the dev server is reachable from
  // another device on the network (e.g. http://<this-machine's-LAN-IP>:5173).
  server: {
    host: true,
  },
})
