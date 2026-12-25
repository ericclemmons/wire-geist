import { defineConfig } from "cf/config";

// Only files, no code. The directory is given on the command line: cf deploy ./public
export default defineConfig({
  worker: {
    name: "wire-geist",
    compatibilityDate: "2026-12-08",
    assets: { htmlHandling: "auto-trailing-slash", notFoundHandling: "none" },
  },
});
