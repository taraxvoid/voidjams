import { bindings, defineConfig } from "cf/config";

// Placeholder: no database exists in Cloudflare yet, so a deploy with this ID
// fails instead of creating one. Local commands and `cf dev` find the local
// database by ID, so it has to match the db: scripts in package.json.
const LOCAL_DATABASE_ID = "00000000-0000-4000-8000-000000000001";

export default defineConfig({
  worker: {
    name: "voidjams",
    compatibilityDate: "2026-12-01",
    env: {
      DB: bindings.d1({ name: "voidjams", id: LOCAL_DATABASE_ID }),
    },
  },
});
